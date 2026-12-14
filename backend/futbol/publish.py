"""Versión sin servidor: actualiza los datos y exporta todo como archivos estáticos.

python -m futbol.publish <carpeta> [--sin-actualizar]

Lo ejecuta GitHub Actions cada 3 horas. Los datos personales (apuestas, ajustes) nunca pasan por aquí: viven en el teléfono.
"""
from __future__ import annotations

import csv
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import func, select

from . import jobs, main
from .config import COMPS, ROOT
from .db import Match, Prediction, Team, init_db, now, session
from .engine import analysis, builder, picks
from .engine.markets import MARKETS
from .engine.state import STATE

ANON = SimpleNamespace(id=0, settings={})     # sin usuario: solo datos comunes
BACK, AHEAD, DEEP_BACK, DEEP = 21, 21, 7, 10     # días de calendario y de análisis completo
REG = ROOT / "registro" / "pronosticos.csv"
COLS = ("created_at", "comp", "season", "kickoff", "home", "away", "market", "sel", "line", "prob", "prob_model", "price", "book", "confidence", "category", "model_version")


def body(r):
    return json.loads(r.body)


def write(out, name, x):
    f = out / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=main._np), encoding="utf-8")


# ------------------------------------------------------------------ registro público e inmutable
def reg_rows():
    if not REG.exists():
        return []
    with REG.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def key(r):
    return (r["comp"], str(r["season"]), r["home"], r["away"], r["kickoff"][:10], r["market"], r["sel"])


def restore():
    """Si la base se ha reconstruido, recupera los pronósticos ya registrados con su fecha original."""
    rows = reg_rows()
    if not rows:
        return 0
    n = 0
    with session() as s:
        if s.scalar(select(func.count()).select_from(Prediction)):
            return 0
        tm = {t.id: t.name for t in s.scalars(select(Team))}
        ix = {}
        for m in s.scalars(select(Match).where(Match.season >= min(int(r["season"]) for r in rows))):
            ix.setdefault((m.comp, str(m.season), tm[m.home_id], tm[m.away_id]), []).append(m)
        for r in rows:
            ko = datetime.fromisoformat(r["kickoff"])
            c = sorted(ix.get((r["comp"], r["season"], r["home"], r["away"]), []), key=lambda m: abs(m.kickoff - ko))
            if not c:
                continue
            num = lambda k: float(r[k]) if r[k] else None
            s.add(Prediction(match_id=c[0].id, market=r["market"], sel=r["sel"], line=r["line"], prob=float(r["prob"]), prob_model=num("prob_model"), price=num("price"), book=r["book"] or None,
                             confidence=r["confidence"], category=r["category"] or None, comp=r["comp"], model_version=r["model_version"], created_at=datetime.fromisoformat(r["created_at"])))
            n += 1
    return n


def append_registry():
    """Añade los pronósticos nuevos al registro. Nunca reescribe líneas: el historial de Git guarda la fecha de cada una."""
    have = {key(r) for r in reg_rows()}
    new = []
    with session() as s:
        tm = {t.id: t.name for t in s.scalars(select(Team))}
        for p, m in s.execute(select(Prediction, Match).join(Match, Match.id == Prediction.match_id).order_by(Prediction.id)):
            r = {"created_at": p.created_at.isoformat(), "comp": m.comp, "season": m.season, "kickoff": m.kickoff.isoformat(), "home": tm[m.home_id], "away": tm[m.away_id],
                 **{k: getattr(p, k) for k in COLS[6:]}}
            # un partido aplazado cambia de fecha: solo es nuevo si no hay registro del mismo cruce en la temporada o se creó ahora
            if key(r) not in have and not any(k[:4] == key(r)[:4] and k[5:] == key(r)[5:] and p.created_at < now() - timedelta(hours=12) for k in have):
                new.append(r)
    if new:
        REG.parent.mkdir(exist_ok=True)
        first = not REG.exists()
        with REG.open("a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, COLS)
            if first:
                w.writeheader()
            w.writerows(new)
    return len(new)


# ------------------------------------------------------------------ exportación
def rows_of(s, m):
    """Selecciones de un partido en forma compacta. El teléfono elige la cuota y calcula el valor."""
    odds = STATE.odds(s, m.id)
    a = analysis.analyze(m.id, None, True, summary=False)
    cmp = body(main.odds(m.id, ANON))
    cmp.pop("match")
    p = a["prediction"]
    if p:
        txt, ix = [], {}

        def t(x):
            if x not in ix:
                ix[x] = len(txt); txt.append(x)
            return ix[x]

        conf = {}
        rows = []
        for x in p.pop("markets"):
            conf[x["market"]] = x["confidence"]
            rows.append([x["market"], x["sel"], x["prob"], x["prob_model"], *x["range"], x["implied_fair"], x["label"], [t(r) for r in x["reasons"]], [t(r) for r in x["risks"] if not r.startswith("Cuota publicada")]])
        c = STATE.core(m.id, odds)
        day = {"rows": rows, "conf": conf, "txt": txt, "odds": [[o["book"], o["market"], o["sel"], o["price"], o["source"], o["at"], int(o["es"])] for o in odds if o["market"] in MARKETS], "lh": p["lh"], "la": p["la"]}
        p["sim"] = main.sim_of(c); a["bl"] = main.builder_data(s, m, odds)
        if a["bl"]["data"]:
            day["pl"] = {k: [list(x.values()) for x in builder.top(a["bl"]["data"], a["match"], v)] for k, v in {**picks.BANDS, "todas": picks.WIDE}.items()}
    else:
        day = None
    a.pop("odds"); a["cmp"] = cmp
    return a, day


def export(out: Path):
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    t0 = now()
    with session() as s:
        ms = s.scalars(select(Match).where(Match.kickoff >= t0 - timedelta(days=BACK), Match.kickoff < t0 + timedelta(days=AHEAD)).order_by(Match.kickoff, Match.comp)).all()
        items, teams, days, need = [], {}, {}, set()
        for m in ms:
            d = main.light(s, m)
            for k in ("home", "away"):
                teams[d[k]["id"]] = d[k]; need.add(d[k]["id"]); d[k] = d[k]["id"]
            d["comp"] = m.comp; d["espn"] = m.espn_id
            for k in ("venue", "referee", "source", "season", "updated_at"):
                d.pop(k)
            if m.status == "finished":
                d["st"] = [m.hc, m.ac, m.hy, m.ay, m.hr, m.ar]
            items.append({k: v for k, v in d.items() if v is not None and v is not False})
            if t0 - timedelta(days=DEEP_BACK) < m.kickoff < t0 + timedelta(days=DEEP):
                a, day = rows_of(s, m)
                write(out, f"m/{m.id}.json", a)
                if day:
                    days.setdefault(m.kickoff.astimezone(timezone.utc).strftime("%Y-%m-%d"), {})[m.id] = day
        for k, v in days.items():
            write(out, f"dia/{k}.json", v)
        write(out, "partidos.json", {"teams": teams, "items": items})
        listed = [t for t in STATE.teams.values() if t["league"] or t["id"] in need]
        write(out, "equipos.json", listed)
        tm = STATE.teams
        write(out, "resultados.json", [[m.comp, tm[m.home_id]["name"], tm[m.away_id]["name"], m.kickoff.isoformat(), m.status, m.hg, m.ag, [m.hc, m.ac, m.hy, m.ay, m.hr, m.ar]] for m in s.scalars(
            select(Match).where(Match.kickoff > t0 - timedelta(days=200), Match.kickoff < t0, Match.status.in_(("finished", "postponed"))))])
        times = main.sources(s)
    for t in listed:
        write(out, f"e/{t['id']}.json", body(main.team(t["id"], ANON, None)))
    for c in COMPS:
        write(out, f"c/{c}.json", body(main.standings(c, ANON, None)))
    write(out, "evaluacion.json", STATE.report)
    write(out, "rendimiento.json", {"todas": body(main.performance("", ANON)), "recomendadas": body(main.performance("recomendadas", ANON))})
    preds, page = [], 0
    while page < 40:
        r = body(main.predictions(page, "", "", "", ANON)); preds += r["items"]; page += 1
        if not r["more"]:
            break
    write(out, "pronosticos.json", preds)
    src = body(main.get_sources(ANON))
    write(out, "meta.json", {"generated_at": now().isoformat(), "catalog": body(main.catalog(ANON)), "times": times, "sources": src["items"], "ev_adj": STATE.report.get("ev_adj"), "days": sorted(days),
                             "phi": STATE.art["phi"], "corr": STATE.art["corr"], "espn": {k: v["espn"] for k, v in COMPS.items()}, "defaults": picks.prefs(None), "deep": [DEEP_BACK, DEEP]})
    return {"partidos": len(items), "análisis": sum(len(v) for v in days.values()), "equipos": len(listed), "pronósticos": len(preds)}


if __name__ == "__main__":
    init_db()
    if "--sin-actualizar" in sys.argv:
        STATE.refit()
    else:
        jobs.BATCH = None
        if (jobs.DATA / "model.joblib").exists():
            jobs._force["data"] = True
        else:
            jobs.bootstrap(); print("pronósticos recuperados del registro:", restore())
        jobs.tick()
    r = export(Path(sys.argv[1]))
    if not r["partidos"] or not STATE.ready:
        raise SystemExit("Sin datos que publicar: se mantiene la versión anterior.")
    print(r, "nuevos en el registro:", append_registry() if "--sin-actualizar" not in sys.argv else "no se toca")

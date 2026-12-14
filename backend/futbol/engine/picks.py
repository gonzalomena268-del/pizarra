"""Apuestas simples, ranking diario y combinadas."""
from __future__ import annotations

from datetime import timedelta
from math import log

import numpy as np
import pandas as pd
from sqlalchemy import select

from ..config import COMPS
from ..db import Match, now, session
from . import builder
from .analysis import h2h, market_rows, match_dict, reasons, risks, team_profile
from .markets import GROUPS, MARKETS, hits, label
from .state import NSIM, STATE

CATS = {"conservadora": "Conservadora", "equilibrada": "Equilibrada", "riesgo": "Riesgo elevado", "valor": "Posible valor"}
DEFAULT = {"fav_comps": [], "fav_teams": [], "markets": list(MARKETS), "comps": list(COMPS), "min_odds": 1.15, "max_odds": 15.0, "max_risk": "alto", "legs": 4,
           "es_only": True, "notify": True, "limits": {"day": None, "week": None, "month": None}}
MIN_CONF = {"bajo": 65, "medio": 50, "alto": 0}


def prefs(user):
    s = {**DEFAULT, **((user.settings if user else None) or {})}
    s["limits"] = {**DEFAULT["limits"], **(s.get("limits") or {})}
    return s


def upcoming(s, start, end, comps=None):
    q = select(Match).where(Match.kickoff >= start, Match.kickoff < end, Match.status == "scheduled", Match.kickoff > now()).order_by(Match.kickoff)
    if comps is not None:
        q = q.where(Match.comp.in_(comps))
    return s.scalars(q).all()


def rows_for(s, ms, uid, pf):
    """Selecciones de cada partido con datos suficientes."""
    out, skipped = [], []
    for m in ms:
        odds = STATE.odds(s, m.id, uid)
        c = STATE.core(m.id, odds)
        if not c or not c["enough"]:
            skipped.append(m.id)
            continue
        md = match_dict(m)
        for x in market_rows(c, odds, pf["es_only"]):
            x["match"] = md; x["label"] = label(x["market"], x["sel"], md["home"]["name"], md["away"]["name"]); x["market_name"] = MARKETS[x["market"]][0]
            x["_c"] = c; x["_m"] = m; x["_odds"] = odds
            out.append(x)
    return out, skipped


def explain(s, xs):
    """Añade argumentos y riesgos (solo a lo que se va a mostrar)."""
    prof = {}
    for x in xs:
        if "reasons" in x:
            continue
        m, c = x["_m"], x["_c"]
        if m.id not in prof:
            b = pd.Timestamp(m.kickoff)
            prof[m.id] = (team_profile(m.home_id, m.comp, b), team_profile(m.away_id, m.comp, b), h2h(m.home_id, m.away_id, b))
        hp, ap, h2 = prof[m.id]
        x["reasons"] = reasons(x["market"], x["sel"], c, x["prob"], hp, ap, h2)
        x["risks"] = risks(x["market"], x["sel"], c, x["prob"], x["confidence"], hp, ap, None, None, x["odds_age_h"])
    return xs


def clean(x):
    return {k: v for k, v in x.items() if not k.startswith("_")}


def allowed(x, pf, need_odds=False):
    if x["market"] not in pf["markets"] or x["confidence"]["score"] < MIN_CONF.get(pf["max_risk"], 0):
        return False
    if x["odds"] is None:
        return not need_odds
    return pf["min_odds"] <= x["odds"] <= pf["max_odds"]


def category(x):
    p, ev = x["prob"], x["ev"]
    cats = []
    if 0.62 <= p <= 0.93 and x["confidence"]["level"] != "Baja" and (ev is None or ev > -0.08):
        cats.append("conservadora")
    if ev is not None and 0.42 <= p < 0.68 and ev > -0.05:
        cats.append("equilibrada")
    if ev is not None and p < 0.42 and ev > -0.05:
        cats.append("riesgo")
    if ev is not None and ev >= 0.01 and x["confidence"]["level"] != "Baja":
        cats.append("valor")
    return cats


BANDS = {"conservadora": (0.62, 0.95), "equilibrada": (0.42, 0.68), "riesgo": (0.08, 0.42)}
WIDE = (0.25, 0.95)
GROUP = {m: g for g, ls in GROUPS.items() for m in ls}


def worth(x):
    """Valor con la mejor cuota conocida. Sin ninguna publicada, el de una cuota con el margen habitual."""
    return x["ev_est"] if x["ev_est"] is not None else -0.12


def near(rows, band, pf):
    return sorted((x for x in rows if worth(x) > -0.15 and band[0] <= x["prob"] <= band[1] and allowed(x, pf) and pf["min_odds"] <= x["est"] <= pf["max_odds"]), key=lambda x: -worth(x))


def extras(rows, main, band, pf, n=8):
    """Otras selecciones del mismo partido con un nivel de riesgo parecido, tres por tipo como mucho."""
    out, by = [], {GROUP[main["market"]]: 1}
    for x in near(rows, band, pf):
        g = GROUP[x["market"]]
        if (x["market"], x["sel"]) == (main["market"], main["sel"]) or by.get(g, 0) >= 3:
            continue
        by[g] = by.get(g, 0) + 1; out.append(clean(x))
        if len(out) == n:
            break
    return out


def player_top(s, x, band):
    b, _ = builder.build(s, x["_m"].id, x["_odds"])
    return builder.top(b, x["match"], band) if b else []


def singles(s, ms, user=None, per_match=1):
    pf = prefs(user)
    rows, skipped = rows_for(s, ms, user.id if user else None, pf)
    res, every = {}, {}
    for x in rows:
        every.setdefault(x["match"]["id"], []).append(x)
    for cat in CATS:
        best = {}
        for x in rows:
            if not allowed(x, pf) or cat not in category(x):
                continue
            # con cuota real primero; después, probabilidad o valor según la categoría
            key = ((x["odds"] is not None, x["prob"] * (0.5 + x["confidence"]["score"] / 200)) if cat == "conservadora" else (True, x["ev"]))
            best.setdefault(x["match"]["id"], []).append((key, x))
        # los partidos sin ninguna selección que cumpla del todo muestran la que más se acerca, al final de la lista
        rest = [near(l, BANDS[cat], pf)[0] for i, l in every.items() if cat in BANDS and i not in best and near(l, BANDS[cat], pf)]
        ch = [x for v in best.values() for _, x in sorted(v, key=lambda q: q[0], reverse=True)[:per_match]]
        ch.sort(key=lambda x: x["prob"] if cat == "conservadora" else x["ev"], reverse=True)
        ch += sorted(rest, key=lambda x: -worth(x))
        res[cat] = [{**clean(x), "more": extras(every[x["match"]["id"]], x, BANDS[cat], pf) if cat in BANDS else [], "players": player_top(s, x, BANDS[cat]) if cat in BANDS else []} for x in explain(s, [dict(x) for x in ch[:25]])]
    return {"categories": res, "names": CATS, "matches": len(ms), "analyzed": len(ms) - len(skipped), "skipped": skipped}


def score(x):
    ev = float(np.clip((x["ev"] + 0.06) / 0.09, 0, 1))
    c = x["confidence"]
    width = x["range"][1] - x["range"][0]
    parts = {"Probabilidad": round(25 * x["prob"], 1), "Valor esperado": round(35 * ev, 1), "Calidad de datos": round(15 * c["data"], 1),
             "Fiabilidad histórica": round(15 * c["reliability"], 1), "Estabilidad": round(10 * max(0, 1 - width / 0.3), 1)}
    return round(sum(parts.values()), 1), parts


def ranking(s, ms, user=None, n=10):
    pf = prefs(user)
    rows, skipped = rows_for(s, ms, user.id if user else None, pf)
    xs = [x for x in rows if allowed(x, pf, True) and x["confidence"]["level"] != "Baja" and x["ev"] > -0.06]
    for x in xs:
        x["score"], x["score_parts"] = score(x)
    xs.sort(key=lambda x: -x["score"])
    seen, out = set(), []
    for x in xs:
        if x["match"]["id"] in seen:
            continue
        seen.add(x["match"]["id"]); out.append(x)
        if len(out) == n:
            break
    every = {}
    for x in rows:
        every.setdefault(x["match"]["id"], []).append(x)
    return {"items": [{**clean(x), "more": extras(every[x["match"]["id"]], x, WIDE, pf), "players": player_top(s, x, WIDE)} for x in explain(s, out)], "matches": len(ms), "analyzed": len(ms) - len(skipped), "positive": sum(x["ev"] > 0 for x in out)}


# ------------------------------------------------------------------ combinadas
MODES = {
    "conservadora": {"name": "Conservadora", "legs": (2, 3), "p": (0.62, 0.93), "odds": (1.7, 3.2), "conf": 50},
    "equilibrada": {"name": "Equilibrada", "legs": (3, 6), "p": (0.42, 0.9), "odds": (4.0, 9.0), "conf": 50},
    "alta": {"name": "Cuota alta", "legs": (4, 9), "p": (0.28, 0.9), "odds": (15.0, 45.0), "conf": 45},
    "muyalta": {"name": "Cuota muy alta", "legs": (6, 12), "p": (0.28, 0.9), "odds": (50.0, 300.0), "conf": 45},
}


RARE = 60      # con menos aciertos simulados que estos, contar es demasiado impreciso


def rare(ms, base):
    """Probabilidad conjunta de muchas selecciones: el producto, corregido por la relación que hay entre cada pareja."""
    q, r = [max(float(m.mean()), 1e-4) for m in ms], 0.0
    for i in range(len(ms)):
        for j in range(i):
            n = float((ms[i] & ms[j]).mean())
            if n == 0:
                return 0.0      # incompatibles
            r += log(n / (q[i] * q[j]))
    return float(base * np.exp(np.clip(r, -3, 3)))


def joint(legs):
    """Probabilidad conjunta. legs: [(core, market, sel, prob[, rango, jugadores])] agrupables por partido (mismo core).

    Mismo partido: se cuenta en la simulación conjunta de goles, córneres y tarjetas.
    Partidos distintos: se tratan como independientes; el rango recoge el error de modelo.
    """
    by = {}
    for c, mk, sl, p, *o in legs:
        by.setdefault(id(c), (c, []))[1].append((mk, sl, p, *(o or (None, None))))
    total, groups, rng = 1.0, [], np.random.default_rng(11)
    noise = np.ones(4000)
    for c, ls in by.values():
        if len(ls) == 1:
            pj = ls[0][2]
        else:
            mask = np.ones(NSIM, bool); naive = fix = 1.0; ms_ = []
            b = next((x[4] for x in ls if x[4]), None); sims = builder.sample(c, b, {q[0] for x in ls if (q := builder.split(x[0]))}, c["id"]) if b else None
            for mk, sl, p, _, pb in ls:
                h = builder.mask(sims, mk) if pb else hits(mk, sl, c["sims"])
                ms_.append(h); mask &= h; naive *= p; fix *= p / max(float(h.mean()), 1e-4)
            pj = float(mask.mean()) if mask.sum() >= RARE else rare(ms_, naive / fix if b else naive)
            if b:     # la simulación aporta la relación entre selecciones; cada probabilidad suelta es la ya calibrada
                pj = min(pj * fix, min(x[2] for x in ls))
            groups.append({"id": c["id"], "legs": [(x[0], x[1]) for x in ls], "naive": round(naive, 6), "joint": round(pj, 6)})
        total *= pj
        sd = max((log(r[1] / (1 - r[1])) - log(p / (1 - p))) / 1.28 if pb else STATE.sd_for(c, mk) for mk, _, p, r, pb in ls)
        q = min(max(pj, 1e-6), 1 - 1e-6)
        noise *= 1 / (1 + np.exp(-(log(q / (1 - q)) + sd * rng.standard_normal(4000))))
    return total, [float(np.quantile(noise, 0.1)), float(np.quantile(noise, 0.9))], groups


def risk_level(p):
    return "Moderado" if p >= 0.45 else "Alto" if p >= 0.2 else "Muy alto" if p >= 0.05 else "Extremo"


def describe(s, xs):
    """Ficha completa de una combinada a partir de sus selecciones."""
    p, rg, groups = joint([(x["_c"], x["market"], x["sel"], x["prob"], x["range"], x.get("_b")) for x in xs])
    naive = float(np.prod([x["prob"] for x in xs]))
    missing = [x["label"] for x in xs if x["odds"] is None]
    same = len({x["match"]["id"] for x in xs}) < len(xs)
    total = None if missing or same else round(float(np.prod([x["odds"] for x in xs])), 2)
    cors = []
    for g in groups:
        x0 = [x for x in xs if (x["market"], x["sel"]) in g["legs"] and x["match"]["id"] == g["id"]]
        d = g["joint"] / g["naive"] - 1 if g["naive"] else 0
        cors.append({"match": f"{x0[0]['match']['home']['name']} - {x0[0]['match']['away']['name']}", "legs": [x["label"] for x in x0], "joint": g["joint"], "naive": g["naive"],
                     "text": ("No pueden cumplirse a la vez." if g["joint"] <= 0 else f"Correlación {'positiva' if d > 0.02 else 'negativa' if d < -0.02 else 'casi nula'}: juntas aciertan un {100 * g['joint']:.{2 if g['joint'] < 0.01 else 1}f}\u00a0% de las veces, frente al {100 * g['naive']:.{2 if g['joint'] < 0.01 else 1}f}\u00a0% si fueran independientes.".replace(".", ",").replace("independientes,", "independientes."))})
    comps = {}
    for x in xs:
        comps.setdefault((x["match"]["comp"]["name"], x["market_name"]), set()).add(x["match"]["id"])
    notes = []
    for (cn, mk), ids in comps.items():
        if len(ids) >= 3:
            notes.append(f"{len(ids)} selecciones del mismo tipo ({mk.lower()}) en {cn}: si el modelo se equivoca con esa liga, fallan juntas.")
    est = float(np.prod([x["est"] for x in xs]))
    for g in groups:      # en un mismo partido la casa descuenta la relación entre selecciones; nunca paga menos que la mejor de ellas
        es = [x["est"] for x in xs if (x["market"], x["sel"]) in g["legs"] and x["match"]["id"] == g["id"]]; full = float(np.prod(es))
        est *= min(max(full * g["naive"] / max(g["joint"], 1e-6), max(es)), full) / full
    est = round(total or est, 2)
    out = {"est": est, "est_real": all(x["est_book"] for x in xs), "est_books": sorted({x["est_book"] for x in xs if x["est_book"]}), "ev_est": round(p * est - 1, 4),
           "legs": [clean(x) for x in explain(s, [dict(x) for x in xs])], "prob": round(p, 6), "range": [round(rg[0], 6), round(rg[1], 6)], "naive": round(naive, 6), "odds": total,
           "fair": round(1 / p, 2) if p > 1e-6 else None, "implied": round(1 / total, 4) if total else None, "ev": round((1 + float(np.prod([1 + x["ev"] for x in xs])) - 1) - 1, 4) if total else None, "ev_raw": round(p * total - 1, 4) if total else None, "risk": risk_level(p),
           "correlations": cors, "notes": notes, "odds_note": ("Con varias selecciones del mismo partido, la casa fija su propia cuota: no es el producto de las individuales." if same else
                                                               f"Falta la cuota de: {', '.join(missing)}." if missing else None)}
    return out


def search(xs, lo, hi, n_min, n_max, k=3, width=900):
    """Búsqueda por haz: maximiza la probabilidad conjunta dentro del rango de cuota, una selección por partido."""
    by = {}
    for x in xs:
        by.setdefault(x["match"]["id"], []).append(x)
    beams = [(0.0, 0.0, ())]
    for opts in by.values():
        # conserva solo selecciones no dominadas (más cuota y más probabilidad)
        opts = sorted(opts, key=lambda x: -x["odds"]); fr, bp = [], -1
        for x in opts:
            if x["prob"] > bp:
                fr.append(x); bp = x["prob"]
        new = list(beams)
        for lo_, lp, ch in beams:
            if len(ch) >= n_max:
                continue
            for x in fr:
                o = lo_ + log(x["odds"])
                if o <= log(hi) + 1e-9:
                    new.append((o, lp + log(x["prob"]), ch + (x,)))
        # poda por casilla (nº selecciones, cuota): mejores probabilidades
        cells = {}
        for b in new:
            cells.setdefault((len(b[2]), round(b[0] / 0.08)), []).append(b)
        beams = [b for v in cells.values() for b in sorted(v, key=lambda q: -q[1])[:4]]
        if len(beams) > width:
            beams = sorted(beams, key=lambda q: -(q[0] + q[1]))[:width]
    ok = [b for b in beams if n_min <= len(b[2]) <= n_max and b[0] >= log(lo) - 1e-9]
    ok.sort(key=lambda b: -(b[0] + b[1]) - 0.15 * b[1] - 0.1 * len(b[2]))   # valor esperado primero; probabilidad y número de selecciones como desempate
    res = []
    for b in ok:
        ids = {(x["match"]["id"], x["market"], x["sel"]) for x in b[2]}
        if all(len(ids & r[0]) <= max(len(ids) // 2, 1) for r in res):
            res.append((ids, list(b[2])))
        if len(res) == k:
            break
    return [r[1] for r in res]


OTHER = "Las casas españolas aún no han publicado cuotas suficientes para esto. Se usan también las de casas de fuera, como DraftKings: en la tuya pueden ser distintas."


def combos(s, ms, user=None, mode="conservadora", k=3, custom=None):
    pf = prefs(user)
    rows, skipped = rows_for(s, ms, user.id if user else None, pf)
    if mode == "personalizada":
        c = custom or {}
        mk = [m for m in (c.get("markets") or pf["markets"]) if m in MARKETS]
        t = max(float(c.get("target") or 5), 1.2); n = int(np.clip(int(c.get("max_legs") or pf["legs"]), 2, 12))
        cfg = {"name": "Personalizada", "legs": (max(2, min(n - 1, len({x["match"]["id"] for x in rows if x["odds"]}))), n), "p": (0.05, 0.97), "odds": (t * 0.9, t * 1.2), "conf": 0}
        xs = [x for x in rows if x["market"] in mk]
    else:
        cfg = dict(MODES[mode]); xs = [x for x in rows if allowed(x, pf)]
        if mode == "conservadora":
            cfg["legs"] = (2, min(3, max(2, pf["legs"])))
    fit = lambda l: [x for x in l if x["odds"] and cfg["p"][0] <= x["prob"] <= cfg["p"][1] and x["confidence"]["score"] >= cfg["conf"] and (mode == "personalizada" or x["ev"] > -0.08)]
    every, note = xs, None; xs = fit(every)
    found = search(xs, *cfg["odds"], *cfg["legs"], k=k)
    if not found and mode == "personalizada" and cfg["legs"][0] > 2:      # con tantas selecciones no sale esa cuota: se prueba con menos
        cfg["legs"] = (2, cfg["legs"][1]); found = search(xs, *cfg["odds"], *cfg["legs"], k=k)
    if not found:       # sin cuotas suficientes de casas españolas, se prueba con las que haya publicado cualquier otra
        more = fit([x if x["odds"] or not x["est_book"] else {**x, "odds": x["est"], "book": x["est_book"], "odds_at": x["est_at"], "odds_stale": False, "ev": x["ev_est"], "ev_raw": round(x["prob"] * x["est"] - 1, 4)} for x in every])
        if len(more) > len(xs) and (f := search(more, *cfg["odds"], *cfg["legs"], k=k)):
            xs, found, note = more, f, OTHER
    why = None
    if not found:
        n = len({x["match"]["id"] for x in xs})
        why = (f"Solo {n} partido(s) tienen selecciones con cuota real que cumplen los criterios; hacen falta al menos {cfg['legs'][0]}." if n < cfg["legs"][0]
               else f"No hay ninguna combinación con cuota total entre {cfg['odds'][0]:.1f} y {cfg['odds'][1]:.1f} que cumpla los criterios. Añade partidos, mercados o selecciones.".replace(".", ",", 2))
    return {"mode": mode, "name": cfg["name"], "criteria": {"legs": cfg["legs"], "odds": [round(x, 2) for x in cfg["odds"]], "min_prob": cfg["p"][0]}, "items": [describe(s, f) for f in found], "why_none": why,
            "matches": len(ms), "analyzed": len(ms) - len(skipped), "candidates": len(xs), "note": note}


def evaluate(s, sels, user=None):
    """Evalúa una combinada construida a mano: [{match_id, market, sel}]."""
    pf = prefs(user)
    ids = list({int(x["match_id"]) for x in sels})
    ms = [m for m in (s.get(Match, i) for i in ids) if m and m.status == "scheduled" and m.kickoff > now()]
    rows, _ = rows_for(s, ms, user.id if user else None, pf)
    for m in ms:
        want = {x["market"] for x in sels if int(x["match_id"]) == m.id and builder.split(x["market"])}
        if want:
            odds = STATE.odds(s, m.id, user.id if user else None); b, _ = builder.build(s, m.id, odds)
            rows += [{**x, "_c": STATE.core(m.id, odds), "_m": m, "_b": b} for x in (builder.rows(b, match_dict(m), want) if b else [])]
    ix = {(x["match"]["id"], x["market"], x["sel"]): x for x in rows}
    xs = [ix.get((int(x["match_id"]), x["market"], x["sel"])) for x in sels]
    if any(x is None for x in xs):
        return None
    return describe(s, xs)

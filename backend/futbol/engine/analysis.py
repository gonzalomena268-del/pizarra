"""Análisis completo de un partido: estadísticas reales, estimaciones, argumentos y riesgos."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import select

from ..config import COMPS, LEAGUES
from ..db import Match, Team, kv_get, now, session
from ..sources import espn
from .markets import GROUPS, MARKETS, label
from .state import STATE


def r(v, n=2):
    return None if v is None or (isinstance(v, float) and not np.isfinite(v)) else round(float(v), n)


def es(v, n=1):
    return f"{v:.{n}f}".replace(".", ",")


def _side(df, t):
    """Partidos del equipo vistos desde su lado."""
    h = df.home_id == t
    o = pd.DataFrame({"id": df.id, "ko": df.kickoff, "comp": df.comp, "season": df.season, "home": h, "opp": np.where(h, df.away_id, df.home_id), "oelo": np.where(h, df.ea, df.eh)})
    for n, (a, b) in {"g": ("hg", "ag"), "ht": ("hthg", "htag"), "xg": ("hxg", "axg"), "s": ("hs", "as"), "st": ("hst", "ast"), "c": ("hc", "ac"), "y": ("hy", "ay"), "rd": ("hr", "ar"), "p": ("hposs", "aposs")}.items():
        o[n + "f"], o[n + "a"] = np.where(h, df[a], df[b]), np.where(h, df[b], df[a])
    return o


def _rec(d):
    n = len(d)
    w, e = int((d.gf > d.ga).sum()), int((d.gf == d.ga).sum())
    return {"n": n, "w": w, "d": e, "l": n - w - e, "gf": int(d.gf.sum()), "ga": int(d.ga.sum()), "ppg": r((3 * w + e) / n) if n else None,
            "win": r(w / n, 3) if n else None, "gf_avg": r(d.gf.mean()) if n else None, "ga_avg": r(d.ga.mean()) if n else None}


def _avg(d):
    out = {}
    for k, c in {"xg": "xgf", "xga": "xga", "shots": "sf", "shots_a": "sa", "sot": "stf", "sot_a": "sta", "poss": "pf", "corners": "cf", "corners_a": "ca"}.items():
        v = d[c].dropna()
        out[k] = {"v": r(v.mean()), "n": len(v)} if len(v) else {"v": None, "n": 0}
    v = (d.yf + d.rdf.fillna(0)).dropna(); out["cards"] = {"v": r(v.mean()) if len(v) else None, "n": len(v)}
    v = (d.cf + d.ca).dropna(); out["corners_t"] = {"v": r(v.mean()) if len(v) else None, "n": len(v)}
    n, t = len(d), d.gf + d.ga
    pc = lambda m: {"v": r(m.mean(), 3) if n else None, "n": n}
    out.update(btts=pc((d.gf > 0) & (d.ga > 0)), o15=pc(t > 1.5), o25=pc(t > 2.5), o35=pc(t > 3.5), cs=pc(d.ga == 0), fts=pc(d.gf == 0))
    h = d.dropna(subset=["htf", "hta"])
    out["h1"] = {"v": r(h.htf.mean()), "n": len(h)}; out["h2"] = {"v": r((h.gf - h.htf).mean()) if len(h) else None, "n": len(h)}
    return out


def first_goal(s, t, ids):
    n = f = 0
    for i in range(0, len(ids), 400):
        for m in s.scalars(select(Match).where(Match.id.in_(ids[i:i + 400]), Match.goals.isnot(None))):
            if not isinstance(m.goals, list):
                continue
            if m.goals:
                n += 1; f += min(m.goals, key=lambda g: g["min"])["side"] == ("h" if m.home_id == t else "a")
    return {"v": r(f / n, 3) if n else None, "n": n}


def _form(d, n):
    q = d.tail(n)
    return [{"id": int(x.id), "ko": x.ko.isoformat(), "comp": x.comp, "home": bool(x.home), "opp": STATE.teams.get(int(x.opp), {"name": "?"}), "gf": int(x.gf), "ga": int(x.ga),
             "res": "V" if x.gf > x.ga else "E" if x.gf == x.ga else "D", "xgf": r(x.xgf), "xga": r(x.xga)} for x in q.itertuples()]


def team_profile(t, comp=None, before=None, sess=None):
    df = STATE.df
    before = before or pd.Timestamp(now())
    m = df[df.done & (df.kickoff < before) & ((df.home_id == t) | (df.away_id == t))]
    d = _side(m, t)
    lg = comp if comp in LEAGUES else (STATE.teams.get(t) or {}).get("league")
    cur = d[(d.season == df.season.max()) & (d.comp == lg)] if lg else d[d.season == df.season.max()]
    if not len(cur):
        cur = d[d.season == df.season.max()]
    last5, last10 = d.tail(5), d.tail(10)
    streak = ""
    for x in reversed(_form(d, 10)):
        if not streak or streak[0] == x["res"]:
            streak += x["res"]
        else:
            break
    out = {"team": STATE.teams.get(t), "league": lg, "overall": _rec(cur), "home": _rec(cur[cur.home]), "away": _rec(cur[~cur.home]),
           "avg": _avg(cur), "avg_home": _avg(cur[cur.home]), "avg_away": _avg(cur[~cur.home]), "last5": _rec(last5), "last10": _rec(last10), "form": _form(d, 10),
           "streak": {"res": streak[0], "n": len(streak)} if streak else None, "opp_elo5": r(last5.oelo.mean(), 0) if len(last5) else None, "elo": r(STATE.elo.get(t), 0)}
    if sess is not None:
        out["avg"]["first"] = first_goal(sess, t, [int(x) for x in cur.id])
    # evolución: media móvil de 5 partidos en la temporada
    if len(cur) >= 5:
        pts = np.where(cur.gf > cur.ga, 3, np.where(cur.gf == cur.ga, 1, 0))
        out["trend"] = [{"ko": k.isoformat(), "v": r(v)} for k, v in zip(cur.ko.iloc[4:], np.convolve(pts, np.ones(5) / 5, "valid"))]
    return out


def h2h(h, a, before):
    df = STATE.df
    m = df[df.done & (df.kickoff < before) & (((df.home_id == h) & (df.away_id == a)) | ((df.home_id == a) & (df.away_id == h)))]
    if not len(m):
        return {"n": 0, "matches": [], "since": int(df.season.min())}
    d = _side(m, h)
    c, k = (m.hc + m.ac).dropna(), (m.hy + m.ay + m.hr.fillna(0) + m.ar.fillna(0)).dropna()
    return {"n": len(m), "since": int(df.season.min()), "w": int((d.gf > d.ga).sum()), "d": int((d.gf == d.ga).sum()), "l": int((d.gf < d.ga).sum()), "goals": r((m.hg + m.ag).mean()),
            "btts": r(((m.hg > 0) & (m.ag > 0)).mean(), 3), "corners": r(c.mean()) if len(c) >= 4 else None, "cards": r(k.mean()) if len(k) >= 4 else None,
            "matches": [{"id": int(x.id), "ko": x.kickoff.isoformat(), "comp": x.comp, "home": STATE.teams[x.home_id], "away": STATE.teams[x.away_id], "hg": int(x.hg), "ag": int(x.ag)} for x in m.tail(8).iloc[::-1].itertuples()]}


def find_row(st, team):
    for g in (st or {}).get("groups", []):
        for x in g["rows"]:
            if x["espn_id"] == team:
                return x, g["rows"]
    return None, None


def pl(n, one, many):
    return f"{n} {one if n == 1 else many}"


def wdl(x):
    return f"{pl(x['w'], 'victoria', 'victorias')}, {pl(x['d'], 'empate', 'empates')} y {pl(x['l'], 'derrota', 'derrotas')}"


ZONES = {"Relegation": "descenso", "Relegation Playoffs": "promoción de descenso", "Relegation playoff": "promoción de descenso", "Promotion": "ascenso", "Promotion Playoffs": "promoción de ascenso", "Promotion Playoff": "promoción de ascenso",
         "Promotion playoffs": "promoción de ascenso", "Champions League": "Champions League", "Europa League": "Europa League", "Conference League": "Conference League"}


def zone(n):
    if not n:
        return None
    if n in ZONES:
        return ZONES[n]
    x = n.lower()
    if "qualif" in x:
        base = next((k for k in ("Champions League", "Europa League", "Conference League") if k.lower() in x), None)
        return f"previa de {base}" if base else n
    if "relegation" in x:
        return "promoción de descenso" if "play" in x else "descenso"
    if "promotion" in x or "promoted" in x:
        return "promoción de ascenso" if "play" in x else "ascenso"
    return n


def context(comp, h, a, rows):
    """Importancia del encuentro, deducida de la clasificación."""
    out = []
    for t, (x, g) in ((h, rows[0]), (a, rows[1])):
        if not x or not x["pj"]:
            continue
        notes = {q["note"] for q in g if q["note"]}
        txt = f"{t['name']}: {x['pos']}.º con {pl(x['pts'], 'punto', 'puntos')} en {pl(x['pj'], 'partido', 'partidos')}"
        if x["note"]:
            txt += f", en zona de {zone(x['note'])}"
        gaps = []
        for n in notes - {x["note"]}:
            best = min((q for q in g if q["note"] == n), key=lambda q: abs(q["pts"] - x["pts"]))
            if abs(best["pts"] - x["pts"]) <= 4:
                gaps.append(f"a {pl(abs(best['pts'] - x['pts']), 'punto', 'puntos')} de la zona de {zone(n)}" if best["pts"] != x["pts"] else f"con los mismos puntos que la zona de {zone(n)}")
        out.append(txt + (", " + " y ".join(gaps[:2]) if gaps else ""))
    return out


# ------------------------------------------------------------------ argumentos
def reasons(mk, sl, c, P, hp, ap, h2):
    H, A = hp["team"]["name"], ap["team"]["name"]
    out = []
    hv, av = hp["home"], ap["away"]
    k = mk[:2]

    def rate(p, key, what, sc="avg"):
        x = p[sc][key]
        if x["v"] is not None and x["n"] >= 4:
            out.append(f"{p['team']['name']}: {what} en el {es(100 * x['v'], 0)}\u00a0% de sus {x['n']} partidos de liga esta temporada.")

    if mk in ("1X2", "DC"):
        out.append(f"El modelo espera {es(c['lh'], 2)} goles de {H} y {es(c['la'], 2)} de {A}.")
        d = c["elo"][0] - c["elo"][1]
        out.append(f"Índice Elo: {H} {es(c['elo'][0], 0)}, {A} {es(c['elo'][1], 0)} ({'ventaja' if d >= 0 else 'desventaja'} de {es(abs(d), 0)} puntos para el local, sin contar el factor campo).")
        if hv["n"] >= 3:
            out.append(f"{H} en casa: {wdl(hv)} en liga.")
        if av["n"] >= 3:
            out.append(f"{A} fuera: {wdl(av)} en liga.")
        x, y = hp["avg"]["xg"], ap["avg"]["xg"]
        if x["n"] >= 5 and y["n"] >= 5:
            out.append(f"Diferencia de xG por partido: {H} {es(x['v'] - hp['avg']['xga']['v'], 2)}, {A} {es(y['v'] - ap['avg']['xga']['v'], 2)}.")
    elif k == "OU":
        out.append(f"Total de goles esperado: {es(c['lh'] + c['la'], 2)}.")
        key = {"1.5": "o15", "2.5": "o25", "3.5": "o35"}[mk[2:]]
        for p in (hp, ap):
            rate(p, key, f"más de {mk[2:].replace('.', ',')} goles")
        x, y = hp["avg"]["xg"], ap["avg"]["xg"]
        if x["n"] >= 5 and y["n"] >= 5:
            out.append(f"xG a favor y en contra por partido: {H} {es(x['v'], 2)} y {es(hp['avg']['xga']['v'], 2)}; {A} {es(y['v'], 2)} y {es(ap['avg']['xga']['v'], 2)}.")
    elif k == "BT":
        out.append(f"Goles esperados: {H} {es(c['lh'], 2)}, {A} {es(c['la'], 2)}.")
        for p in (hp, ap):
            rate(p, "btts", "marcaron ambos equipos")
        rate(hp, "cs", "portería a cero"); rate(ap, "cs", "portería a cero")
    elif k in ("HG", "AG"):
        p, q, l, v, w = (hp, ap, c["lh"], "home", "away") if k == "HG" else (ap, hp, c["la"], "away", "home")
        out.append(f"El modelo espera {es(l, 2)} goles de {p['team']['name']}.")
        if p[v]["n"] >= 3:
            out.append(f"{p['team']['name']} marca {es(p[v]['gf_avg'], 2)} goles por partido {'en casa' if v == 'home' else 'fuera'}.")
        if q[w]["n"] >= 3:
            out.append(f"{q['team']['name']} recibe {es(q[w]['ga_avg'], 2)} goles por partido {'en casa' if w == 'home' else 'fuera'}.")
    elif k in ("CO", "HC", "AC"):
        out.append(f"Córneres esperados: {es(c['mch'] + c['mca'])} en total ({H} {es(c['mch'])}, {A} {es(c['mca'])}).")
        for p in (hp, ap):
            x = p["avg"]
            if x["corners"]["n"] >= 4:
                out.append(f"{p['team']['name']}: {es(x['corners']['v'])} córneres a favor y {es(x['corners_a']['v'])} en contra por partido.")
    elif k == "CA":
        out.append(f"Tarjetas esperadas: {es(c['mk'])} en total.")
        for p in (hp, ap):
            if p["avg"]["cards"]["n"] >= 4:
                out.append(f"{p['team']['name']}: {es(p['avg']['cards']['v'])} tarjetas por partido.")
    if h2["n"] >= 4 and mk in ("1X2", "DC", "BTTS") or (h2["n"] >= 4 and k == "OU"):
        out.append(f"Enfrentamientos desde {h2['since']}: {h2['n']}, con {es(h2['goals'], 2)} goles de media (muestra pequeña, peso orientativo).")
    return out[:5]


def risks(mk, sl, c, p, conf, hp, ap, lineups, injuries, age=None):
    out = []
    if age and age > 24:
        out.append(f"Cuota publicada hace {es(age, 0)} horas: compruébala antes de decidir, puede haber cambiado.")
    if min(c["n"]) < 15:
        out.append(f"Muestra corta: solo {min(c['n'])} partidos recientes de uno de los equipos.")
    if conf["agree"] < 0.45:
        out.append("Los modelos no coinciden entre sí en este mercado.")
    if conf["reliability"] < 0.35:
        out.append("En las pruebas históricas, el modelo apenas mejora a la frecuencia media en este mercado.")
    if not lineups:
        out.append("Alineaciones sin confirmar: una rotación cambiaría la estimación.")
    if not injuries:
        out.append("Sin datos de lesiones y sanciones: no están incluidas en el cálculo.")
    for t, x, l in ((hp, c["rest"][0], c["load14"][0]), (ap, c["rest"][1], c["load14"][1])):
        if x < 4 or l >= 4:
            out.append(f"{t['team']['name']} llega con {pl(round(x), 'día', 'días')} de descanso y {pl(l, 'partido', 'partidos')} en 14 días.")
    if mk in ("1X2",) and sl != "X":
        out.append(f"El empate tiene un {es(100 * c['probs'][('1X2', 'X')][0], 0)}\u00a0% de probabilidad.")
    if mk[:2] == "OU" or mk == "BTTS":
        out.append("Un gol temprano o una expulsión cambian mucho el ritmo del partido.")
    if c["comp"] not in LEAGUES:
        out.append("Partido de copa: hay más rotaciones y el modelo está validado solo en ligas.")
    return out[:5]


TEAM_MARGIN = 1.06      # margen habitual por selección en los mercados de partido


def best_price(xs, es_only=True):
    """Cuota que se usa para una selección: la mejor vigente de las casas elegidas.

    Una cuota de hace más de 24 horas solo vale si ninguna casa paga hoy claramente menos: si no, sería un precio que ya no existe.
    """
    ok = [o for o in xs if o["es"] or not es_only]; fresh = [o for o in ok if o["manual"] or not o["stale"]]
    top = lambda q: max(q, key=lambda o: o["price"], default=None)
    if fresh or not ok:
        return top(fresh)
    old, now_ = top(ok), top([o for o in xs if not o["stale"]])
    return now_ if now_ and now_["price"] < 0.97 * old["price"] else old


def market_rows(c, odds, es_only=True, with_all=True):
    """Todas las selecciones con probabilidad, cuota justa, mejor cuota, valor esperado y confianza."""
    by, imp = {}, {}
    for o in odds:
        by.setdefault((o["market"], o["sel"]), []).append(o)
    for mk in {o["market"] for o in odds if o["market"] in MARKETS}:
        q = STATE.consensus(odds, mk)
        if q is not None:
            imp.update({(mk, s): float(v) for s, v in zip(MARKETS[mk][1], q)})
    out = []
    for (mk, sl), (p, pm) in c["probs"].items():
        p = min(max(p, 0.001), 0.999)
        xs = by.get((mk, sl), []); o = best_price(xs, es_only); e = o or best_price(xs, False); conf = STATE.confidence(c, mk)
        q = imp.get((mk, sl))
        out.append({"market": mk, "sel": sl, "prob": round(p, 4), "prob_model": round(pm, 4), "range": STATE.range(p, STATE.sd_for(c, mk)), "fair": round(1 / p, 2),
                    "est": e["price"] if e else round(max(1 / (p * TEAM_MARGIN), 1.01), 2), "est_book": e["book"] if e else None,
                    "est_at": e["at"] if e else None, "ev_est": STATE.ev(p, e["price"])[1] if e else None,
                    "odds": o["price"] if o else None, "book": o["book"] if o else None, "odds_at": o["at"] if o else None, "odds_stale": o["stale"] if o else None, "odds_age_h": o["age_h"] if o else None, "odds_manual": o["manual"] if o else None,
                    "implied": round(1 / o["price"], 4) if o else None, "implied_fair": round(q, 4) if q else None,
                    "edge": round(p - 1 / o["price"], 4) if o else None, "edge_fair": round(p - q, 4) if q else None, "ev_raw": STATE.ev(p, o["price"])[0] if o else None, "ev": STATE.ev(p, o["price"])[1] if o else None, "confidence": conf})
    return out


def match_dict(m, teams=None):
    t = teams or STATE.teams
    c = COMPS[m.comp]
    return {"id": m.id, "comp": {"code": m.comp, "name": c["name"], "flag": c["flag"], "country": c["country"], "is_league": c["is_league"]}, "season": m.season, "kickoff": m.kickoff.isoformat(),
            "status": m.status, "minute": m.minute, "hg": m.hg, "ag": m.ag, "home": t.get(m.home_id) or {"id": m.home_id, "name": "?"}, "away": t.get(m.away_id) or {"id": m.away_id, "name": "?"},
            "venue": m.venue, "referee": m.referee, "neutral": bool(m.neutral), "source": m.source, "updated_at": m.updated_at.isoformat() if m.updated_at else None}


def analyze(mid, user_id=None, es_only=True, deep=True, summary=True):
    with session() as s:
        m = s.get(Match, mid)
        if not m:
            return None
        odds = STATE.odds(s, mid, user_id) if m.status == "scheduled" else []
        out = {"match": match_dict(m), "odds": odds, "generated_at": now().isoformat()}
        before = pd.Timestamp(m.kickoff)
        hp, ap = team_profile(m.home_id, m.comp, before, s), team_profile(m.away_id, m.comp, before, s)
        h2 = h2h(m.home_id, m.away_id, before)
        out.update(home=hp, away=ap, h2h=h2)
        c = STATE.core(mid, odds) if m.status == "scheduled" else None
        out["injuries"] = kv_get(s, f"injuries:{mid}")
        lg_h, lg_a = hp["league"], ap["league"]
        eids = [s.scalar(select(Team.espn_id).where(Team.id == t)) for t in (m.home_id, m.away_id)]
        out["stats_source"] = {"name": "football-data.co.uk (resultados, tiros, córneres, tarjetas, xG) y ESPN (posesión, minutos de gol)",
                               "at": (kv_get(s, "source:fixtures") or {}).get("published")}
        mm = m
    if deep:
        sm = espn.summary(mm) if summary else None
        out["lineups"] = (sm or {}).get("lineups") or None
        out["live_stats"] = (sm or {}).get("stats") or None
        out["lineups_at"] = (sm or {}).get("at")
        comp = m.comp if COMPS[m.comp]["is_league"] or m.comp in ("UCL", "UEL", "UECL") else None
        rows = []
        for e, lg in ((eids[0], comp or lg_h), (eids[1], comp or lg_a)):
            st = espn.standings(lg) if lg else None
            rows.append(find_row(st, e))
            out["standings_at"] = (st or {}).get("at") or out.get("standings_at")
        hp["table"], ap["table"] = rows[0][0], rows[1][0]
        out["context"] = context(m.comp, hp["team"], ap["team"], rows)
    if c is None:
        out["prediction"] = None
        out["why_none"] = "El partido ya ha empezado o terminado: no se generan pronósticos nuevos." if m.status != "scheduled" else "Este partido no entra en el horizonte de análisis (45 días)."
        return out
    if not c["enough"]:
        out["prediction"] = None
        out["why_none"] = f"Datos insuficientes: {hp['team']['name']} tiene {c['n'][0]} partidos registrados en el último año y {ap['team']['name']}, {c['n'][1]}. Se necesitan al menos 6."
        return out
    rows = market_rows(c, odds, es_only)
    for x in rows:
        x["label"] = label(x["market"], x["sel"], hp["team"]["name"], ap["team"]["name"]); x["market_name"] = MARKETS[x["market"]][0]
        x["reasons"] = reasons(x["market"], x["sel"], c, x["prob"], hp, ap, h2)
        x["risks"] = risks(x["market"], x["sel"], c, x["prob"], x["confidence"], hp, ap, out.get("lineups"), out.get("injuries"), x["odds_age_h"])
    M = c["M"]
    top = sorted(((int(i), int(j), float(M[i, j])) for i in range(6) for j in range(6)), key=lambda q: -q[2])[:6]
    out["prediction"] = {"markets": rows, "groups": GROUPS, "matrix": [[round(float(M[i, j]), 4) for j in range(6)] for i in range(6)], "top_scores": [{"h": i, "a": j, "p": round(p, 4)} for i, j, p in top],
                         "lh": r(c["lh"]), "la": r(c["la"]), "corners": [r(c["mch"]), r(c["mca"])], "cards": r(c["mk"]),
                         "components": {k: [round(float(x), 4) for x in v] if v is not None else None for k, v in c["components"].items()},
                         "components_ou": {k: round(float(v), 4) if v is not None else None for k, v in c["components_ou"].items()},
                         "elo": [r(x, 0) for x in c["elo"]], "rest": [r(x, 0) for x in c["rest"]], "load14": c["load14"], "n": c["n"], "model_version": STATE.art["version"], "fitted_at": STATE.fitted.isoformat(), "trained_at": STATE.art["trained"]}
    return out

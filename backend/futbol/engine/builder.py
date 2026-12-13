"""«Crear apuesta»: jugadores de un partido con sus probabilidades, y simulación conjunta con el marcador."""
from __future__ import annotations

import re

import numpy as np
from sqlalchemy import select


from ..db import Player
from . import players as P

from .state import NSIM, STATE

LINES = [(mk, ln) for mk, (_, ls) in P.PM.items() for ln in ls]
CODE = re.compile(r"^J(\d+)\.([A-Z]{2})(\d\.5)$")
RECENT = 8      # partidos del equipo que se miran para saber quién suele jugar


def split(market):
    m = CODE.match(market)
    return (int(m.group(1)), m.group(2), float(m.group(3))) if m and (m.group(2), float(m.group(3))) in LINES else None


def label(name, mk, ln):
    n = int(ln + 0.5)
    one = {"GO": "marca", "AS": "da una asistencia", "GA": "marca o asiste", "TA": "recibe tarjeta"}
    if mk in one:
        return f"{name}: {one[mk]}"
    w = {"FC": ("falta cometida", "faltas cometidas"), "FR": ("falta recibida", "faltas recibidas"), "TI": ("tiro", "tiros"), "TP": ("tiro a puerta", "tiros a puerta")}[mk]
    return f"{name}: {n} o más {w[1]}"


def squad(apps, tid, before):
    """Jugadores de las últimas convocatorias y habituales que faltaron en la última."""
    d = apps[(apps.team_id == tid) & (apps.ts < before)]
    ids = d.drop_duplicates("match_id", keep="last").match_id.to_numpy()[-RECENT:]
    if len(ids) < 3:
        return None
    d = d[d.match_id.isin(ids)]; last = set(d[d.match_id == ids[-1]].player_id)
    cur = apps[apps.player_id.isin(d.player_id.unique()) & (apps.ts < before)].drop_duplicates("player_id", keep="last").set_index("player_id").team_id
    out, gone = [], []
    for pid, g in d.groupby("player_id"):
        if cur[pid] != tid:
            continue      # ya juega en otro equipo
        st, pl = int(g.starter.sum()), int((g.mins > 0).sum())
        prev = g[g.match_id != ids[-1]]
        if pid not in last:
            if prev.starter.sum() >= max(3, 0.5 * (len(ids) - 1)):
                gone.append((int(pid), st, len(ids)))
        elif pl:
            out.append((int(pid), st, pl))
    out.sort(key=lambda x: (-x[1], -x[2]))
    return {"players": out[:24], "absent": gone, "n": len(ids), "last": float(d.ts.max())}


def build(s, mid, odds):
    """Datos que necesita la pantalla, o (None, motivo)."""
    c = STATE.core(mid, odds)
    if not c or not c["enough"]:
        return None, "No hay datos suficientes de estos equipos."
    if STATE.shares is None or not STATE.art["players"]:
        return None, "Las estadísticas de los jugadores se están descargando. La primera vez tarda un rato."
    key = (mid, round(c["lh"], 4), round(c["la"], 4), round(c["mk"], 4))
    if key in STATE.builders:
        return STATE.builders[key], None
    r, cal, S, A = c["row"], STATE.art["players"], STATE.shares, STATE.apps
    ts = STATE.rows[mid]["row"].ts
    fh, fa = float(r.mfh), float(r.mfa)
    T = {"home": {"fc": fh, "fa": fa * 0.96, "sh": float(r.msh), "sot": float(r.msth), "g": c["lh"], "a": c["lh"], "yc": float(r.mkh)},
         "away": {"fc": fa, "fa": fh * 0.96, "sh": float(r.msa), "sot": float(r.msta), "g": c["la"], "a": c["la"], "yc": float(r.mka)}}
    rep = (STATE.report.get("players") or {}).get("markets") or {}
    rel = {}
    for mk, ln in LINES:
        q = rep.get(f"{mk}{ln}")
        rel[(mk, ln)] = round(0.75 * min(max(q["skill_pos"], 0) / 0.06, 1) + 0.25 * max(0, 1 - q["ece"] / 0.05), 3) if q and q["skill_pos"] > 0 else 0.0
    out = {"players": [], "absent": [], "lines": [f"{mk}{ln}" for mk, ln in LINES], "card": cal["card"], "phi": cal["phi"], "tot": {"home": [], "away": []}, "squad": {}}
    for side, tid in (("home", r.home_id), ("away", r.away_id)):
        q = squad(A, int(tid), ts)
        if not q:
            return None, f"Faltan estadísticas recientes de los jugadores de {STATE.teams[int(tid)]['name']}."
        ids = [x[0] for x in q["players"]]; names = {p.id: p for p in s.scalars(select(Player).where(Player.id.in_(ids + [x[0] for x in q["absent"]])))}
        t = {k: v * cal["scale"][k] for k, v in T[side].items()}
        grp = S.P.grp.reindex(ids).fillna(-1).astype(int).to_numpy(); mu = S.means(ids, t, grp)
        pr = np.stack([P.prob(mu, mk, ln, cal) for mk, ln in LINES], 1)
        n0 = P.PARAMS["n0"]; E = S.P.reindex(ids)
        sd = {k: 1 / np.sqrt(np.maximum((E["e_" + k].fillna(0).to_numpy() + n0[k] * S.tot[k]) * np.maximum(mu[k] / t[k], 0.005), 0.5)) for k in P.STATS}
        hist = A[A.player_id.isin(ids) & (A.ts < ts) & (A.mins > 0)]
        for i, (pid, st, pl) in enumerate(q["players"]):
            h = hist[hist.player_id == pid]; m90 = h.mins.sum() / 90; n = len(h)
            L = P.lg(pr[i]); sds = np.array([min(sd[P.SRC.get(mk, "g")][i] * 1.1, 1.2) for mk, _ in LINES])
            conf = [round(100 * (0.35 * min(n / 15, 1) + 0.65 * rel[x]) * (1 if rel[x] else 0.5)) for x in LINES]
            out["players"].append({"id": pid, "name": names[pid].name, "num": names[pid].num, "side": side, "grp": int(grp[i]), "starts": st, "played": pl, "of": q["n"], "n": n, "mins": round(float(S.mins.get(pid, 78))),
                                   "p90": [round(float(h[k].sum() / m90), 2) for k in P.STATS], "mu": [round(float(mu[k][i]), 4) for k in P.STATS],
                                   "p": [round(float(v), 4) for v in pr[i]], "lo": [round(float(v), 4) for v in 1 / (1 + np.exp(-(L - 1.28 * sds)))], "hi": [round(float(v), 4) for v in 1 / (1 + np.exp(-(L + 1.28 * sds)))], "conf": conf})
        out["absent"] += [{"id": i, "name": names[i].name, "side": side, "starts": st, "of": n} for i, st, n in q["absent"]]
        out["squad"][side] = q["last"] * 86400000
        out["tot"][side] = [round(float(t[k]), 4) for k in P.STATS]
    if len(STATE.builders) > 300:
        STATE.builders.clear()
    STATE.builders[key] = out
    return out, None


def rows(b, match, only=None):
    """Selecciones de jugadores con la misma forma que las del partido."""
    res = []
    for p in b["players"]:
        team = match[p["side"]]["name"]
        for j, code in enumerate(b["lines"]):
            mk, ln = code[:2], float(code[2:]); market = f"J{p['id']}.{code}"
            if only is not None and market not in only:
                continue
            sc = p["conf"][j]; k = {"GA": "g"}.get(mk, P.SRC.get(mk)); v = p["p90"][P.STATS.index(k)] + (p["p90"][P.STATS.index("a")] if mk == "GA" else 0)
            what = {"FC": "faltas cometidas", "FR": "faltas recibidas", "TI": "tiros", "TP": "tiros a puerta", "GO": "goles", "AS": "asistencias", "GA": "goles y asistencias", "TA": "tarjetas"}[mk]
            res.append({"market": market, "sel": "over", "prob": p["p"][j], "prob_model": p["p"][j], "range": [p["lo"][j], p["hi"][j]], "fair": round(1 / p["p"][j], 2), "odds": None, "book": None, "odds_at": None, "odds_stale": None,
                        "odds_age_h": None, "odds_manual": None, "implied": None, "implied_fair": None, "edge": None, "edge_fair": None, "ev": None, "ev_raw": None,
                        "confidence": {"score": sc, "level": "Alta" if sc >= 78 else "Media" if sc >= 50 else "Baja", "data": round(min(p["n"] / 15, 1), 2), "agree": None, "reliability": None},
                        "label": label(p["name"], mk, ln), "market_name": P.PM[mk][0], "player": p["id"], "match": match,
                        "reasons": [f"{p['name']} ({team}): {v:.2f} {what} por cada 90 minutos en {p['n']} partidos con datos desde enero de 2026.".replace(".", ",", 1), f"Titular en {p['starts']} de los últimos {p['of']} partidos de su equipo."],
                        "risks": ["El cálculo supone que sale de titular."]})
    return res


def sample(core, b, pids, seed):
    """Estadísticas simuladas de los jugadores elegidos, ligadas a los goles y tarjetas de cada partido simulado."""
    rng = np.random.default_rng(seed + 5); g = core["sims"]; out = {}; phi, (c0, c1) = b["phi"], b["card"]
    for side, key in (("home", "hg"), ("away", "ag")):
        ps = [p for p in b["players"] if p["side"] == side and p["id"] in pids]
        if not ps:
            continue
        n = g[key]; mx = int(n.max()); lam = b["tot"][side][P.STATS.index("g")]; G = {p["id"]: np.zeros(NSIM, int) for p in ps}; As = {p["id"]: np.zeros(NSIM, int) for p in ps}
        share = np.array([p["mu"][4] for p in ps]) / lam; ash = np.array([p["mu"][5] for p in ps]) / lam
        share, ash = share / max(share.sum() / 0.97, 1), ash / max(ash.sum() / 0.9, 1); cs = np.cumsum(share)
        for k in range(mx):
            on = n > k; w = np.searchsorted(cs, rng.random(NSIM)); ca = np.cumsum(ash / (1 - share)); v = np.searchsorted(ca, rng.random(NSIM))
            for i, p in enumerate(ps):
                G[p["id"]] += on & (w == i); As[p["id"]] += on & (v == i) & (w != i)
        for p in ps:
            mu = dict(zip(P.STATS, p["mu"])); i = p["id"]
            nb = lambda m, f: rng.poisson(m * (rng.gamma(m / (f - 1), (f - 1) / m, NSIM) if f > 1.01 and m > 1e-6 else 1.0))
            sot = G[i] + nb(max(mu["sot"] - mu["g"], 1e-4), phi["sot"]); sh = sot + nb(max(mu["sh"] - mu["sot"], 1e-4), phi["sh"])
            fc = nb(mu["fc"], phi["fc"]); fa = nb(mu["fa"], phi["fa"])
            haz = mu["yc"] * g["ca"] / core["mk"] * (c0 + c1 * fc) / (c0 + c1 * mu["fc"])
            out[i] = {"g": G[i], "a": As[i], "sot": sot, "sh": sh, "fc": fc, "fa": fa, "yc": (rng.random(NSIM) < 1 - np.exp(-haz)).astype(int)}
    return out


def mask(sims, market):
    pid, mk, ln = split(market)
    return P.value(sims[pid], mk) > ln


def settle(market, row):
    """row: aparición real. 'void' si no jugó."""
    if row is None or not row.mins:
        return "void"
    _, mk, ln = split(market)
    d = {k: getattr(row, k) or 0 for k in P.STATS}; d["yc"] = min(d["yc"] + (row.rc or 0), 1)
    return bool(P.value(d, mk) > ln)

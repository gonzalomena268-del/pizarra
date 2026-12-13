"""Entrenamiento y evaluación fuera de muestra.

1. Predicción semanal hacia delante (walk-forward) de goles, córneres y tarjetas.
2. Modelos 1X2 y más/menos 2,5: Poisson, Elo (regresión logística), gradient boosting y mercado.
3. Combinación por regresión logística. Cada temporada se evalúa con modelos entrenados solo con las anteriores.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression, PoissonRegressor

from ..config import COMPS, DATA, LEAGUES
from ..db import init_db, kv_set, session
from . import frame, players
from .matrix import A, H, M1, M2, MX, N, count_pmf, devig, fit_rho, poisson_matrix, reconcile
from .rates import PARAMS, walk_forward

EPS = 1e-6
KIND = {"corners": ("mch", "mca"), "cards": ("mkh", "mka"), "fouls": ("mfh", "mfa"), "shots": ("msh", "msa"), "sot": ("msth", "msta")}
FORMAT = 2     # cambia cuando el modelo guardado deja de ser compatible y hay que reentrenar
GBF = ["lh", "la", "ed", "fh", "fa", "gh", "ga_", "rh", "ra", "ch14", "ca14", "tier", "p1", "p2", "po", "xlh", "xla", "msh", "msa", "msth", "msta"]
XG = {"goal_w": 0.2}     # segundo modelo de goles, con más peso de las ocasiones que del marcador
ADJ = {"corners": ["lc", "sup", "asup", "tot", "ls"], "cards": ["lk", "asup", "sup", "tot", "rf", "lf"]}
CUTS = {"corners": (8.5, 9.5, 10.5), "cards": (3.5, 4.5, 5.5)}


def lg(p):
    p = np.clip(p, EPS, 1 - EPS)
    return np.log(p / (1 - p))


def ratios(P):
    P = np.clip(P, EPS, 1)
    return np.stack([np.log(P[:, 0] / P[:, 1]), np.log(P[:, 2] / P[:, 1])], 1)


def base_features(d, rho):
    M = poisson_matrix(d.lh.to_numpy(), d.la.to_numpy(), rho)
    d = d.copy()
    d["p1"], d["px"], d["p2"] = (M * M1).sum((1, 2)), (M * MX).sum((1, 2)), (M * M2).sum((1, 2))
    d["po"] = (M * (H + A > 2.5)).sum((1, 2))
    X = poisson_matrix(d.xlh.to_numpy(), d.xla.to_numpy(), rho)
    d["x1"], d["xx"], d["x2"], d["xo"] = (X * M1).sum((1, 2)), (X * MX).sum((1, 2)), (X * M2).sum((1, 2)), (X * (H + A > 2.5)).sum((1, 2))
    d["ed"] = d.eh - d.ea + np.where(d.neutral, 0, frame.ELO_HOME)
    d["tier"] = d.comp.map(lambda c: COMPS[c]["tier"])
    return d


def market_probs(d):
    o = d.hist_odds.map(lambda x: x if isinstance(x, dict) else (json.loads(x) if isinstance(x, str) and x != "null" else {}))
    for k in ("h", "d", "a", "o", "u", "bh", "bd", "ba", "bo", "bu", "wh", "wd", "wa", "mh", "md", "ma", "mo", "mu", "ch", "cd", "ca"):
        d["q_" + k] = pd.to_numeric(o.map(lambda x, k=k: x.get(k) if x else None), errors="coerce")
    m3 = d[["q_h", "q_d", "q_a"]].to_numpy(float); m2 = d[["q_o", "q_u"]].to_numpy(float)
    for names, m in ((("m1", "mx", "m2"), m3), (("mo", "mu"), m2)):
        P = np.full_like(m, np.nan); ok = np.isfinite(m).all(1)
        if ok.any():
            P[ok] = devig(m[ok])
        for j, n in enumerate(names):
            d[n] = P[:, j]
    return d


def referees(d, exp):
    """Tendencia de cada árbitro a sacar tarjetas, solo con sus partidos anteriores. Devuelve la columna y el estado final."""
    ref, real = d.referee.fillna("").to_numpy(), (d.hy + d.hr + d.ay + d.ar).to_numpy(float); st, out = {}, np.zeros(len(d))
    for i in np.argsort(d.ts.to_numpy(), kind="stable"):
        if ref[i]:
            o, e = st.get(ref[i], (0.0, 0.0)); out[i] = np.log((o + 60) / (e + 60))
            if np.isfinite(real[i]) and np.isfinite(exp[i]):
                st[ref[i]] = (o + real[i], e + exp[i])
    return out, st


def context(d, p1, p2, po, rf):
    """Variables de la segunda etapa de córneres y tarjetas: favoritismo, goles previstos, tiros, faltas y árbitro."""
    s = np.log(np.clip(p1, 0.02, 1) / np.clip(p2, 0.02, 1))
    return pd.DataFrame({"sup": s, "asup": np.abs(s), "tot": po, "rf": rf, "lc": np.log(d.mch + d.mca), "lk": np.log(d.mkh + d.mka), "ls": np.log(d.msh + d.msa), "lf": np.log(d.mfh + d.mfa)}, index=d.index)


def fit_adj(d, c):
    out = {}
    for k, cols in ADJ.items():
        ok = d["t_" + k].notna() & np.isfinite(c[cols]).all(axis=1)
        m = PoissonRegressor(alpha=1e-4, max_iter=3000).fit(c.loc[ok, cols], d.loc[ok, "t_" + k])
        out[k] = [float(m.intercept_), *map(float, m.coef_)]
    return out


def adjusted(adj, c, k):
    return np.exp(adj[k][0] + c[ADJ[k]].to_numpy(float) @ np.array(adj[k][1:]))


def _gb():
    return HistGradientBoostingClassifier(learning_rate=0.04, max_iter=140, max_depth=3, min_samples_leaf=150, l2_regularization=5.0, random_state=7)


class Meta:
    """Conjunto final de modelos. Se entrena con filas ya predichas hacia delante."""

    def fit(self, d):
        y = np.where(d.hg > d.ag, 0, np.where(d.hg == d.ag, 1, 2)); yo = (d.hg + d.ag > 2.5).astype(int).to_numpy()
        E = d[["ed"]].to_numpy() / 200
        self.elo = LogisticRegression(C=10).fit(E, y)
        X = d[GBF].to_numpy(float)
        # predicciones fuera de muestra del boosting para entrenar el combinador
        G, Go = np.zeros((len(d), 3)), np.zeros(len(d))
        for f in np.array_split(np.arange(len(d)), 5):
            tr = np.setdiff1d(np.arange(len(d)), f)
            G[f] = _gb().fit(X[tr], y[tr]).predict_proba(X[f]); Go[f] = _gb().fit(X[tr], yo[tr]).predict_proba(X[f])[:, 1]
        self.gb, self.gbo = _gb().fit(X, y), _gb().fit(X, yo)
        P = d[["p1", "px", "p2"]].to_numpy()
        F = np.hstack([ratios(P), ratios(d[["x1", "xx", "x2"]].to_numpy()), ratios(self.elo.predict_proba(E)), ratios(G)])
        Fo = np.stack([lg(d.po.to_numpy()), lg(d.xo.to_numpy()), lg(Go)], 1)
        self.s = LogisticRegression(C=0.5, max_iter=500).fit(F, y); self.so = LogisticRegression(C=0.5).fit(Fo, yo)
        mk = d[["m1", "mx", "m2"]].to_numpy(); ok = np.isfinite(mk).all(1)
        self.sm = LogisticRegression(C=0.5, max_iter=500).fit(np.hstack([F[ok], ratios(mk[ok])]), y[ok])
        mo = d.mo.to_numpy(); oo = np.isfinite(mo)
        self.som = LogisticRegression(C=0.5).fit(np.hstack([Fo[oo], lg(mo[oo])[:, None]]), yo[oo])
        self.n = len(d)
        return self

    def predict(self, d):
        E = d[["ed"]].to_numpy() / 200; X = d[GBF].to_numpy(float)
        P = d[["p1", "px", "p2"]].to_numpy()
        L, G, Go = self.elo.predict_proba(E), self.gb.predict_proba(X), self.gbo.predict_proba(X)[:, 1]
        F = np.hstack([ratios(P), ratios(d[["x1", "xx", "x2"]].to_numpy()), ratios(L), ratios(G)]); Fo = np.stack([lg(d.po.to_numpy()), lg(d.xo.to_numpy()), lg(Go)], 1)
        out = {"pois": P, "elo": L, "gb": G, "pois_o": d.po.to_numpy(), "gb_o": Go,
               "model": self.s.predict_proba(F), "model_o": self.so.predict_proba(Fo)[:, 1]}
        out.update(self.blend(F, Fo, d[["m1", "mx", "m2"]].to_numpy(float), d.mo.to_numpy(float), out["model"], out["model_o"]))
        out["F"], out["Fo"] = F, Fo
        return out

    def blend(self, F, Fo, mk, mo, model, model_o):
        fin, fo = model.copy(), model_o.copy()
        ok = np.isfinite(mk).all(1); oo = np.isfinite(mo)
        if ok.any():
            fin[ok] = self.sm.predict_proba(np.hstack([F[ok], ratios(mk[ok])]))
        if oo.any():
            fo[oo] = self.som.predict_proba(np.hstack([Fo[oo], lg(mo[oo])[:, None]]))[:, 1]
        return {"final": fin, "final_o": fo}


def ll(P, y):
    return float(-np.log(np.clip(P[np.arange(len(y)), y], EPS, 1)).mean())


def bll(p, y):
    p = np.clip(p, EPS, 1 - EPS)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def calib(p, y, bins=10):
    b = np.clip((p * bins).astype(int), 0, bins - 1)
    return [{"p": round(float(p[b == i].mean()), 4), "real": round(float(y[b == i].mean()), 4), "n": int((b == i).sum())}
            for i in range(bins) if (b == i).sum() >= 30]


def ece(c):
    n = sum(x["n"] for x in c)
    return round(sum(abs(x["p"] - x["real"]) * x["n"] for x in c) / n, 4) if n else None


def build(log=print, params=None, kinds=("goals", "corners", "cards", "fouls", "shots", "sot"), end_ts=None):
    df, _ = frame.sequential(frame.load())
    start = df.ts[(df.season == df.season.min() + 1) & df.comp.isin(LEAGUES)].min() - 1
    wf, R = walk_forward(df, start, kinds=kinds, params=params, log=log, end_ts=end_ts)
    df["lh"], df["la"] = wf["goals"][:, 0], wf["goals"][:, 1]
    x, _ = walk_forward(df, start, kinds=("goals",), params={**(params or {}), **XG}, log=None, end_ts=end_ts)
    df["xlh"], df["xla"] = x["goals"].T
    for k, (a, b) in KIND.items():
        if k in wf:
            df[a], df[b] = wf[k][:, 0], wf[k][:, 1]
    return df, R


def train(log=print):
    log("Predicción hacia delante…")
    df, R = build(log)
    d = df[df.done & df.lh.notna() & df.comp.isin(LEAGUES) & (df.nh >= 5) & (df.na >= 5)].copy()
    d = market_probs(d).reset_index(drop=True)
    seasons = sorted(d.season.unique())
    first = d[d.season == seasons[0]]
    rho = fit_rho(first.lh.to_numpy(), first.la.to_numpy(), first.hg.to_numpy(), first.ag.to_numpy())
    d = base_features(d, rho)
    log(f"{len(d)} partidos evaluables, rho={rho:.3f}")

    d["t_corners"], d["t_cards"] = d.hc + d.ac, d.hy + d.hr + d.ay + d.ar
    rf, refs = referees(d, (d.mkh + d.mka).to_numpy())
    ctx = context(d, d.m1.fillna(d.p1), d.m2.fillna(d.p2), d.mo.fillna(d.po), rf)
    for s in seasons:     # cada temporada se corrige con las anteriores; la primera, consigo misma (no se evalúa)
        pre, cur = (d.season < s) if s > seasons[0] else (d.season == s), d.season == s
        adj = fit_adj(d[pre], ctx[pre])
        for k, (a, b) in (("corners", ("mch", "mca")), ("cards", ("mkh", "mka"))):
            f = adjusted(adj, ctx[cur], k) / (d.loc[cur, a] + d.loc[cur, b]); f = f.where(np.isfinite(f), 1.0)
            d.loc[cur, a] *= f; d.loc[cur, b] *= f
    adj = fit_adj(d, ctx)
    phi, phi_t = {}, {}
    for k, a, b in (("corners", "mch", "mca"), ("cards", "mkh", "mka")):
        hv = d.hc if k == "corners" else d.hy + d.hr
        av = d.ac if k == "corners" else d.ay + d.ar
        d["m_" + k] = d[a] + d[b]
        ok = d["t_" + k].notna() & (d.season < seasons[-1])
        phi[k] = float((((d["t_" + k] - d["m_" + k]) ** 2) / d["m_" + k])[ok].mean())
        phi_t[k] = float(np.r_[((hv - d[a]) ** 2 / d[a])[ok], ((av - d[b]) ** 2 / d[b])[ok]].mean())
    res_g = d.hg + d.ag - d.lh - d.la
    corr = {k: round(float(np.corrcoef(*[np.asarray(v[d["t_" + k].notna()], float) for v in (res_g, d["t_" + k] - d["m_" + k])])[0, 1]), 3)
            for k in ("corners", "cards")}
    log(f"dispersión {phi} equipo {phi_t}; correlación con goles {corr}")

    tests = []
    for s in seasons[1:]:
        tr, te = d[d.season < s], d[d.season == s].copy()
        o = Meta().fit(tr).predict(te)
        for k in ("pois", "elo", "gb", "model", "final"):
            te[[f"{k}_1", f"{k}_x", f"{k}_2"]] = o[k]
        te["model_o"], te["final_o"], te["pois_oo"], te["gb_o"] = o["model_o"], o["final_o"], o["pois_o"], o["gb_o"]
        base = np.array([(tr.hg > tr.ag).mean(), (tr.hg == tr.ag).mean(), (tr.hg < tr.ag).mean()])
        te[["b1", "bx", "b2"]] = base
        te["bo"] = (tr.hg + tr.ag > 2.5).mean()
        for k in CUTS:
            for c in CUTS[k]:
                te[f"b_{k}{c}"] = (tr["t_" + k] > c)[tr["t_" + k].notna()].mean()
        tests.append(te); log(f"temporada {s}: {len(te)} partidos de prueba")
    t = pd.concat(tests).reset_index(drop=True)
    rep = report(t, phi, rho, log)
    rep["correlations"] = corr
    meta = Meta().fit(d)
    pl = None
    ap = players.load()
    if ap.match_id.nunique() > 1500:
        log("Jugadores…")
        bt = players.backtest(ap, df, max(ap.ts.min() + 150, ap.ts.max() - 365))
        pl = players.fit_cal(bt[bt.ts > bt.ts.max() - 100]); rep["players"] = {"markets": players.evaluate(bt, log), "n": int(len(bt)), "matches": int(bt.match_id.nunique()), "since": datetime.fromtimestamp(float(bt.ts.min()) * 86400, timezone.utc).isoformat()}
    joblib.dump({"meta": meta, "adj": adj, "refs": refs, "players": pl, "format": FORMAT, "rho": rho, "phi": phi, "phi_t": phi_t, "corr": corr, "trained": datetime.now(timezone.utc).isoformat(),
                 "version": "pz-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M")}, DATA / "model.joblib")
    with session() as s:
        kv_set(s, "report", rep)
    return rep


def report(t, phi, rho, log=print):
    y = np.where(t.hg > t.ag, 0, np.where(t.hg == t.ag, 1, 2)); yo = (t.hg + t.ag > 2.5).astype(int).to_numpy()
    mk = np.isfinite(t[["m1", "mx", "m2"]]).all(axis=1).to_numpy() & np.isfinite(t.mo).to_numpy()
    cols = {"Frecuencia base": ["b1", "bx", "b2"], "Elo": ["elo_1", "elo_x", "elo_2"], "Poisson": ["pois_1", "pois_x", "pois_2"],
            "Aprendizaje automático": ["gb_1", "gb_x", "gb_2"], "Modelo propio combinado": ["model_1", "model_x", "model_2"],
            "Mercado sin margen": ["m1", "mx", "m2"], "Estimación final": ["final_1", "final_x", "final_2"]}
    ov = {"Frecuencia base": "bo", "Poisson": "pois_oo", "Aprendizaje automático": "gb_o", "Modelo propio combinado": "model_o",
          "Mercado sin margen": "mo", "Estimación final": "final_o"}
    table = [{"model": k, "ll_1x2": round(ll(t.loc[mk, c].to_numpy(), y[mk]), 4),
              "acc_1x2": round(float((t.loc[mk, c].to_numpy().argmax(1) == y[mk]).mean()), 4),
              "ll_ou": round(bll(t.loc[mk, ov[k]].to_numpy(), yo[mk]), 4) if k in ov else None} for k, c in cols.items()]
    for r in table:
        log(f"  {r}")
    M = reconcile(poisson_matrix(t.lh.to_numpy(), t.la.to_numpy(), rho), t[["final_1", "final_x", "final_2"]].to_numpy(), t.final_o.to_numpy())
    P = lambda mask: (M * mask).sum((1, 2))
    hg, ag = t.hg.to_numpy(), t.ag.to_numpy()
    mkts = {}

    def add(code, p, hit, ok=None):
        ok = np.ones(len(p), bool) if ok is None else ok
        p, hit = np.asarray(p, float)[ok], np.asarray(hit, float)[ok]
        mkts.setdefault(code, {"p": [], "y": []}); mkts[code]["p"].append(p); mkts[code]["y"].append(hit)

    for j, m in enumerate((M1, MX, M2)):
        add("1X2", P(m), y == j)
    for j, m in enumerate((M1 | MX, M1 | M2, MX | M2)):
        add("DC", P(m), (y != 2, y != 1, y != 0)[j])
    for c in (1.5, 2.5, 3.5):
        p = P(H + A > c); add(f"OU{c}", p, hg + ag > c); add(f"OU{c}", 1 - p, hg + ag < c)
    b = (H > 0) & (A > 0)
    add("BTTS", P(b), (hg > 0) & (ag > 0)); add("BTTS", 1 - P(b), ~((hg > 0) & (ag > 0)))
    for c in (0.5, 1.5):
        for tag, G, v in (("HG", H, hg), ("AG", A, ag)):
            p = P(G > c); add(f"{tag}{c}", p, v > c); add(f"{tag}{c}", 1 - p, v < c)
    for k, code in (("corners", "CO"), ("cards", "CA")):
        tot, mu = t["t_" + k].to_numpy(float), t["m_" + k].to_numpy(float)
        ok = np.isfinite(tot) & np.isfinite(mu)
        pm = np.array([count_pmf(m if np.isfinite(m) else 1, phi[k]) for m in mu])
        for c in CUTS[k]:
            p = pm[:, int(c + 1):].sum(1); add(f"{code}{c}", p, tot > c, ok); add(f"{code}{c}", 1 - p, tot < c, ok)
    markets = {}
    for c, v in mkts.items():
        p, h = np.concatenate(v["p"]), np.concatenate(v["y"])
        cal = calib(p, h)
        k = len(v["p"])
        bs = np.concatenate([np.full(len(x), x.mean()) for x in v["y"]])
        markets[c] = {"n": int(len(p) / k), "ll": round(bll(p, h), 4), "ll_base": round(bll(bs, h), 4),
                      "skill": round(1 - bll(p, h) / bll(bs, h), 4), "ece": ece(cal), "calibration": cal}
        log(f"  {c}: skill {markets[c]['skill']:+.4f} ece {markets[c]['ece']}")
    # simulación de valor con cuotas previas reales (no de cierre) de Bet365/bwin
    sims = []
    for th in (0.0, 0.02, 0.05):
        for name, sets in (("Mejor cuota Bet365/bwin", (("b", "w"), ("b",))), ("Mejor cuota del mercado", (("m",), ("m",)))):
            pnl, odds, won = [], [], []
            for sel, p, hit, src in (("h", t.final_1, y == 0, 0), ("d", t.final_x, y == 1, 0), ("a", t.final_2, y == 2, 0), ("o", t.final_o, yo == 1, 1), ("u", 1 - t.final_o, yo == 0, 1)):
                q = np.nanmax(np.stack([t[f"q_{b}{sel}"].fillna(0).to_numpy() for b in sets[src]]), axis=0)
                pick = (q > 1) & (p.to_numpy() * q - 1 > th)
                pnl.append(np.where(hit[pick], q[pick] - 1, -1.0)); odds.append(q[pick]); won.append(hit[pick])
            pnl, odds, won = map(np.concatenate, (pnl, odds, won))
            if len(pnl) > 1:
                sims.append({"book": name, "min_ev": th, "n": len(pnl), "yield": round(float(pnl.mean()), 4),
                             "ci": round(float(1.96 * pnl.std() / np.sqrt(len(pnl))), 4), "odds": round(float(odds.mean()), 2), "hit": round(float(won.mean()), 4)})
                log(f"  {sims[-1]}")
    # Corrección de la sobreestimación: rendimiento real frente a valor esperado estimado (Bet365/bwin)
    E_, R_, Q_ = [], [], []
    for sel, p, hit, src in (("h", t.final_1, y == 0, ("b", "w")), ("d", t.final_x, y == 1, ("b", "w")), ("a", t.final_2, y == 2, ("b", "w")), ("o", t.final_o, yo == 1, ("b",)), ("u", 1 - t.final_o, yo == 0, ("b",))):
        q = np.max(np.stack([t[f"q_{b}{sel}"].fillna(0).to_numpy() for b in src]), axis=0); ok = q > 1
        E_.append((p.to_numpy() * q - 1)[ok]); R_.append(np.where(hit, q - 1, -1.0)[ok]); Q_.append(q[ok])
    E_, R_, Q_ = map(np.concatenate, (E_, R_, Q_))
    w = 1 / Q_; mx = (w * E_).sum() / w.sum(); my = (w * R_).sum() / w.sum()
    b = float((w * (E_ - mx) * (R_ - my)).sum() / (w * (E_ - mx) ** 2).sum()); b = min(max(b, 0.0), 1.0)
    ev_adj = {"a": round(float(my - b * mx), 5), "b": round(b, 4), "n": len(E_)}
    bins = []
    for lo, hi in ((-1, -0.08), (-0.08, -0.05), (-0.05, -0.02), (-0.02, 0), (0, 0.03), (0.03, 1)):
        m = (E_ > lo) & (E_ <= hi)
        if m.sum() > 50:
            bins.append({"est": round(float(E_[m].mean()), 4), "real": round(float(R_[m].mean()), 4), "ci": round(float(1.96 * R_[m].std() / np.sqrt(m.sum())), 4), "n": int(m.sum())})
    ev_adj["bins"] = bins; log(f"  ajuste EV {ev_adj}")
    by = []
    for c, g in t[mk].groupby("comp"):
        yy = np.where(g.hg > g.ag, 0, np.where(g.hg == g.ag, 1, 2))
        by.append({"comp": c, "n": len(g), "ll": round(ll(g[["final_1", "final_x", "final_2"]].to_numpy(), yy), 4),
                   "ll_market": round(ll(g[["m1", "mx", "m2"]].to_numpy(), yy), 4), "acc": round(float((g[["final_1", "final_x", "final_2"]].to_numpy().argmax(1) == yy).mean()), 4)})
    return {"table": table, "markets": markets, "sims": sims, "by_comp": by, "ev_adj": ev_adj, "n": int(mk.sum()), "seasons": [int(x) for x in sorted(t.season.unique())],
            "at": datetime.now(timezone.utc).isoformat(), "params": PARAMS}


def tune(log=print):
    """Elige parámetros solo con 2023-24 y 2024-25; 2025-26 en adelante queda intacto."""
    import itertools
    end = datetime(2025, 7, 1, tzinfo=timezone.utc).timestamp() / 86400
    from . import rates
    for hl, gw, al in itertools.product((180, 240, 300), (0.5,), (1e-5, 3e-5, 6e-5, 1e-4)):
        p = {"half_life": hl, "goal_w": gw, "alpha": al}
        df, _ = frame.sequential(frame.load())
        s0 = df.ts[(df.season == 2023) & df.comp.isin(LEAGUES)].min() - 1
        wf, _ = walk_forward(df, s0, step=28, kinds=("goals",), params=p, end_ts=end)
        df["lh"], df["la"] = wf["goals"].T
        d = df[df.done & df.lh.notna() & df.comp.isin(LEAGUES) & (df.nh >= 5) & (df.na >= 5)]
        M = poisson_matrix(d.lh.to_numpy(), d.la.to_numpy(), -0.04)
        y = np.where(d.hg > d.ag, 0, np.where(d.hg == d.ag, 1, 2)); P3 = np.stack([(M * m).sum((1, 2)) for m in (M1, MX, M2)], 1)
        po = (M * (H + A > 2.5)).sum((1, 2))
        log(hl, gw, al, round(ll(P3, y), 5), round(bll(po, (d.hg + d.ag > 2.5).to_numpy().astype(int)), 5))


if __name__ == "__main__":
    init_db()
    from futbol.engine import train as T   # evita guardar clases como __main__
    T.tune() if "--tune" in sys.argv else T.train()

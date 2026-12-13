"""Modelo de Poisson con fuerzas de ataque y defensa.

Regresión de Poisson regularizada y ponderada por antigüedad. Un único ajuste para todas las
competiciones: las copas europeas y los ascensos conectan las ligas entre sí y permiten estimar
la fuerza relativa de cada una.
"""
from __future__ import annotations

import warnings

import numpy as np
import scipy.sparse as sp
from sklearn.linear_model import PoissonRegressor

from ..config import COMPS, LEAGUES
from .frame import team_leagues

PARAMS = {"half_life": 240.0, "goal_w": 0.5, "alpha": 6.0e-5, "window": 1100.0,
          "corners": {"alpha": 1.2e-2, "half_life": 300.0}, "cards": {"alpha": 6.0e-3, "half_life": 240.0},
          "fouls": {"alpha": 6.0e-3, "half_life": 240.0}, "shots": {"alpha": 6.0e-3, "half_life": 240.0}, "sot": {"alpha": 6.0e-3, "half_life": 240.0}}


class Rates:
    def __init__(self, df, params=None):
        self.p = {**PARAMS, **(params or {})}
        self.df = df
        tl = team_leagues(df)
        teams = sorted(set(df.home_id) | set(df.away_id))
        ti = {t: i for i, t in enumerate(teams)}
        comps = list(COMPS); ci = {c: i for i, c in enumerate(comps)}
        lgs = LEAGUES + ["ZZ"]; li = {c: i for i, c in enumerate(lgs)}
        n, C, L, T = len(df), len(comps), len(lgs), len(teams)
        h = df.home_id.map(ti).to_numpy(); a = df.away_id.map(ti).to_numpy()
        c = df.comp.map(ci).to_numpy()
        hl = np.array([li[tl.get((t, s), "ZZ")] for t, s in zip(df.home_id, df.season)])
        al = np.array([li[tl.get((t, s), "ZZ")] for t, s in zip(df.away_id, df.season)])
        home = (~df.neutral.to_numpy()).astype(float)
        r = np.arange(n); one = np.ones(n)
        S = 4.0  # los efectos de liga se regularizan menos que los de equipo

        def build(att, dfn, la, ld, ish):
            rows = np.concatenate([r, r, r, r, r, r])
            cols = np.concatenate([c, C + c, 2 * C + la, 2 * C + ld, 2 * C + L + att, 2 * C + L + T + dfn])
            vals = np.concatenate([one * S, (home * S if ish else 0 * one), one * S, -one * S, one, one])
            return sp.csr_matrix((vals, (rows, cols)), shape=(n, 2 * C + L + 2 * T))

        self.XH, self.XA = build(h, a, hl, al, True), build(a, h, al, hl, False)
        self.done = df.done.to_numpy(); self.ts = df.ts.to_numpy()
        self.y = {}
        g = np.stack([df.hg, df.ag], 1).astype(float)
        sot = np.stack([df.hst, df.ast], 1).astype(float); sh = np.stack([df.hs, df["as"]], 1).astype(float)
        xg = np.stack([df.hxg, df.axg], 1).astype(float)
        # proxy de xG con tiros: coeficientes ajustados solo con la primera temporada
        ok = self.done & np.isfinite(sot).all(1) & np.isfinite(sh).all(1) & (df.season == df.season.min()).to_numpy()
        A = np.stack([sot[ok].ravel(), (sh - sot)[ok].ravel()], 1)
        self.shot_coef = np.linalg.lstsq(A, g[ok].ravel(), rcond=None)[0] if ok.sum() > 500 else np.array([0.28, 0.02])
        prox = sot * self.shot_coef[0] + (sh - sot) * self.shot_coef[1]
        q = np.where(np.isfinite(xg), xg, np.where(np.isfinite(prox), prox, g))
        w = self.p["goal_w"]
        self.y["goals"] = np.clip(w * g + (1 - w) * q, 0, None)
        self.y["corners"] = np.stack([df.hc, df.ac], 1).astype(float)
        self.y["cards"] = np.stack([df.hy + df.hr, df.ay + df.ar], 1).astype(float)
        self.y["fouls"] = np.stack([df.hf, df.af], 1).astype(float); self.y["shots"], self.y["sot"] = sh, sot
        self.models = {k: PoissonRegressor(alpha=self.p.get(k, {}).get("alpha", self.p["alpha"]), solver="lbfgs", max_iter=1500, tol=1e-5, warm_start=True) for k in self.y}

    def fit(self, kind, asof):
        y = self.y[kind]
        m = self.done & (self.ts < asof) & (self.ts > asof - self.p["window"]) & np.isfinite(y).all(1)
        ix = np.flatnonzero(m)
        w = 0.5 ** ((asof - self.ts[ix]) / self.p.get(kind, {}).get("half_life", self.p["half_life"]))
        X = sp.vstack([self.XH[ix], self.XA[ix]]).tocsr()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.models[kind].fit(X, np.concatenate([y[ix, 0], y[ix, 1]]), sample_weight=np.concatenate([w, w]))
        return self

    def predict(self, kind, ix):
        md = self.models[kind]
        return np.stack([md.predict(self.XH[ix]), md.predict(self.XA[ix])], 1)


def walk_forward(df, start_ts, step=7.0, kinds=("goals", "corners", "cards"), params=None, log=None, end_ts=None):
    """Predice cada semana usando solo los partidos anteriores a esa semana."""
    R = Rates(df, params)
    out = {k: np.full((len(df), 2), np.nan) for k in kinds}
    t, end = start_ts, end_ts or df.ts[df.done].max() + 1
    i = 0
    while t < end:
        ix = np.flatnonzero((R.ts >= t) & (R.ts < t + step) & R.done)
        if len(ix):
            for k in kinds:
                out[k][ix] = R.fit(k, t).predict(k, ix)
            i += 1
            if log and i % 20 == 0:
                log(f"  semana {i}")
        t += step
    return out, R

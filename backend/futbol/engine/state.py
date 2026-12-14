"""Estado en memoria del motor: ajuste actual y análisis de partidos próximos."""
from __future__ import annotations

import threading
from datetime import timedelta
from math import exp, log

import joblib
import numpy as np
from scipy.stats import norm
from sqlalchemy import select

from ..config import BOOKS_ES, COMPS, DATA, LEAGUES
from ..db import Match, Odd, Team, kv_get, now, session
from . import frame, players
from .markets import MARKETS, RELIAB, hits
from .matrix import N, count_pmf, devig, poisson_matrix, reconcile
from .rates import Rates
from .train import FORMAT, KIND, XG, adjusted, base_features, context, lg

NSIM = 40000
MIN_GAMES = 6


class State:
    def __init__(self):
        self.ready = False
        self.lock = threading.Lock()
        self.cache = {}

    def refit(self):
        f = DATA / "model.joblib"
        if not f.exists():
            return False
        try:
            art = joblib.load(f)
        except Exception:
            art = {}
        if art.get("format") != FORMAT:     # modelo de una versión anterior: hay que reentrenar
            return False
        df, elo = frame.sequential(frame.load())
        R = Rates(df)
        t = now().timestamp() / 86400
        ix = np.flatnonzero((~df.done.to_numpy()) & (df.ts.to_numpy() > t - 0.5) & (df.ts.to_numpy() < t + 45))
        for q, k, (a, b) in [(R, "goals", ("lh", "la")), (Rates(df, XG), "goals", ("xlh", "xla"))] + [(R, k, v) for k, v in KIND.items()]:
            df[a] = np.nan; df[b] = np.nan
            if len(ix):
                p = q.fit(k, t).predict(k, ix)
                df.loc[ix, a], df.loc[ix, b] = p[:, 0], p[:, 1]
        rows = {}
        if len(ix):
            up = base_features(df.loc[ix], art["rho"])
            up[["m1", "mx", "m2", "mo"]] = np.nan
            pr = art["meta"].predict(up)
            for i, (_, r) in enumerate(up.iterrows()):
                rows[int(r.id)] = {"row": r, "pr": {k: v[i] for k, v in pr.items()}}
        apps = players.load() if art["players"] else None
        shares = players.Shares(apps, t) if apps is not None and len(apps) else None
        with session() as s:
            rep = kv_get(s, "report", {})
            teams = {t.id: {"id": t.id, "name": t.name, "logo": t.logo, "league": t.league} for t in s.scalars(select(Team))}
        tl = frame.team_leagues(df)
        with self.lock:
            self.art, self.df, self.elo, self.rows, self.report, self.teams, self.tl = art, df, elo, rows, rep, teams, tl
            self.apps, self.shares, self.builders = apps, shares, {}
            self.fitted = now(); self.cache = {}; self.ready = True
        return True

    # ---------------------------------------------------------------- cuotas
    @staticmethod
    def odds(s, mid, user_id=None, es_only=True):
        """Cuotas vigentes por mercado/selección. Las de API caducan a los 4 días; a las 24 h se marcan como posiblemente desfasadas."""
        q = select(Odd).where(Odd.match_id == mid, Odd.current.is_(True))
        out = []
        for o in s.scalars(q):
            if o.user_id is not None and o.user_id != user_id:
                continue
            age = (now() - o.captured_at).total_seconds() / 3600
            if o.source != "manual" and age > 96:
                continue
            out.append({"book": o.book, "market": o.market, "sel": o.sel, "price": o.price, "source": o.source, "manual": o.source == "manual",
                        "at": o.captured_at.isoformat(), "age_h": round(age, 1), "stale": age > 24,
                        "es": o.book in BOOKS_ES or o.source == "manual"})
        return out

    @staticmethod
    def consensus(odds, market):
        """Media de probabilidades sin margen de los operadores con el mercado completo. Si alguno tiene cuotas de hoy, solo cuentan esos."""
        sels = MARKETS[market][1]
        for now_ in (True, False):
            by = {}
            for o in odds:
                if o["market"] == market and not o["manual"] and not (now_ and o["stale"]):
                    by.setdefault(o["book"], {})[o["sel"]] = o["price"]
            full = [[b[x] for x in sels] for b in by.values() if all(x in b for x in sels)]
            if full:
                break
        if market == "DC" and full:     # cada resultado cuenta en dos de las tres opciones: suman 2
            q = 1 / np.array(full)
            return np.minimum(2 * q / q.sum(1, keepdims=True), 0.999).mean(0)
        return devig(full).mean(0) if full else None

    # --------------------------------------------------------------- análisis
    def core(self, mid, odds):
        """Probabilidades coherentes del partido + muestra conjunta para correlaciones."""
        r = self.rows.get(mid)
        if not r:
            return None
        key = (mid, tuple(sorted((o["book"], o["market"], o["sel"], o["price"], o["stale"]) for o in odds if not o["manual"] and o["market"] in MARKETS)))
        if key in self.cache:
            return self.cache[key]
        row, pr, art = r["row"], r["pr"], self.art
        m3, mo = self.consensus(odds, "1X2"), self.consensus(odds, "OU2.5")
        b = art["meta"].blend(pr["F"][None], pr["Fo"][None], (m3 if m3 is not None else np.full(3, np.nan))[None],
                              np.array([mo[0] if mo is not None else np.nan]), pr["model"][None], np.array([pr["model_o"]]))
        fin, fo = b["final"][0], float(b["final_o"][0])
        # córneres y tarjetas según el favoritismo, los goles previstos y el árbitro
        o, e = art["refs"].get(row.referee or "", (0.0, 0.0)); ref = log((o + 60) / (e + 60))
        cx = context(row.to_frame().T.astype({k: float for v in KIND.values() for k in v}), *(np.array([v]) for v in ((m3[0], m3[2]) if m3 is not None else (pr["model"][0], pr["model"][2]))), np.array([mo[0] if mo is not None else pr["model_o"]]), ref)
        row = row.copy()
        for k in ("corners", "cards"):
            a, h = KIND[k]; f = float(adjusted(art["adj"], cx, k)[0]) / (row[a] + row[h])
            row[a] *= f; row[h] *= f
        M0 = poisson_matrix(row.lh, row.la, art["rho"])
        M = reconcile(M0, fin, fo)[0]; Mm = reconcile(M0, pr["model"], pr["model_o"])[0]
        sims = self._sample(M, row, mid)
        ph, pa = np.meshgrid(np.arange(N), np.arange(N), indexing="ij")
        grid = {"hg": ph, "ag": pa}
        pmf = {}
        for k, mu, phi in (("CO", row.mch + row.mca, art["phi"]["corners"]), ("HC", row.mch, art["phi_t"]["corners"]), ("AC", row.mca, art["phi_t"]["corners"]),
                           ("CA", row.mkh + row.mka, art["phi"]["cards"])):
            pmf[k] = count_pmf(mu, phi)
        probs = {}
        for mk, (_, sels) in MARKETS.items():
            for sl in sels:
                if mk[:2] in pmf:
                    over = float(pmf[mk[:2]][int(float(mk[2:]) + 1):].sum())
                    p = pm = over if sl == "over" else 1 - over
                else:
                    mask = hits(mk, sl, grid); p, pm = float(M[mask].sum()), float(Mm[mask].sum())
                probs[(mk, sl)] = (p, pm)
        # discrepancia entre modelos, en escala logit
        comp = [pr["pois"], pr["elo"], pr["gb"]] + ([m3] if m3 is not None else [])
        sd3 = np.std([lg(np.asarray(c, float)) for c in comp], axis=0)
        sdo = float(np.std([lg(x) for x in [pr["pois_o"], pr["gb_o"]] + ([mo[0]] if mo is not None else [])]))
        out = {"M": M, "probs": probs, "sims": sims, "lh": float((M * ph).sum()), "la": float((M * pa).sum()), "raw_l": (float(row.lh), float(row.la)),
               "id": mid, "row": row, "ref": ref if e > 40 else None, "mch": float(row.mch), "mca": float(row.mca), "mk": float(row.mkh + row.mka), "pmf": pmf,
               "components": {"Poisson": pr["pois"], "Elo": pr["elo"], "Aprendizaje automático": pr["gb"], "Modelo propio": pr["model"], "Mercado sin margen": m3, "Estimación final": fin},
               "components_ou": {"Poisson": pr["pois_o"], "Aprendizaje automático": pr["gb_o"], "Modelo propio": pr["model_o"], "Mercado sin margen": mo[0] if mo is not None else None, "Estimación final": fo},
               "sd": {"res": float(sd3.mean()), "ou": sdo}, "has_market": m3 is not None, "n": (int(row.nh), int(row.na)),
               "elo": (float(row.eh), float(row.ea)), "rest": (float(row.rh), float(row.ra)), "load14": (int(row.ch14), int(row.ca14)), "comp": row.comp}
        out["enough"] = min(out["n"]) >= MIN_GAMES
        if len(self.cache) > 600:
            self.cache.clear()
        self.cache[key] = out
        return out

    def _sample(self, M, row, seed):
        """Marcadores desde la matriz; córneres y tarjetas ligados al total de goles por cópula gaussiana."""
        rng = np.random.default_rng(seed)
        idx = rng.choice(N * N, NSIM, p=M.ravel())
        hg, ag = idx // N, idx % N
        tot = hg + ag
        pt = np.bincount((np.add.outer(np.arange(N), np.arange(N))).ravel(), M.ravel())
        cdf = np.concatenate([[0], np.cumsum(pt)])
        z = norm.ppf(np.clip(cdf[tot] + rng.random(NSIM) * pt[tot], 1e-6, 1 - 1e-6))
        g = {"hg": hg, "ag": ag}
        for k, mu, phi in (("co", row.mch + row.mca, self.art["phi"]["corners"]), ("ca", row.mkh + row.mka, self.art["phi"]["cards"])):
            rho = self.art["corr"]["corners" if k == "co" else "cards"]
            u = norm.cdf(rho * z + np.sqrt(1 - rho ** 2) * rng.standard_normal(NSIM))
            g[k] = np.searchsorted(np.cumsum(count_pmf(mu, phi)), u)
        g["hc"] = rng.binomial(g["co"], row.mch / (row.mch + row.mca)); g["ac"] = g["co"] - g["hc"]
        return g

    def sd_for(self, core, market):
        s = core["sd"]["res"] if market in ("1X2", "DC") else core["sd"]["ou"]
        if market[:2] in ("HG", "AG", "BT"):
            s = (core["sd"]["res"] + core["sd"]["ou"]) / 2
        n = max(min(core["n"]), 1)
        return float(np.sqrt(max(s, 0.05) ** 2 + 0.9 / n * 0.25 + (0.02 if market[:2] in ("CO", "HC", "AC", "CA") else 0)))

    def reliability(self, market):
        """0-1 según cuánto mejora el modelo a la frecuencia base fuera de muestra, y su calibración."""
        r = (self.report.get("markets") or {}).get(RELIAB.get(market, market))
        if not r:
            return 0.3
        sk = max(0.0, min(r["skill"] / 0.07, 1.0)); ec = max(0.0, 1 - (r["ece"] or 0) / 0.05)
        return round(0.75 * sk + 0.25 * ec, 3) if r["skill"] > 0 else 0.0

    def confidence(self, core, market):
        data = min(min(core["n"]) / 30, 1)
        agree = max(0.0, 1 - self.sd_for(core, market) / 0.45)
        rel = self.reliability(market)
        mk = 1.0 if core["has_market"] else 0.0
        sc = 0.2 * data + 0.25 * agree + 0.4 * rel + 0.15 * mk
        if core["comp"] not in LEAGUES:
            sc *= 0.8
        if rel == 0:
            sc = min(sc, 0.4)
        sc = round(100 * sc)
        return {"score": sc, "level": "Alta" if sc >= 78 else "Media" if sc >= 50 else "Baja", "data": round(data, 2), "agree": round(agree, 2), "reliability": rel}

    def ev(self, p, price):
        """(valor esperado bruto, valor esperado corregido con el rendimiento real del backtest)."""
        raw = p * price - 1
        a = self.report.get("ev_adj") or {"a": 0, "b": 1}
        return round(raw, 4), round(min(raw, a["a"] + a["b"] * raw), 4)

    def range(self, p, sd):
        l = log(p / (1 - p)) if 0 < p < 1 else 0
        return [round(1 / (1 + exp(-(l - 1.28 * sd))), 4), round(1 / (1 + exp(-(l + 1.28 * sd))), 4)]


STATE = State()

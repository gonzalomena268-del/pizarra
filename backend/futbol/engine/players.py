"""Pronósticos por jugador para «Crear apuesta»: faltas cometidas y recibidas, tiros, goles, asistencias y tarjetas.

Para cada jugador se estima qué parte del total de su equipo le corresponde por cada 90 minutos. Con pocos partidos, la
estimación se acerca a la media de su posición. Esa parte se aplica al total previsto del equipo en el partido.
Todas las probabilidades son condicionadas a que el jugador sea titular.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sqlalchemy import text

from ..db import engine

STATS = ("fc", "fa", "sh", "sot", "g", "a", "yc")
# mercado -> (nombre, estadística, líneas)
PM = {"FC": ("Faltas cometidas", (0.5, 1.5, 2.5)), "FR": ("Faltas recibidas", (0.5, 1.5, 2.5)), "TI": ("Tiros", (0.5, 1.5, 2.5)), "TP": ("Tiros a puerta", (0.5, 1.5)),
      "GO": ("Marca", (0.5,)), "AS": ("Da una asistencia", (0.5,)), "GA": ("Marca o asiste", (0.5,)), "TA": ("Recibe tarjeta", (0.5,))}
SRC = {"FC": "fc", "FR": "fa", "TI": "sh", "TP": "sot", "GO": "g", "AS": "a", "TA": "yc"}
PARAMS = {"hl": 250.0, "n0": {"fc": 7.0, "fa": 4.0, "sh": 4.0, "sot": 8.0, "g": 28.0, "a": 36.0, "yc": 30.0}}
GROUPS = {"G": 0, "CB": 1, "FB": 2, "CM": 3, "AM": 4, "FW": 5}


def group(p):
    p = (p or "").upper()
    if not p or p == "SUB":
        return -1
    h = p.split("-")[0]
    if h == "G":
        return 0
    if h in ("CD", "CB", "SW", "D"):
        return 1
    if h in ("LB", "RB", "LWB", "RWB", "WB"):
        return 2
    if h in ("CM", "DM", "M"):
        return 3
    if h in ("AM", "LM", "RM"):
        return 4
    return 5


def load():
    with engine.connect() as c:
        a = pd.read_sql(text("SELECT a.match_id, a.player_id, a.team_id, a.home, a.starter, a.mins, a.pos, a.fc, a.fa, a.sh, a.sot, a.g, a.a, a.yc, a.rc, p.pos AS ppos, m.kickoff, m.comp "
                             "FROM appearances a JOIN matches m ON m.id = a.match_id JOIN players p ON p.id = a.player_id"), c)
    a["ts"] = pd.to_datetime(a.pop("kickoff"), utc=True, format="mixed").astype("datetime64[ns, UTC]").astype("int64") / 86400e9
    for k in ("home", "starter"):
        a[k] = a[k].astype(bool)
    a["yc"] = np.minimum(a.yc + a.rc, 1)
    g = a.pos.map(group)
    a["grp"] = np.where(g >= 0, g, a.ppos.map(group))
    a = a.sort_values("ts").reset_index(drop=True)
    for k in STATS:
        a["T_" + k] = a.groupby(["match_id", "team_id"])[k].transform("sum")
    return a


class Shares:
    """Parte del total del equipo por jugador, con los partidos anteriores a `asof`."""

    def __init__(self, a, asof, params=None):
        p = params or PARAMS
        d = a[(a.ts < asof) & (a.mins > 0)]
        w = 0.5 ** ((asof - d.ts.to_numpy()) / p["hl"]); m = d.mins.to_numpy() / 90
        x = pd.DataFrame({"pid": d.player_id.to_numpy(), "grp": d.grp.to_numpy(), "w": w, "wm": w * m, "ws": w * d.starter.to_numpy(), "wsm": w * d.starter.to_numpy() * d.mins.to_numpy()})
        x["qx"] = w * (0.28 * d.sot + 0.02 * (d.sh - d.sot)).to_numpy(); x["qe"] = w * m * (0.28 * d.T_sot + 0.02 * (d.T_sh - d.T_sot)).to_numpy()
        for k in STATS:
            x["c_" + k] = w * d[k].to_numpy(); x["e_" + k] = w * m * d["T_" + k].to_numpy()
        self.tot = {k: float(x["e_" + k].sum() / x.wm.sum()) for k in STATS}
        gp = x[x.grp >= 0].groupby("grp").sum()
        # posición habitual: la más jugada
        pos = x[x.grp >= 0].groupby(["pid", "grp"]).wm.sum().reset_index().sort_values("wm").drop_duplicates("pid", keep="last").set_index("pid").grp
        P = x.drop(columns="grp").groupby("pid").sum(); P["grp"] = pos.reindex(P.index).fillna(-1).astype(int)
        self.P, n0 = P, p["n0"]
        mean = lambda c, e: {**{int(i): float(gp[c][i] / gp[e][i]) for i in gp.index if gp[e][i] > 0}, -1: float(x[c].sum() / x[e].sum())}
        pri = lambda c, e: P.grp.map(mean(c, e)).to_numpy()
        self.s, self.prior = {}, {}
        qs = (P.qx + n0["sh"] * self._u(x, "qe") * pri("qx", "qe")) / (P.qe + n0["sh"] * self._u(x, "qe"))
        for k in STATS:
            self.prior[k] = mean("c_" + k, "e_" + k)
            b = qs.to_numpy() * self.ratio(x) if k == "g" else pri("c_" + k, "e_" + k)
            self.s[k] = (P["c_" + k] + n0[k] * self.tot[k] * b) / (P["e_" + k] + n0[k] * self.tot[k])
        self.mins = (P.wsm + 3 * 78) / (P.ws + 3)

    @staticmethod
    def _u(x, c):
        return float(x[c].sum() / x.wm.sum())

    @staticmethod
    def ratio(x):
        return float((x.c_g.sum() / x.e_g.sum()) / (x.qx.sum() / x.qe.sum()))

    def means(self, pid, T, grp=None):
        """Media esperada por estadística. pid: ids; T: totales previstos de su equipo (dict de arrays)."""
        mm = self.mins.reindex(pid).fillna(78).to_numpy() / 90
        g = np.full(len(pid), -1) if grp is None else np.asarray(grp)
        out = {}
        for k in STATS:
            pr = np.array([self.prior[k].get(int(i), self.prior[k][-1]) for i in g])
            s = self.s[k].reindex(pid).to_numpy(float); s = np.where(np.isfinite(s), s, pr)
            out[k] = np.clip(s * mm * T[k], 1e-4, None)
        return out


def tail(mu, phi, line):
    """P(más de `line`) con binomial negativa de varianza phi·media (Poisson si phi≈1)."""
    mu = np.asarray(mu, float); k = int(line + 0.5); r = mu / max(phi - 1, 1e-9)
    if phi <= 1.01:
        p = np.exp(-mu); s = p.copy()
        for i in range(1, k):
            p = p * mu / i; s = s + p
    else:
        p = phi ** -r; s = p.copy()
        for i in range(1, k):
            p = p * (i - 1 + r) / i * (1 - 1 / phi); s = s + p
    return np.clip(1 - s, 1e-5, 1 - 1e-5)


def lg(p):
    return np.log(p / (1 - p))


def value(d, mk):
    """Dato real para un mercado (fila o DataFrame de apariciones)."""
    return d["g"] + d["a"] if mk == "GA" else d[SRC[mk]]


def raw_prob(mu, mk, line, phi):
    if mk == "GA":
        return 1 - np.exp(-(mu["g"] + mu["a"]))
    return tail(mu[SRC[mk]], phi.get(SRC[mk], 1.0), line)


def totals(df):
    """Totales previstos por partido y lado a partir del DataFrame con las columnas del ajuste."""
    o = {}
    for side, (f, fo, s, st, l, k) in {True: ("mfh", "mfa", "msh", "msth", "lh", "mkh"), False: ("mfa", "mfh", "msa", "msta", "la", "mka")}.items():
        o[side] = pd.DataFrame({"fc": df[f], "fa": df[fo] * 0.96, "sh": df[s], "sot": df[st], "g": df[l], "a": df[l], "yc": df[k]}, index=df.index)
    return o


def backtest(a, df, start, params=None, step=7.0):
    """Predicción semanal hacia delante para los titulares reales de cada partido."""
    d = df.set_index("id"); T = totals(d); ok = d.index[np.isfinite(pd.concat([T[True], T[False]], axis=1)).all(axis=1)]
    s = a[(a.ts >= start) & a.starter & a.match_id.isin(ok)]
    out = []
    for t in np.arange(start, a.ts.max() + 0.01, step):
        x = s[(s.ts >= t) & (s.ts < t + step)]
        if x.empty:
            continue
        S = Shares(a, t, params)
        tt = {k: np.where(x.home, T[True][k].reindex(x.match_id).to_numpy(), T[False][k].reindex(x.match_id).to_numpy()) for k in STATS}
        mu = S.means(x.player_id.to_numpy(), tt, x.grp.to_numpy())
        o = x[["match_id", "player_id", "ts", "comp", "grp", "mins", *STATS]].copy()
        for k in STATS:
            o["m_" + k] = mu[k]
        o["n"] = S.P.w.reindex(x.player_id).fillna(0).to_numpy()
        out.append(o)
    return pd.concat(out).reset_index(drop=True)


def bll(p, y):
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def fit_cal(b):
    """Escala, dispersión y recalibración logística de cada mercado, con las filas de `b`."""
    sc, phi = {}, {}
    for k in STATS:
        sc[k] = float(b[k].sum() / b["m_" + k].sum())
        m = b["m_" + k] * sc[k]
        phi[k] = float(max(((b[k] - m) ** 2).sum() / m.sum(), 1.0)) if k in ("fc", "fa", "sh", "sot") else 1.0
    mu = {k: b["m_" + k].to_numpy() * sc[k] for k in STATS}
    cal = {}
    for mk, (_, lines) in PM.items():
        for ln in lines:
            x = lg(raw_prob(mu, mk, ln, phi)); y = (value(b, mk) > ln).to_numpy(float)
            f = lambda v: bll(np.clip(1 / (1 + np.exp(-(v[0] + v[1] * x))), 1e-6, 1 - 1e-6), y)
            cal[f"{mk}{ln}"] = [round(float(v), 4) for v in minimize(f, [0.0, 1.0], method="Nelder-Mead").x]
    # tarjeta según las faltas cometidas: tasa = c0 + c1·faltas
    c1 = float(np.cov(b.fc, b.yc)[0, 1] / b.fc.var()); c0 = float(b.yc.mean() - c1 * b.fc.mean())
    return {"scale": sc, "phi": phi, "cal": cal, "card": [round(max(c0, 1e-3), 4), round(c1, 4)]}


def prob(mu, mk, line, c):
    a, b = c["cal"][f"{mk}{line}"]
    return 1 / (1 + np.exp(-(a + b * lg(np.clip(raw_prob(mu, mk, line, c["phi"]), 1e-5, 1 - 1e-5)))))


# Precio de la casa y probabilidad. Ajustado con las cuotas de apertura de DraftKings y el resultado real de 60.000 selecciones
# de titulares (agosto-diciembre de 2026). MIX: logit(p) = a + b·logit(modelo) + c·logit(1/cuota). En partidos no usados en
# el ajuste baja el error medio (0,4474 -> 0,4451) y, sobre todo, corrige el exceso de optimismo justo donde modelo y casa discrepan, que es
# donde se fijaría el buscador de propuestas. MARGIN: logit(1/cuota) = a + b·logit(p), el precio habitual cuando nadie ha publicado cuota.
MIX = {"AS0.5": (0.221, 0.581, 0.702), "FC0.5": (-0.268, 0.838, 0.267), "FR0.5": (-0.162, 0.852, 0.199), "TI0.5": (-0.305, 0.612, 0.352), "TI2.5": (-0.121, 0.802, 0.23),
       "FC1.5": (-0.187, 0.742, 0.503), "FR1.5": (-0.204, 0.685, 0.567), "GO0.5": (-0.093, 0.426, 0.665), "TA0.5": (0.432, 0.585, 0.816),
       "TI1.5": (-0.161, 0.709, 0.284), "TP0.5": (-0.266, 0.536, 0.516), "TP1.5": (0.087, 0.814, 0.371)}
MARGIN = {"AS0.5": (-0.107, 0.749), "FC0.5": (0.836, 0.873), "FC1.5": (0.296, 0.517), "FR0.5": (0.805, 0.836), "FR1.5": (0.381, 0.687), "GO0.5": (-0.038, 0.79), "TA0.5": (-0.535, 0.481),
          "TI0.5": (0.785, 1.075), "TI1.5": (0.844, 1.012), "TI2.5": (0.715, 0.906), "TP0.5": (0.519, 0.853), "TP1.5": (0.091, 0.7)}
MARGIN.update({"GA0.5": MARGIN["GO0.5"], "FC2.5": MARGIN["TI2.5"], "FR2.5": MARGIN["TI2.5"]})


def _sg(v):
    return float(1 / (1 + np.exp(-v)))


def mix(p, price, code):
    """Probabilidad que combina el modelo con el precio publicado para ese jugador."""
    if not price or code not in MIX:
        return float(p)
    a, b, c = MIX[code]; q = np.clip([p, 1 / price], 0.001, 0.999)
    # tope: en las pruebas, ningún grupo con supuesto valor (cuota x probabilidad > 1) lo tuvo de verdad
    return float(np.clip(min(_sg(a + b * lg(q[0]) + c * lg(q[1])), q[1]), 1e-4, 1 - 1e-4))


def typical(p, code):
    """Cuota que suelen pagar las casas por una selección de jugador con esa probabilidad: siempre por debajo de la justa."""
    a, b = MARGIN[code]; p = float(np.clip(p, 0.001, 0.999))
    return round(max(1 / max(_sg(a + b * lg(p)), min(p * 1.1, 0.995)), 1.01), 2)


def evaluate(b, log=print):
    """Ajusta con el primer 60 % del periodo y mide en el 40 % final."""
    cut = float(b.ts.quantile(0.6)); tr, te = b[b.ts < cut], b[b.ts >= cut]
    c = fit_cal(tr); mu = {k: te["m_" + k].to_numpy() * c["scale"][k] for k in STATS}
    rep = {}
    for mk, (name, lines) in PM.items():
        for ln in lines:
            p = prob(mu, mk, ln, c); y = (value(te, mk) > ln).to_numpy(float); base = float((value(tr, mk) > ln).mean())
            gb = (value(tr, mk) > ln).groupby(tr.grp).mean(); pg = np.clip(te.grp.map(gb).fillna(base).to_numpy(float), 1e-3, 1 - 1e-3)
            bins = np.clip((p * 10).astype(int), 0, 9)
            cal = [{"p": round(float(p[bins == i].mean()), 4), "real": round(float(y[bins == i].mean()), 4), "n": int((bins == i).sum())} for i in range(10) if (bins == i).sum() >= 50]
            n = sum(x["n"] for x in cal)
            rep[f"{mk}{ln}"] = {"name": name, "line": ln, "n": len(y), "base": round(base, 4), "est": round(float(p.mean()), 4), "real": round(float(y.mean()), 4), "ll": round(bll(p, y), 4), "skill": round(1 - bll(p, y) / bll(np.full(len(y), base), y), 4),
                                "skill_pos": round(1 - bll(p, y) / bll(pg, y), 4), "ece": round(sum(abs(x["p"] - x["real"]) * x["n"] for x in cal) / n, 4), "calibration": cal}
            log(f"  {mk}{ln}: base {base:.3f} mejora {rep[f'{mk}{ln}']['skill']:+.4f} sobre posición {rep[f'{mk}{ln}']['skill_pos']:+.4f} ece {rep[f'{mk}{ln}']['ece']}")
    return rep

"""Catálogo de mercados: etiquetas, evaluación sobre marcadores simulados y liquidación con resultados reales."""
from __future__ import annotations

import numpy as np

OU = ("over", "under")
MARKETS = {
    "1X2": ("Resultado final", ("1", "X", "2")),
    "DC": ("Doble oportunidad", ("1X", "12", "X2")),
    "OU1.5": ("Goles totales 1,5", OU), "OU2.5": ("Goles totales 2,5", OU), "OU3.5": ("Goles totales 3,5", OU),
    "BTTS": ("Ambos equipos marcan", ("yes", "no")),
    "HG0.5": ("Goles del local 0,5", OU), "HG1.5": ("Goles del local 1,5", OU),
    "AG0.5": ("Goles del visitante 0,5", OU), "AG1.5": ("Goles del visitante 1,5", OU),
    "CO8.5": ("Córneres totales 8,5", OU), "CO9.5": ("Córneres totales 9,5", OU), "CO10.5": ("Córneres totales 10,5", OU),
    "HC4.5": ("Córneres del local 4,5", OU), "AC4.5": ("Córneres del visitante 4,5", OU),
    "CA3.5": ("Tarjetas totales 3,5", OU), "CA4.5": ("Tarjetas totales 4,5", OU), "CA5.5": ("Tarjetas totales 5,5", OU),
}
GROUPS = {"Resultado": ["1X2", "DC"], "Goles": ["OU1.5", "OU2.5", "OU3.5", "BTTS"], "Goles por equipo": ["HG0.5", "HG1.5", "AG0.5", "AG1.5"],
          "Córneres": ["CO8.5", "CO9.5", "CO10.5", "HC4.5", "AC4.5"], "Tarjetas": ["CA3.5", "CA4.5", "CA5.5"]}
# mercado del que se toma la fiabilidad histórica cuando no se evalúa directamente
RELIAB = {"HC4.5": "CO9.5", "AC4.5": "CO9.5"}


def label(market, sel, home="Local", away="Visitante"):
    if market == "1X2":
        return {"1": f"Gana {home}", "X": "Empate", "2": f"Gana {away}"}[sel]
    if market == "DC":
        return {"1X": f"{home} o empate", "12": f"{home} o {away}", "X2": f"Empate o {away}"}[sel]
    if market == "BTTS":
        return "Ambos marcan" if sel == "yes" else "No marcan ambos"
    k, ln = market[:2], market[2:].replace(".", ",")
    side = "Más" if sel == "over" else "Menos"
    what = {"OU": "goles", "HG": f"goles de {home}", "AG": f"goles de {away}", "CO": "córneres", "HC": f"córneres de {home}",
            "AC": f"córneres de {away}", "CA": "tarjetas"}[k]
    return f"{side} de {ln} {what}"


def hits(market, sel, g):
    """g: dict con hg, ag, co, hc, ac, ca (arrays). Devuelve máscara booleana."""
    hg, ag = g["hg"], g["ag"]
    if market == "1X2":
        return {"1": hg > ag, "X": hg == ag, "2": hg < ag}[sel]
    if market == "DC":
        return {"1X": hg >= ag, "12": hg != ag, "X2": hg <= ag}[sel]
    if market == "BTTS":
        b = (hg > 0) & (ag > 0)
        return b if sel == "yes" else ~b
    v = {"OU": lambda: hg + ag, "HG": lambda: hg, "AG": lambda: ag, "CO": lambda: g["co"], "HC": lambda: g["hc"],
         "AC": lambda: g["ac"], "CA": lambda: g["ca"]}[market[:2]]()
    c = float(market[2:])
    return v > c if sel == "over" else v < c


def settle(market, sel, m):
    """True/False con el resultado real, o None si aún falta el dato."""
    if m.status != "finished" or m.hg is None or m.ag is None:
        return None
    g = {"hg": np.int64(m.hg), "ag": np.int64(m.ag)}
    if market[:2] in ("CO", "HC", "AC"):
        if m.hc is None or m.ac is None:
            return None
        g.update(co=np.int64(m.hc + m.ac), hc=np.int64(m.hc), ac=np.int64(m.ac))
    if market[:2] == "CA":
        if None in (m.hy, m.ay):
            return None
        g["ca"] = np.int64(m.hy + m.ay + (m.hr or 0) + (m.ar or 0))
    return bool(hits(market, sel, g))


def valid(market, sel):
    return market in MARKETS and sel in MARKETS[market][1]

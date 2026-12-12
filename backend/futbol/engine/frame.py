"""Carga de partidos a DataFrame y variables secuenciales (Elo, forma, descanso) sin mirar al futuro."""
from __future__ import annotations

from collections import defaultdict, deque

import numpy as np
import pandas as pd
from sqlalchemy import text

from ..config import COMPS, LEAGUES
from ..db import engine

COLS = ("id comp season kickoff home_id away_id status neutral hg ag hthg htag hxg axg hs \"as\" hst ast hf af hc ac hy ay hr ar "
        "hposs aposs hist_odds stats_source referee").split()


def load() -> pd.DataFrame:
    with engine.connect() as c:
        df = pd.read_sql(text(f"SELECT {', '.join(COLS)} FROM matches WHERE status <> 'postponed'"), c)
    df["kickoff"] = pd.to_datetime(df["kickoff"], utc=True, format="mixed").astype("datetime64[ns, UTC]")
    for c in ("hg ag hthg htag hxg axg hs as hst ast hf af hc ac hy ay hr ar hposs aposs").split():
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.sort_values(["kickoff", "id"]).reset_index(drop=True)
    df["done"] = (df.status == "finished") & df.hg.notna() & df.ag.notna()
    df["neutral"] = df.neutral.fillna(False).astype(bool)
    df["ts"] = df.kickoff.astype("int64") / 86400e9
    return df


def team_leagues(df):
    """(equipo, temporada) -> liga doméstica."""
    d = df[df.comp.isin(LEAGUES)]
    out = {}
    for c, s, h, a in zip(d.comp, d.season, d.home_id, d.away_id):
        out[(h, s)] = c; out[(a, s)] = c
    return out


ELO_HOME = 62.0
ELO_START = {1: 1500.0, 2: 1380.0, 3: 1270.0, 4: 1180.0}


def sequential(df, k=20.0):
    """Recorre los partidos en orden y guarda, para cada uno, lo conocido ANTES del inicio."""
    tl = team_leagues(df)
    elo, hist = {}, defaultdict(lambda: deque(maxlen=10))
    dates = defaultdict(deque)
    n = len(df)
    cols = {c: np.full(n, np.nan) for c in ("eh", "ea", "fh", "fa", "gh", "ga_", "rh", "ra", "ch14", "ca14", "nh", "na")}

    def start(t, s):
        lg = tl.get((t, s))
        return ELO_START[COMPS[lg]["tier"]] if lg else 1420.0

    for i, (s, h, a, ts, done, hg, ag, neu) in enumerate(zip(df.season, df.home_id, df.away_id, df.ts, df.done, df.hg, df.ag, df.neutral)):
        for t in (h, a):
            if t not in elo:
                elo[t] = start(t, s)
        cols["eh"][i], cols["ea"][i] = elo[h], elo[a]
        for t, f, g, r, c14, cnt in ((h, "fh", "gh", "rh", "ch14", "nh"), (a, "fa", "ga_", "ra", "ca14", "na")):
            q = list(hist[t])[-5:]
            if q:
                cols[f][i] = np.mean([x[0] for x in q]); cols[g][i] = np.mean([x[1] for x in q])
            d = dates[t]
            past = [x for x in d if x < ts - 0.2]
            cols[r][i] = min(ts - past[-1], 21) if past else 21
            cols[c14][i] = sum(x > ts - 14 for x in past)
            cols[cnt][i] = sum(x > ts - 365 for x in past)
        if done:
            exp = 1 / (1 + 10 ** (-(elo[h] - elo[a] + (0 if neu else ELO_HOME)) / 400))
            res = 1.0 if hg > ag else 0.5 if hg == ag else 0.0
            gd = abs(hg - ag)
            mult = 1 if gd <= 1 else 1.5 if gd == 2 else (11 + gd) / 8
            dlt = k * mult * (res - exp)
            elo[h] += dlt; elo[a] -= dlt
            hist[h].append((3 * (hg > ag) + (hg == ag), hg - ag)); hist[a].append((3 * (ag > hg) + (hg == ag), ag - hg))
            for t in (h, a):
                dates[t].append(ts)
                while dates[t] and dates[t][0] < ts - 366:
                    dates[t].popleft()
    for c, v in cols.items():
        df[c] = v
    return df, elo

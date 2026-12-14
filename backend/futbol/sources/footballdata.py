"""football-data.co.uk: resultados, estadísticas, xG y cuotas (CSV públicos)."""
from __future__ import annotations

import io
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import pandas as pd
from sqlalchemy import select

from ..config import BOOKS, COMPS, DATA, FIRST_SEASON, LEAGUES
from ..db import Match, Odd, Team, kv_set, now, session
from .http import get

NAME = "football-data.co.uk"
BASE = "https://football-data.co.uk"
LONDON = ZoneInfo("Europe/London")
INT = {"FTHG": "hg", "FTAG": "ag", "HTHG": "hthg", "HTAG": "htag", "HS": "hs", "AS": "as_", "HST": "hst", "AST": "ast",
       "HF": "hf", "AF": "af", "HC": "hc", "AC": "ac", "HY": "hy", "AY": "ay", "HR": "hr", "AR": "ar"}


def current_season(d=None):
    d = d or now()
    return d.year if d.month >= 7 else d.year - 1


def _read(content: bytes) -> pd.DataFrame:
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(content), encoding=enc, on_bad_lines="skip")
        except UnicodeDecodeError:
            continue
    return pd.DataFrame()


def season_csv(div, season, refresh=False):
    """Devuelve (DataFrame, fecha de publicación). Las temporadas cerradas se guardan en disco."""
    f = DATA / "raw" / f"{div}_{season}.csv"
    closed = season < current_season()
    if f.exists() and closed and not refresh:
        return _read(f.read_bytes()), None
    r = get(f"{BASE}/mmz4281/{season % 100:02d}{(season + 1) % 100:02d}/{div}.csv")
    time.sleep(0.6)
    if r is None or b"HomeTeam" not in r.content[:300]:
        return None, None
    f.write_bytes(r.content)
    lm = r.headers.get("last-modified")
    return _read(r.content), (parsedate_to_datetime(lm) if lm else now())


def _ko(row):
    d = str(row["Date"])
    fmt = "%d/%m/%Y" if len(d.split("/")[-1]) == 4 else "%d/%m/%y"
    t = row.get("Time")
    t = t if isinstance(t, str) and ":" in t else "15:00"
    return datetime.strptime(f"{d} {t}", fmt + " %H:%M").replace(tzinfo=LONDON).astimezone(timezone.utc)


def _num(v):
    try:
        v = float(v)
        return None if v != v else v
    except (TypeError, ValueError):
        return None


def _hist_odds(row):
    o = {}
    for k, c in {"h": "AvgH", "d": "AvgD", "a": "AvgA", "o": "Avg>2.5", "u": "Avg<2.5",
                 "mh": "MaxH", "md": "MaxD", "ma": "MaxA", "mo": "Max>2.5", "mu": "Max<2.5",
                 "ch": "AvgCH", "cd": "AvgCD", "ca": "AvgCA", "co": "AvgC>2.5", "cu": "AvgC<2.5",
                 "bh": "B365H", "bd": "B365D", "ba": "B365A", "bo": "B365>2.5", "bu": "B365<2.5",
                 "wh": "BWH", "wd": "BWD", "wa": "BWA"}.items():
        v = _num(row.get(c))
        if v and v > 1:
            o[k] = v
    return o or None


def _team(s, cache, name, div):
    t = cache.get(name)
    if not t:
        t = Team(name=name, fd_name=name, country=COMPS[div]["country"], league=div)
        s.add(t); s.flush(); cache[name] = t
    return t


def ingest_season(div, season):
    df, pub = season_csv(div, season)
    if df is None:
        return 0
    df = df.dropna(subset=["HomeTeam", "AwayTeam", "Date"])
    stamp = pub or now()
    with session() as s:
        teams = {t.fd_name: t for t in s.scalars(select(Team).where(Team.fd_name.isnot(None)))}
        have = {(m.home_id, m.away_id): m for m in s.scalars(select(Match).where(Match.comp == div, Match.season == season))}
        # Escocia y Bélgica repiten emparejamientos: se usa también la fecha
        multi = df.duplicated(["HomeTeam", "AwayTeam"], keep=False)
        n = 0
        for (_, row), dup in zip(df.iterrows(), multi):
            hg, ag = _num(row.get("FTHG")), _num(row.get("FTAG"))
            if hg is None or ag is None:
                continue
            h, a = _team(s, teams, row["HomeTeam"], div), _team(s, teams, row["AwayTeam"], div)
            if season >= current_season():
                h.league = a.league = div
            ko = _ko(row)
            m = have.get((h.id, a.id))
            if m is not None and (dup or div in ("SC0", "SC1", "B1", "G1")) and abs(m.kickoff - ko) > timedelta(days=4):
                m = next((x for x in s.scalars(select(Match).where(
                    Match.comp == div, Match.season == season, Match.home_id == h.id, Match.away_id == a.id))
                    if abs(x.kickoff - ko) <= timedelta(days=4)), None)
            if m is None:
                m = Match(comp=div, season=season, kickoff=ko, home_id=h.id, away_id=a.id, source=NAME)
                s.add(m)
                have[(h.id, a.id)] = m
                if dup:
                    s.flush()
            elif m.stats_source == NAME and m.hs is not None and season < current_season():
                continue
            if not (m.espn_id and abs(m.kickoff - ko) > timedelta(days=4)):  # fecha errónea en el CSV: manda el calendario
                m.kickoff = ko
            m.status = "finished"; m.minute = None
            for c, f in INT.items():
                v = _num(row.get(c))
                if v is not None:
                    setattr(m, f, int(v))
            m.hxg, m.axg = _num(row.get("HxG")), _num(row.get("AxG"))
            ref = row.get("Referee")
            m.referee = ref.strip() if isinstance(ref, str) and ref.strip() else m.referee
            m.hist_odds = _hist_odds(row)
            m.stats_source = NAME; m.stats_at = stamp; m.updated_at = now()
            n += 1
    return n


def ingest_all(refresh_only=False, log=print):
    cur = current_season()
    seasons = [cur] if refresh_only else range(FIRST_SEASON, cur + 1)
    total, errors = 0, []
    for div in LEAGUES:
        for y in seasons:
            try:
                total += ingest_season(div, y)
            except Exception as e:
                errors.append(f"{div} {y}: {e}")
        log(f"{div}: {total} partidos acumulados")
    with session() as s:
        kv_set(s, "source:footballdata", {"ok": not errors, "errors": errors[:5], "rows": total})
    return total, errors


def upsert_odds(s, match_id, book, market, sel, price, source, captured, user_id=None):
    """Inserta una cuota solo si cambia; la anterior queda como histórico."""
    q = select(Odd).where(Odd.match_id == match_id, Odd.book == book, Odd.market == market, Odd.sel == sel,
                          Odd.current.is_(True), Odd.user_id == user_id if user_id else Odd.user_id.is_(None))
    old = s.scalars(q).first()
    if old:
        if source != "manual" and captured < old.captured_at:     # otra fuente ya trae un precio más reciente de esa casa
            return False
        if abs(old.price - price) < 1e-9:
            old.seen_at = now()
            if captured > old.captured_at and source != "manual":
                old.captured_at = captured
            return False
        old.current = False
    s.add(Odd(match_id=match_id, book=book, market=market, sel=sel, price=price, source=source,
              user_id=user_id, captured_at=captured, seen_at=now(), current=True))
    return True


def ingest_fixtures():
    """Próxima jornada con cuotas de varios operadores."""
    r = get(f"{BASE}/fixtures.csv")
    if r is None:
        raise RuntimeError("fixtures.csv no disponible")
    df = _read(r.content).dropna(subset=["HomeTeam", "AwayTeam"])
    lm = r.headers.get("last-modified")
    pub = parsedate_to_datetime(lm) if lm else now()
    n = odds = 0
    with session() as s:
        teams = {t.fd_name: t for t in s.scalars(select(Team).where(Team.fd_name.isnot(None)))}
        for _, row in df.iterrows():
            div = row["Div"]
            if div not in LEAGUES:
                continue
            ko = _ko(row)
            h, a = _team(s, teams, row["HomeTeam"], div), _team(s, teams, row["AwayTeam"], div)
            q = select(Match).where(Match.home_id == h.id, Match.away_id == a.id, Match.comp == div, Match.season == current_season(ko))
            if div in ("SC0", "SC1", "B1", "G1"):
                q = q.where(Match.kickoff.between(ko - timedelta(days=4), ko + timedelta(days=4)))
            m = s.scalars(q).first()
            if not m:
                m = Match(comp=div, season=current_season(ko), kickoff=ko, home_id=h.id, away_id=a.id, source=NAME)
                s.add(m); s.flush()
            n += 1
            if m.status != "scheduled":
                continue
            ref = row.get("Referee")
            if isinstance(ref, str) and ref.strip():
                m.referee = ref.strip()
            for p, b in BOOKS.items():
                for mk, sel, col in (("1X2", "1", "H"), ("1X2", "X", "D"), ("1X2", "2", "A"),
                                     ("OU2.5", "over", ">2.5"), ("OU2.5", "under", "<2.5")):
                    v = _num(row.get(p + col))
                    if v and v > 1:
                        odds += upsert_odds(s, m.id, b["name"], mk, sel, v, NAME, pub)
            m.hist_odds = _hist_odds(row)
        kv_set(s, "source:fixtures", {"ok": True, "published": pub.isoformat(), "matches": n})
    return n, odds

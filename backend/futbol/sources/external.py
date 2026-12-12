"""Proveedores opcionales con clave propia: The Odds API (cuotas) y API-Football (lesiones, alineaciones, cuotas)."""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta

from sqlalchemy import select

from ..config import COMPS
from ..db import Match, Team, kv_get, kv_set, now, session
from ..engine.markets import valid
from .espn import similar
from .footballdata import upsert_odds
from .http import get

ENV = {"oddsapi": "ODDS_API_KEY", "apifootball": "API_FOOTBALL_KEY"}


def key(name):
    with session() as s:
        return kv_get(s, f"key:{name}") or os.environ.get(ENV[name]) or None


def _ts(x):
    return datetime.fromisoformat(x.replace("Z", "+00:00"))


def _pair(cands, names, home, away, ko):
    """Empareja por hora de inicio y parecido de ambos nombres. Ante la duda, no empareja."""
    best = sorted(((similar(names[m.home_id], home) + similar(names[m.away_id], away), m.id, m) for m in cands if abs(m.kickoff - ko) < timedelta(hours=3)), key=lambda q: -q[0])
    if not best or best[0][0] < 1.15 or (len(best) > 1 and best[0][0] - best[1][0] < 0.15):
        return None
    return best[0][2]


def _upcoming(s, comp, days=10):
    ms = s.scalars(select(Match).where(Match.comp == comp, Match.status == "scheduled", Match.kickoff > now(), Match.kickoff < now() + timedelta(days=days))).all()
    ids = {i for m in ms for i in (m.home_id, m.away_id)}
    return ms, {t.id: t.name for t in s.scalars(select(Team).where(Team.id.in_(ids)))} if ids else {}


def odds_api(comp):
    k = key("oddsapi")
    if not k or not COMPS[comp]["oddsapi"]:
        return None
    r = get(f"https://api.the-odds-api.com/v4/sports/{COMPS[comp]['oddsapi']}/odds", tries=2,
            params={"apiKey": k, "regions": "eu", "markets": "h2h,totals", "oddsFormat": "decimal"})
    n = 0
    with session() as s:
        ms, names = _upcoming(s, comp)
        for e in (r.json() if r else []):
            m = _pair(ms, names, e["home_team"], e["away_team"], _ts(e["commence_time"]))
            if not m:
                continue
            for b in e.get("bookmakers", []):
                if "exchange" in b["title"].lower() or b["key"].startswith("betfair_ex") or b["key"] == "matchbook":
                    continue   # las cuotas de intercambio llevan comisión y no son comparables
                for mk in b.get("markets", []):
                    at = _ts(mk.get("last_update") or b["last_update"])
                    for o in mk["outcomes"]:
                        if mk["key"] == "h2h":
                            code, sel = "1X2", "1" if o["name"] == e["home_team"] else "2" if o["name"] == e["away_team"] else "X"
                        elif mk["key"] == "totals":
                            code, sel = f"OU{o.get('point')}", o["name"].lower()
                        else:
                            continue
                        if valid(code, sel) and o["price"] > 1:
                            n += upsert_odds(s, m.id, b["title"], code, sel, float(o["price"]), "The Odds API", at)
        kv_set(s, "source:oddsapi", {"ok": True, "changes": n, "left": r.headers.get("x-requests-remaining") if r else None})
    return n


AF = "https://v3.football.api-sports.io"


def _af(path, **params):
    r = get(AF + path, tries=2, params=params, headers={"x-apisports-key": key("apifootball")})
    d = r.json() if r else {}
    if d.get("errors"):
        raise RuntimeError("API-Football: " + str(d["errors"])[:200])
    return d.get("response") or []


BETS = {"Match Winner": "1X2", "Double Chance": "DC", "Both Teams Score": "BTTS", "Goals Over/Under": "OU", "Total - Home": "HG", "Total - Away": "AG", "Corners Over Under": "CO", "Cards Over/Under": "CA"}
VALS = {"1X2": {"Home": "1", "Draw": "X", "Away": "2"}, "DC": {"Home/Draw": "1X", "Home/Away": "12", "Draw/Away": "X2"}, "BTTS": {"Yes": "yes", "No": "no"}}


def parse_bet(name, value):
    code = BETS.get(name)
    if code in VALS:
        sel = VALS[code].get(value)
        return (code, sel) if sel else None
    m = re.match(r"(Over|Under) ([\d.]+)$", str(value))
    if not code or not m:
        return None
    r = (code + m.group(2), m.group(1).lower())
    return r if valid(*r) else None


def api_football(mid):
    """Lesiones, alineaciones y cuotas de un partido (bajo demanda, en caché 3 h)."""
    if not key("apifootball"):
        return None
    with session() as s:
        if kv_get(s, f"af:{mid}", max_age=3 * 3600):
            return True
        m = s.get(Match, mid)
        ms, names = _upcoming(s, m.comp)
        if m.status != "scheduled" or m.id not in {x.id for x in ms}:
            return None
        day = m.kickoff.strftime("%Y-%m-%d"); fx = kv_get(s, f"afday:{day}", max_age=12 * 3600)
    if fx is None:
        fx = [{"id": x["fixture"]["id"], "ko": x["fixture"]["date"], "lg": x["league"]["id"], "h": x["teams"]["home"]["name"], "a": x["teams"]["away"]["name"]} for x in _af("/fixtures", date=day)]
        with session() as s:
            kv_set(s, f"afday:{day}", fx)
    fid = next((x["id"] for x in fx if x["lg"] == COMPS[m.comp]["apif"] and (p := _pair(ms, names, x["h"], x["a"], _ts(x["ko"]))) and p.id == mid), None)
    if not fid:
        return None
    inj = _af("/injuries", fixture=fid); odds = _af("/odds", fixture=fid)
    with session() as s:
        if inj:
            kv_set(s, f"injuries:{mid}", {"items": [{"team": "home" if similar(names[m.home_id], x["team"]["name"]) >= similar(names[m.away_id], x["team"]["name"]) else "away", "player": x["player"]["name"],
                                                     "type": x["player"].get("type"), "reason": x["player"].get("reason")} for x in inj], "source": "API-Football", "at": now().isoformat()})
        for o in odds:
            at = _ts(o.get("update") or now().isoformat())
            for b in o.get("bookmakers", []):
                for bet in b.get("bets", []):
                    for v in bet.get("values", []):
                        q = parse_bet(bet["name"], v["value"])
                        if q and float(v["odd"]) > 1:
                            upsert_odds(s, mid, b["name"], q[0], q[1], float(v["odd"]), "API-Football", at)
        kv_set(s, f"af:{mid}", True); kv_set(s, "source:apifootball", {"ok": True})
    return True

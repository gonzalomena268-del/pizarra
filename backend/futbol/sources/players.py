"""Estadísticas reales por jugador (ESPN): minutos, faltas cometidas y recibidas, tiros, goles, asistencias y tarjetas."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from ..config import COMPS, LEAGUES
from ..db import Appearance, Match, Player, kv_get, kv_set, now, session
from . import espn
from .http import get

KEYS = {"FC": "fc", "FA": "fa", "SHOT": "sh", "SOG": "sot", "G": "g", "A": "a", "YC": "yc", "RC": "rc"}
SINCE = datetime(2026, 1, 1, tzinfo=timezone.utc)
WORKERS = 6


def minute(x):
    m = re.match(r"(\d+)", (x.get("clock") or {}).get("displayValue") or "")
    return min(int(m.group(1)), 90) if m else None


def parse(d):
    """Filas por jugador, o None si la fuente no publica las estadísticas individuales del partido."""
    st_ = ((d.get("header") or {}).get("competitions") or [{}])[0].get("status") or {}
    if (st_.get("period") or 2) > 2:     # con prórroga, las estadísticas no son de 90 minutos
        return None
    on, off = {}, {}
    for e in d.get("keyEvents") or []:
        t, ps = e["type"].get("type"), [p["athlete"]["id"] for p in e.get("participants") or [] if p.get("athlete", {}).get("id")]
        mm = minute(e)
        if mm is None or not ps:
            continue
        if t == "substitution" and len(ps) == 2:
            on[ps[0]], off[ps[1]] = mm, mm
        elif t in ("red-card", "yellow-red-card"):
            off[ps[0]] = mm
    out = []
    for t in d.get("rosters") or []:
        for p in t.get("roster") or []:
            i = p["athlete"].get("id")
            if not i:
                continue
            st = {x["abbreviation"]: int(x.get("value") or 0) for x in p.get("stats") or []}
            played = bool(p.get("starter") or p.get("subbedIn"))
            a, b = (0 if p.get("starter") else on.get(i, 70)), off.get(i, 90)
            if p.get("subbedOut") and i not in off:
                b = 70
            out.append({"pid": int(i), "name": p["athlete"].get("displayName") or "?", "num": p.get("jersey"), "home": t["homeAway"] == "home", "starter": bool(p.get("starter")),
                        "mins": max(b - a, 1) if played else 0, "pos": (p.get("position") or {}).get("abbreviation"), **{v: st.get(k, 0) for k, v in KEYS.items()}})
    if sum(x["starter"] for x in out) < 20 or sum(x["fc"] + x["fa"] + x["sh"] for x in out) == 0:
        return None
    return out


def _fetch(job):
    mid, comp, eid = job
    try:
        r = get(f"{espn.BASE}/site/v2/sports/soccer/{COMPS[comp]['espn']}/summary", params={"event": eid}, tries=3)
        return mid, parse(r.json()) if r else None, None
    except Exception as e:
        return mid, None, type(e).__name__


def link_history(log=print):
    """Vincula una vez los partidos de liga anteriores a esta temporada con su identificador de ESPN."""
    with session() as s:
        if kv_get(s, "players:history"):
            return
    _, errs = espn.sync_season(LEAGUES, log=log, back=SINCE, ahead_days=10)
    if not errs:
        with session() as s:
            kv_set(s, "players:history", True)


def sync(log=print, limit=None):
    """Descarga los partidos terminados que faltan. Los que la fuente no detalla se reintentan durante 3 días."""
    link_history(log)
    with session() as s:
        have = set(s.scalars(select(Appearance.match_id).distinct()))
        none = dict(kv_get(s, "players:none", {}))
        ms, sides = [], {}
        for i, c, e, k, h, a in s.execute(select(Match.id, Match.comp, Match.espn_id, Match.kickoff, Match.home_id, Match.away_id).where(
                Match.status == "finished", Match.espn_id.isnot(None), Match.kickoff >= SINCE).order_by(Match.kickoff.desc())):
            if i not in have and not (str(i) in none and k < now() - timedelta(days=3)):
                ms.append((i, c, e)); sides[i] = (h, a)
    ms = ms[:limit]; n = errs = 0
    with ThreadPoolExecutor(WORKERS) as ex:
        for i in range(0, len(ms), 120):
            res = list(ex.map(_fetch, ms[i:i + 120]))
            with session() as s:
                known = {p.id: p for p in s.scalars(select(Player).where(Player.id.in_({x["pid"] for _, r, _ in res for x in r or []})))}
                rows_ = []
                for mid, rows, err in res:
                    if err:
                        errs += 1
                        continue
                    if not rows:
                        none[str(mid)] = 1
                        continue
                    none.pop(str(mid), None); seen = set()
                    for x in rows:
                        if x["pid"] in seen:
                            continue
                        seen.add(x["pid"]); p = known.get(x["pid"])
                        if not p:
                            p = known[x["pid"]] = Player(id=x["pid"], name=x["name"][:120], num=x["num"]); s.add(p)
                        if x["starter"] and x["pos"] and not p.pos:
                            p.pos = x["pos"]
                        rows_.append(Appearance(match_id=mid, player_id=x["pid"], team_id=sides[mid][0 if x["home"] else 1], **{k: x[k] for k in ("home", "starter", "mins", "pos", *KEYS.values())}))
                    n += 1
                s.flush(); s.add_all(rows_)
                kv_set(s, "players:none", dict(none))
                kv_set(s, "source:players", {"ok": errs == 0, "errors": [f"{errs} partidos sin descargar; se reintentarán"] if errs else [], "rows": n})
            log(f"jugadores: {min(i + 120, len(ms))}/{len(ms)} partidos, {errs} errores")
    return n

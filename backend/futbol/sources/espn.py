"""ESPN (API pública no oficial): calendario, directo, escudos, clasificación, minutos de gol y alineaciones."""
from __future__ import annotations

import difflib
import re
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from ..config import COMPS, CUPS, LEAGUES
from ..db import Match, Odd, Team, kv_get, kv_set, now, session
from .footballdata import current_season, upsert_odds
from .http import get

NAME = "ESPN"
BASE = "https://site.api.espn.com/apis"


def norm(x):
    x = unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower()
    x = re.sub(r"[^a-z0-9 ]", " ", x)
    drop = {"fc", "cf", "cd", "ud", "sd", "rc", "ac", "as", "sc", "afc", "real", "club", "de", "the", "sv", "vfl", "vfb", "ssc", "us", "rcd", "ca"}
    w = [t for t in x.split() if t not in drop]
    return " ".join(w) or x.strip()


def similar(a, b):
    a, b = norm(a), norm(b)
    if a == b:
        return 1.0
    r = difflib.SequenceMatcher(None, a, b).ratio()
    if a and b and (a in b or b in a):
        r = max(r, 0.85)
    ta, tb = a.split(), b.split()
    if any(len(x) > 3 and (y.startswith(x[:4])) for x in ta for y in tb):
        r = max(r, 0.6)
    return r


def _status(st):
    n, state = st["type"]["name"], st["type"].get("state")
    if any(k in n for k in ("POSTPONED", "CANCELED", "ABANDONED", "SUSPENDED", "FORFEIT")):
        return "postponed"
    return {"pre": "scheduled", "in": "live", "post": "finished"}.get(state, "scheduled")


def _dec(x):
    """Cuota americana a decimal."""
    try:
        v = float(str(x).replace("EVEN", "100"))
    except ValueError:
        return None
    return round(1 + (v / 100 if v > 0 else 100 / -v), 3) if abs(v) >= 100 else None


def parse_odds(c):
    """Cuotas de DraftKings que ESPN adjunta al calendario: resultado final y la línea principal de goles."""
    o = next((x for x in c.get("odds") or [] if x), None)
    if not o:
        return []
    last = lambda d, *ks: _dec((((d or {}).get(ks[0]) or {}).get("close") or {}).get("odds"))
    ml, out = o.get("moneyline"), []
    p = [last(ml, k) for k in ("home", "draw", "away")]
    if all(p) and 1 < sum(1 / v for v in p) < 1.2:
        out += [("1X2", s, v) for s, v in zip("1X2", p)]
    tt = o.get("total") or {}
    ln = [str(((tt.get(k) or {}).get("close") or {}).get("line") or "")[1:] for k in ("over", "under")]
    q = [last(tt, k) for k in ("over", "under")]
    if ln[0] == ln[1] and ln[0] in ("1.5", "2.5", "3.5") and all(q) and 1 < sum(1 / v for v in q) < 1.2:
        out += [("OU" + ln[0], s, v) for s, v in zip(("over", "under"), q)]
    return out


def parse(e):
    c = e["competitions"][0]
    sides = {x["homeAway"]: x for x in c["competitors"]}
    if len(sides) < 2:
        return None
    h, a = sides["home"], sides["away"]
    st = _status(e["status"])
    out = {"id": e["id"], "ko": datetime.fromisoformat(e["date"].replace("Z", "+00:00")).astimezone(timezone.utc),
           "status": st, "minute": e["status"]["type"].get("shortDetail") if st == "live" else None,
           "neutral": bool(c.get("neutralSite")), "venue": (c.get("venue") or {}).get("fullName"),
           "extra": e["status"].get("period", 2) > 2 or "PEN" in e["status"]["type"]["name"] or "AET" in e["status"]["type"]["name"]}
    for k, x in (("h", h), ("a", a)):
        t = x["team"]
        out[k + "t"] = (t["id"], t.get("displayName") or t.get("name"), t.get("logo"))
        out[k + "g"] = int(x["score"]) if st in ("live", "finished") and str(x.get("score", "")).isdigit() else None
        stt = {q["name"]: q.get("displayValue") for q in x.get("statistics") or []}
        out[k + "stats"] = stt
    out["odds"] = parse_odds(c) if st == "scheduled" else []
    goals = []
    for d in c.get("details") or []:
        if d.get("scoringPlay") and not d.get("shootout"):
            clk = (d.get("clock") or {}).get("displayValue", "")
            mm = re.match(r"(\d+)", clk)
            side = "h" if (d.get("team") or {}).get("id") == h["team"]["id"] else "a"
            if mm:
                goals.append({"min": int(mm.group(1)), "side": side})
    if c.get("details") is not None and st == "finished" and len(goals) == (out["hg"] or 0) + (out["ag"] or 0):
        out["goals"] = goals
        if out["extra"]:  # los modelos usan el resultado a 90 minutos
            out["hg"] = sum(g["side"] == "h" and g["min"] <= 90 for g in goals)
            out["ag"] = sum(g["side"] == "a" and g["min"] <= 90 for g in goals)
    return out


def scoreboard(comp, dates):
    r = get(f"{BASE}/site/v2/sports/soccer/{COMPS[comp]['espn']}/scoreboard", params={"dates": dates, "limit": 400})
    time.sleep(0.12)
    if r is None:
        return []
    return [p for p in (parse(e) for e in r.json().get("events", [])) if p]


def _months(a, b):
    y, m = a.year, a.month
    while (y, m) <= (b.year, b.month):
        yield f"{y}{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def absorb(s, old, new):
    """Une un equipo duplicado: sus partidos de copa pasan al equipo con historial de liga."""
    from ..db import Appearance
    for col in (Match.home_id, Match.away_id, Appearance.team_id):
        s.execute(update(col.class_).where(col == old).values({col.key: new}))
    s.delete(s.get(Team, old)); s.flush()


def map_teams(div, events, season=None):
    """Vincula equipos de ambas fuentes por coincidencia de fecha, lado y marcador; el nombre solo desempata."""
    cur = season or current_season()
    with session() as s:
        teams = {t.id: t for t in s.scalars(select(Team))}
        used = {t.espn_id: t.id for t in teams.values() if t.espn_id}
        loose = {e: i for e, i in used.items() if not teams[i].fd_name}   # equipos que solo habían llegado por las copas
        ms = s.scalars(select(Match).where(Match.comp == div, Match.season == cur, Match.source == "football-data.co.uk")).all()
        by_day = defaultdict(list)
        for e in events:
            by_day[e["ko"].date()].append(e)
        votes, fd = Counter(), set()
        for m in ms:
            fd |= {m.home_id, m.away_id}
            for dd in (-1, 0, 1):
                for e in by_day.get(m.kickoff.date() + timedelta(days=dd), []):
                    if m.status == "finished" and (e["hg"], e["ag"]) != (m.hg, m.ag):
                        continue
                    votes[(m.home_id, e["ht"][0])] += 1; votes[(m.away_id, e["at"][0])] += 1
        info = {x[0]: x for e in events for x in (e["ht"], e["at"])}
        cand = []
        for f in fd:
            if teams[f].espn_id:
                continue
            for eid, x in info.items():
                if eid in used and not (eid in loose and votes[(f, eid)] >= 3):
                    continue
                cand.append((votes[(f, eid)] + 4 * similar(teams[f].fd_name, x[1]), f, eid))
        done = set()
        for sc, f, eid in sorted(cand, reverse=True):
            if f in done or (eid in used and eid not in loose) or sc < 3:
                continue
            t, x = teams[f], info[eid]
            if eid in loose:
                absorb(s, loose.pop(eid), f)
            t.espn_id, t.name, t.logo = eid, x[1], x[2]
            used[eid] = f; done.add(f)
        return [teams[f].fd_name for f in fd if not teams[f].espn_id]


def upsert(comp, events):
    n = 0
    with session() as s:
        teams = {t.espn_id: t for t in s.scalars(select(Team).where(Team.espn_id.isnot(None)))}
        ids = [e["id"] for e in events]
        known = {}
        for i in range(0, len(ids), 400):
            known.update({m.espn_id: m for m in s.scalars(select(Match).where(Match.espn_id.in_(ids[i:i + 400])))})
        for e in events:
            if "TBD" in (e["ht"][1], e["at"][1]):
                continue
            m = known.get(e["id"])
            pair = []
            for x in (e["ht"], e["at"]):
                t = teams.get(x[0])
                if not t:
                    if comp in LEAGUES and current_season(e["ko"]) != current_season():
                        break
                    t = Team(name=x[1], espn_id=x[0], logo=x[2], league=comp if comp in LEAGUES else None,
                             country=COMPS[comp]["country"] if comp not in ("UCL", "UEL", "UECL") else None)
                    s.add(t); s.flush(); teams[x[0]] = t
                elif not t.logo and x[2]:
                    t.logo = x[2]
                pair.append(t)
            if len(pair) < 2:
                continue
            h, a = pair
            season = current_season(e["ko"])
            if not m:
                q = select(Match).where(Match.comp == comp, Match.home_id == h.id, Match.away_id == a.id, Match.espn_id.is_(None), Match.season == season)
                if comp not in LEAGUES or comp in ("SC0", "SC1", "B1", "G1"):  # el emparejamiento puede repetirse
                    q = q.where(Match.kickoff.between(e["ko"] - timedelta(days=5), e["ko"] + timedelta(days=5)))
                m = s.scalars(q).first()
                if m:
                    m.espn_id = e["id"]
            if not m:
                m = Match(comp=comp, season=season, kickoff=e["ko"], home_id=h.id, away_id=a.id, source=NAME, espn_id=e["id"])
                s.add(m)
            m.venue = e["venue"] or m.venue
            m.neutral = e["neutral"] and comp not in LEAGUES
            if e.get("goals") is not None:
                m.goals = e["goals"]
            if m.stats_source != "football-data.co.uk":   # no pisar el dato oficial ya cerrado
                m.kickoff, m.status, m.minute = e["ko"], e["status"], e["minute"]
                if e["status"] in ("live", "finished"):
                    m.hg, m.ag = e["hg"], e["ag"]
            for f, k in (("poss", "possessionPct"),):
                for side in "ha":
                    try:
                        v = float(e[side + "stats"].get(k) or 0)
                        if v > 0 and e["status"] == "finished":
                            setattr(m, side + f, v)
                    except ValueError:
                        pass
            if comp in CUPS and e["status"] == "finished" and not e["extra"]:
                for f, k in (("s", "totalShots"), ("st", "shotsOnTarget"), ("c", "wonCorners"), ("f", "foulsCommitted")):
                    hv, av = e["hstats"].get(k), e["astats"].get(k)
                    if hv and av and hv.isdigit() and av.isdigit() and int(hv) + int(av) > 0:
                        setattr(m, "h" + f, int(hv)); setattr(m, "as_" if f == "s" else "a" + f, int(av))
                        m.stats_source = NAME; m.stats_at = now()
            if e["odds"] and m.status == "scheduled":
                s.flush(); at = now()
                for mk, sl, v in e["odds"]:
                    upsert_odds(s, m.id, "DraftKings", mk, sl, v, NAME, at)
                # si la casa mueve la línea de goles, la anterior deja de estar vigente
                s.execute(update(Odd).where(Odd.match_id == m.id, Odd.book == "DraftKings", Odd.source == NAME, Odd.current.is_(True), Odd.market.like("OU%"), Odd.market.notin_([x[0] for x in e["odds"]])).values(current=False))
            m.updated_at = now()
            n += 1
    return n


def dedupe():
    """Une el mismo partido de liga llegado por las dos fuentes con fechas distintas."""
    from ..db import Prediction
    n = 0
    with session() as s:
        seen = {}
        q = select(Match).where(Match.season == current_season(), Match.comp.in_([c for c in LEAGUES if c not in ("SC0", "SC1", "B1", "G1")]))
        for m in s.scalars(q).all():
            k = (m.comp, m.home_id, m.away_id)
            o = seen.get(k)
            if not o:
                seen[k] = m
                continue
            keep, drop = (m, o) if m.stats_source and not o.stats_source else (o, m)
            if s.scalars(select(Prediction.id).where(Prediction.match_id == drop.id)).first():
                continue
            eid, ko, goals, venue = drop.espn_id, drop.kickoff, drop.goals, drop.venue
            for od in s.scalars(select(Odd).where(Odd.match_id == drop.id)):
                od.match_id = keep.id
            s.flush(); s.delete(drop); s.flush()
            if eid and not keep.espn_id:
                keep.espn_id, keep.kickoff, keep.goals, keep.venue = eid, ko, goals, venue
            seen[k] = keep; n += 1
    return n


def sync_season(comps=None, log=print, ahead_days=45, back=None):
    """Calendario completo de la temporada actual (o desde `back`)."""
    total, errs = 0, []
    cur = current_season()
    for c in comps or list(COMPS):
        start = back or datetime(cur, 7, 1, tzinfo=timezone.utc)
        try:
            ev = [e for mth in _months(start, now() + timedelta(days=ahead_days)) for e in scoreboard(c, mth)]
            if c in LEAGUES:
                for ss in sorted({current_season(e["ko"]) for e in ev}, reverse=True):
                    missing = map_teams(c, [e for e in ev if current_season(e["ko"]) == ss], ss)
                    if missing:
                        log(f"  {c} {ss}: sin vincular {missing}")
            total += upsert(c, ev)
            log(f"ESPN {c}: {len(ev)} partidos")
        except Exception as e:
            errs.append(f"{c}: {e}")
            log(f"ESPN {c}: ERROR {e}")
    dedupe()
    with session() as s:
        kv_set(s, "source:espn", {"ok": not errs, "errors": errs[:5], "rows": total})
    return total, errs


def refresh_live(comps):
    d = now()
    for c in comps:
        ev = {e["id"]: e for x in {d.strftime("%Y%m%d"), (d - timedelta(hours=8)).strftime("%Y%m%d")} for e in scoreboard(c, x)}
        upsert(c, list(ev.values()))
    with session() as s:
        kv_set(s, "source:live", {"ok": True, "comps": list(comps)})


def standings(comp):
    key = f"standings:{comp}"
    with session() as s:
        v = kv_get(s, key, max_age=3 * 3600)
    if v:
        return v
    try:
        r = get(f"{BASE}/v2/sports/soccer/{COMPS[comp]['espn']}/standings", tries=2)
        groups = []
        for g in (r.json().get("children") or []) if r else []:
            rows = []
            for e in g["standings"]["entries"]:
                st = {x.get("name"): x.get("value") for x in e["stats"]}
                rows.append({"espn_id": e["team"]["id"], "name": e["team"]["displayName"], "pos": int(st.get("rank") or 0),
                             "pj": int(st.get("gamesPlayed") or 0), "g": int(st.get("wins") or 0), "e": int(st.get("ties") or 0),
                             "p": int(st.get("losses") or 0), "gf": int(st.get("pointsFor") or 0), "gc": int(st.get("pointsAgainst") or 0),
                             "pts": int(st.get("points") or 0), "note": (e.get("note") or {}).get("description"),
                             "color": (e.get("note") or {}).get("color")})
            groups.append({"name": g.get("name"), "rows": sorted(rows, key=lambda q: q["pos"])})
        if groups:
            v = {"groups": groups, "source": NAME, "at": now().isoformat()}
            with session() as s:
                kv_set(s, key, v)
            return v
    except Exception:
        pass
    with session() as s:
        return kv_get(s, key)   # último dato conocido, con su fecha


def summary(m):
    """Alineaciones confirmadas y estadísticas del partido, cuando ESPN las publica."""
    if not m.espn_id:
        return None
    key = f"summary:{m.espn_id}"
    soon = abs((m.kickoff - now()).total_seconds()) < 3 * 3600
    with session() as s:
        v = kv_get(s, key, max_age=90 if soon else 6 * 3600)
    if v:
        return v
    try:
        r = get(f"{BASE}/site/v2/sports/soccer/{COMPS[m.comp]['espn']}/summary", params={"event": m.espn_id}, tries=2)
    except Exception:
        return None
    if r is None:
        return None
    d = r.json()
    line = {}
    for t in d.get("rosters") or []:
        ps = [{"id": p["athlete"].get("id"), "name": p["athlete"]["displayName"], "num": p.get("jersey"), "pos": (p.get("position") or {}).get("abbreviation"),
               "starter": bool(p.get("starter"))} for p in t.get("roster") or []]
        if ps:
            line[t["homeAway"]] = {"formation": t.get("formation"), "players": ps}
    stats = {}
    for t in (d.get("boxscore") or {}).get("teams") or []:
        if t.get("statistics"):
            stats[t.get("homeAway")] = {x["name"]: x.get("displayValue") for x in t["statistics"]}
    v = {"lineups": line, "stats": stats if m.status != "scheduled" else {}, "source": NAME, "at": now().isoformat()}
    with session() as s:
        kv_set(s, key, v)
    return v

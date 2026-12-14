"""Cuotas reales que ESPN publica sin clave: DraftKings (jugadores, córneres, goles por equipo...) y Bet365 (partido y goleadores)."""
from __future__ import annotations

import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from fractions import Fraction

from sqlalchemy import delete, select, update

from ..config import COMPS
from ..db import Appearance, Match, Odd, Player, Team, kv_set, now, session
from ..engine.markets import valid
from .espn import NAME, norm
from .http import get

CORE = "https://sports.core.api.espn.com/v2/sports/soccer/leagues"
DAYS, NEAR, WORKERS = 7, 48, 6          # se miran 7 días; los de más de 48 h, cada 12 h
PLAYER = {"Fouls Committed Milestones": "FC", "Fouls Milestones": "FR", "Shots Milestones": "TI", "Shots on Target Milestones": "TP", "Assists Milestones": "AS", "Anytime Goalscorer": "GO", "To Receive a Card": "TA"}
LINES = {"FC": (0.5, 1.5, 2.5), "FR": (0.5, 1.5, 2.5), "TI": (0.5, 1.5, 2.5), "TP": (0.5, 1.5), "AS": (0.5,), "GO": (0.5,), "TA": (0.5,)}


def _id(x, kind):
    m = re.search(kind + r"/(\d+)", ((x.get(kind[:-1]) or {}).get("$ref") or ""))
    return m.group(1) if m else None


def frac(v):
    """Cuota fraccionaria a decimal."""
    try:
        q = 1 + float(Fraction(str(v)))
    except (ValueError, ZeroDivisionError):
        return None
    return round(q, 3) if 1 < q <= 1000 else None


def _pair(a, b):
    return bool(a and b) and 1 < 1 / a + 1 / b < 1.25


def parse_props(items, home, away):
    """[(mercado, selección, cuota)] de DraftKings. home/away: ids de ESPN de los equipos.

    La fuente no dice qué fila es «más» y cuál «menos»: la primera de cada línea es «más». Solo se aceptan parejas con margen
    normal y escaleras ordenadas; si algo no cuadra, se descarta el mercado entero.
    """
    out, two, dc = [], defaultdict(list), {}
    for x in items:
        n, cu = (x.get("type") or {}).get("name"), x.get("current") or {}
        v = (cu.get("over") or {}).get("value"); t = (cu.get("target") or {}).get("value")
        if not v or not 1 < v <= 1000:
            continue
        if n in PLAYER:
            a, ln = _id(x, "athletes"), (t or 1) - 0.5
            if a and ln in LINES[PLAYER[n]]:
                out.append((f"J{a}.{PLAYER[n]}{ln}", "over", round(v, 3)))
            continue
        tm = _id(x, "teams"); side = "H" if tm == home else "A" if tm == away else None
        if n == "Double Chance":
            dc["1X" if side == "H" else "X2" if side == "A" else "12"] = v
        elif n == "Both Teams To Score":
            two[("BTTS", None)].append(v)
        elif n == "Total Corners":
            two[("CO", t)].append(v)
        elif n == "Team Total Corners" and side:
            two[(side + "C", t)].append(v)
        elif n == "Team Total Goals" and side:
            two[(side + "G", t)].append(v)
    if len(dc) == 3 and 1.9 < sum(1 / v for v in dc.values()) < 2.5:
        out += [("DC", k, round(v, 3)) for k, v in dc.items()]
    by = defaultdict(dict)
    for (k, t), v in two.items():
        if len(v) == 2 and _pair(*v):
            by[k][t] = v
    for k, ls in by.items():
        ts = sorted(ls, key=lambda q: q or 0)
        if any(ls[a][0] >= ls[b][0] or ls[a][1] <= ls[b][1] for a, b in zip(ts, ts[1:])):
            continue
        for t in ts:
            mk, sl = (k, ("yes", "no")) if t is None else (f"{k}{t}", ("over", "under"))
            if valid(mk, sl[0]):
                out += [(mk, s, round(v, 3)) for s, v in zip(sl, ls[t])]
    return out


def parse_b365(o, names):
    """Bet365: resultado, doble oportunidad, goles y goleadores. names: {nombre normalizado: id} de los jugadores del partido."""
    b = (o or {}).get("bettingOdds") or {}
    t = {k.replace("preMatch", ""): (v or {}).get("value") for k, v in (b.get("teamOdds") or {}).items()}
    g = lambda *ks: [frac(t.get(k)) for k in ks]
    out = []
    p = g("FullTimeResultHome", "FullTimeResultDraw", "FullTimeResultAway")
    if all(p) and 1 < sum(1 / v for v in p) < 1.2:
        out += [("1X2", s, v) for s, v in zip("1X2", p)]
    p = g("DoubleChanceHomeOrDraw", "DoubleChanceHomeOrAway", "DoubleChanceDrawOrAway")
    if all(p) and 2 < sum(1 / v for v in p) < 2.4:
        out += [("DC", s, v) for s, v in zip(("1X", "12", "X2"), p)]
    ln = str(t.get("OverUnderHandicap") or ""); p = g("GoalLineOver", "GoalLineUnder")
    if ln in ("1.5", "2.5", "3.5") and _pair(*p):
        out += [("OU" + ln, s, v) for s, v in zip(("over", "under"), p)]
    for x in (b.get("playerOdds") or {}).get("preMatchAnyTimeGoalScorer") or []:
        i, v = names.get(norm(x.get("player") or "")), frac(x.get("value"))
        if i and v:
            out.append((f"J{i}.GO0.5", "over", v))
    return out


def _fetch(job):
    mid, slug, eid = job
    u = f"{CORE}/{slug}/events/{eid}/competitions/{eid}/odds"
    try:
        r = get(u, tries=3); its = (r.json() if r else {}).get("items") or []
        b = next((x for x in its if str((x.get("provider") or {}).get("id")) == "2000"), None); props, page = [], 1
        while any("propBets" in x for x in its):
            r = get(f"{u}/100/propBets", tries=3, params={"limit": 1000, "page": page}); d = r.json() if r else {}
            props += d.get("items") or []
            if page >= (d.get("pageCount") or 1):
                break
            page += 1
        return mid, props, b, None
    except Exception as e:
        return mid, None, None, type(e).__name__


def store(s, mid, book, rows, at):
    """Guarda las cuotas vigentes de una casa. Lo que cambia pasa al histórico; lo que ya no se publica deja de estar vigente."""
    new = {(m, sl): v for m, sl, v in rows}
    cur = {(o.market, o.sel): o for o in s.scalars(select(Odd).where(Odd.match_id == mid, Odd.book == book, Odd.user_id.is_(None), Odd.current.is_(True)))}
    same, gone = [], []
    for k, o in cur.items():
        if k in new and abs(o.price - new[k]) < 1e-9:
            same.append(o.id); new.pop(k)
        elif k in new or k[0][0] == "J":
            gone.append(o.id)
    for ids, v in ((same, {"captured_at": at, "seen_at": at}), (gone, {"current": False})):
        for i in range(0, len(ids), 400):
            s.execute(update(Odd).where(Odd.id.in_(ids[i:i + 400])).values(**v))
    s.add_all([Odd(match_id=mid, book=book, market=m, sel=sl, price=v, source=NAME, captured_at=at, seen_at=at, current=True) for (m, sl), v in new.items()])
    return len(new)


def roster(s, teams):
    """{equipo: {nombre normalizado: id}} con los jugadores que han jugado con él hace poco. Los nombres repetidos no se usan."""
    out = {}
    q = select(Appearance.team_id, Player.id, Player.name).join(Player, Player.id == Appearance.player_id).join(Match, Match.id == Appearance.match_id).where(
        Appearance.team_id.in_(teams), Match.kickoff > now() - timedelta(days=150)).distinct()
    for t, i, n in s.execute(q):
        out.setdefault(t, {}).setdefault(norm(n), set()).add(i)
    return out


def sync(log=print):
    t0 = now()
    with session() as s:
        seen = dict(s.execute(select(Odd.match_id, Odd.seen_at).where(Odd.source == NAME, Odd.current.is_(True), Odd.market.like("DC%"))).all())
        ms = [m for m in s.scalars(select(Match).where(Match.status == "scheduled", Match.espn_id.isnot(None), Match.kickoff > t0, Match.kickoff < t0 + timedelta(days=DAYS)).order_by(Match.kickoff))
              if m.kickoff < t0 + timedelta(hours=NEAR) or m.id not in seen or seen[m.id] < t0 - timedelta(hours=12)]
        tm = {t.id: t.espn_id for t in s.scalars(select(Team).where(Team.id.in_({i for m in ms for i in (m.home_id, m.away_id)})))}
        side = {m.id: (m.home_id, m.away_id) for m in ms}; jobs = [(m.id, COMPS[m.comp]["espn"], m.espn_id) for m in ms]
        ros = roster(s, set(tm))
    n = errs = 0
    with ThreadPoolExecutor(WORKERS) as ex:
        for i in range(0, len(jobs), 48):
            res = list(ex.map(_fetch, jobs[i:i + 48]))
            with session() as s:
                for mid, props, b, err in res:
                    if err:
                        errs += 1
                        continue
                    h, a = side[mid]; at = now(); names = {}
                    for t in (h, a):
                        for k, v in ros.get(t, {}).items():
                            names.setdefault(k, set()).update(v)
                    got = parse_props(props, tm.get(h), tm.get(a)), parse_b365(b, {k: next(iter(v)) for k, v in names.items() if len(v) == 1})
                    for book, rows in zip(("DraftKings", "Bet365"), got):
                        if rows:
                            store(s, mid, book, rows, at)
                    n += any(got)
            log(f"cuotas: {min(i + 48, len(jobs))}/{len(jobs)} partidos, {errs} errores")
    with session() as s:       # los precios de jugador de partidos ya jugados no se muestran en ningún sitio
        s.execute(delete(Odd).where(Odd.source == NAME, Odd.market.like("J%"), Odd.captured_at < t0 - timedelta(days=10)))
        kv_set(s, "source:prices", {"ok": errs == 0, "errors": [f"{errs} partidos sin consultar; se reintentarán"] if errs else [], "rows": n})
    return n

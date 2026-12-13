"""Registro inmutable de pronósticos, liquidación automática y rendimiento."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import select

from .db import Appearance, Bet, BetResult, Match, Notification, Prediction, PredictionResult, User, now
from .engine import builder
from .engine.markets import settle
from .engine.picks import allowed, category, prefs, rows_for, upcoming
from .engine.state import STATE

TRACK = ("1X2", "OU2.5", "BTTS", "CO9.5", "CA4.5")


def record(s, hours=36):
    """Guarda, una sola vez y antes del inicio, la selección más probable de cada mercado y las recomendadas."""
    ms = upcoming(s, now(), now() + timedelta(hours=hours))
    have = set()
    ids = [m.id for m in ms]
    for i in range(0, len(ids), 400):
        have |= {(p.match_id, p.market, p.sel) for p in s.scalars(select(Prediction).where(Prediction.match_id.in_(ids[i:i + 400])))}
    done = {h[0] for h in have}
    pf = prefs(None)
    rows, _ = rows_for(s, [m for m in ms if m.id not in done], None, pf)
    by = defaultdict(list)
    for x in rows:
        by[x["match"]["id"]].append(x)
    n = 0
    for mid, xs in by.items():
        pick = {}
        for mk in TRACK:
            x = max((q for q in xs if q["market"] == mk), key=lambda q: q["prob"])
            pick[(mk, x["sel"])] = (x, None)
        for cat in ("riesgo", "equilibrada", "conservadora", "valor"):   # la última categoría prevalece
            c = [q for q in xs if q["odds"] and allowed(q, pf, True) and cat in category(q)]
            if c:
                x = max(c, key=lambda q: q["prob"] if cat == "conservadora" else q["ev"])
                pick[(x["market"], x["sel"])] = (x, cat)
        for (mk, sl), (x, cat) in pick.items():
            s.add(Prediction(match_id=mid, market=mk, sel=sl, line=x["label"], prob=x["prob"], prob_model=x["prob_model"], price=x["odds"], book=x["book"], confidence=x["confidence"]["level"],
                             category=cat, comp=x["match"]["comp"]["code"], model_version=STATE.art["version"], created_at=now()))
            n += 1
    s.flush()
    return n


def settle_all(s):
    n = 0
    q = select(Prediction, Match).join(Match, Match.id == Prediction.match_id).outerjoin(PredictionResult, PredictionResult.prediction_id == Prediction.id).where(
        PredictionResult.prediction_id.is_(None), Match.status.in_(("finished", "postponed")))
    for p, m in s.execute(q).all():
        if m.status == "postponed":
            if now() - m.kickoff > timedelta(days=3):
                s.add(PredictionResult(prediction_id=p.id, won=None)); n += 1
            continue
        w = settle(p.market, p.sel, m)
        if w is not None:
            s.add(PredictionResult(prediction_id=p.id, won=w)); n += 1
    q = select(Bet).outerjoin(BetResult, BetResult.bet_id == Bet.id).where(BetResult.bet_id.is_(None))
    for b in s.scalars(q).all():
        st = [leg_state(s, l) for l in b.legs]
        if any(x is False for x in st):
            s.add(BetResult(bet_id=b.id, won=False, returned=0)); n += 1
        elif all(x in (True, "void") for x in st):
            if all(x == "void" for x in st):
                s.add(BetResult(bet_id=b.id, won=None, returned=b.stake or 0))
            else:
                price = b.price or 0
                for x, l in zip(st, b.legs):
                    if x == "void":     # sin cuota propia (crear apuesta) se descuenta de forma aproximada con su probabilidad
                        price = price / l["odds"] if l.get("odds") else max(price * l["prob"], 1.0)
                s.add(BetResult(bet_id=b.id, won=True, returned=round((b.stake or 0) * price, 2)))
            n += 1
    s.flush()
    return n


def leg_state(s, l):
    m = s.get(Match, l["match_id"])
    if not m:
        return None
    if m.status == "postponed" and now() - m.kickoff > timedelta(days=3):
        return "void"
    if builder.split(l["market"]):
        if m.status != "finished":
            return None
        if s.scalar(select(Appearance.player_id).where(Appearance.match_id == m.id).limit(1)) is None:
            return "void" if now() - m.kickoff > timedelta(days=4) else None     # la fuente no publicó los datos del jugador
        return builder.settle(l["market"], s.get(Appearance, (m.id, builder.split(l["market"])[0])))
    return settle(l["market"], l["sel"], m)


def _agg(rows):
    """rows: (prob, price, won). Beneficio con 1 unidad fija por pronóstico con cuota."""
    v = [r for r in rows if r[2] is not None]
    n = len(v); w = sum(r[2] for r in v)
    o = [r for r in v if r[1]]
    pnl = sum((r[1] - 1) if r[2] else -1 for r in o)
    return {"n": n, "won": w, "lost": n - w, "hit": round(w / n, 4) if n else None, "expected": round(sum(r[0] for r in v) / n, 4) if n else None, "with_odds": len(o),
            "avg_odds": round(sum(r[1] for r in o) / len(o), 3) if o else None, "pnl": round(pnl, 2), "yield": round(pnl / len(o), 4) if o else None}


def performance(s, only=None):
    q = select(Prediction, PredictionResult).outerjoin(PredictionResult, PredictionResult.prediction_id == Prediction.id)
    if only == "recomendadas":
        q = q.where(Prediction.category.isnot(None))
    g = {k: defaultdict(list) for k in ("market", "comp", "confidence", "category", "month")}
    all_, pend = [], 0
    for p, r in s.execute(q).all():
        if not r:
            pend += 1
            continue
        t = (p.prob, p.price, r.won)
        all_.append(t)
        for k, v in (("market", p.market), ("comp", p.comp), ("confidence", p.confidence), ("category", p.category), ("month", p.created_at.strftime("%Y-%m"))):
            if v:
                g[k][v].append(t)
    cal = []
    for i in range(10):
        b = [r for r in all_ if r[2] is not None and i / 10 <= r[0] < (i + 1) / 10]
        if b:
            cal.append({"p": round(sum(r[0] for r in b) / len(b), 4), "real": round(sum(r[2] for r in b) / len(b), 4), "n": len(b)})
    return {"total": _agg(all_), "pending": pend, "calibration": cal, **{"by_" + k: {a: _agg(b) for a, b in sorted(v.items())} for k, v in g.items()}}


def bankroll(s, user):
    """Gasto registrado y límites del usuario."""
    lim = prefs(user)["limits"]
    out = {}
    for k, d in (("day", 1), ("week", 7), ("month", 30)):
        sp = sum(x or 0 for x in s.scalars(select(Bet.stake).where(Bet.user_id == user.id, Bet.created_at > now() - timedelta(days=d))))
        out[k] = {"spent": round(sp, 2), "limit": lim.get(k), "left": round(max(lim[k] - sp, 0), 2) if lim.get(k) is not None else None}
    return out


def notify(s):
    """Un aviso diario por usuario cuando hay análisis nuevos en sus ligas."""
    day = now().strftime("%d/%m/%Y")
    ms = upcoming(s, now(), now() + timedelta(hours=24))
    for u in s.scalars(select(User)):
        pf = prefs(u)
        fav = [m for m in ms if (not pf["fav_comps"] or m.comp in pf["fav_comps"] or m.home_id in pf["fav_teams"] or m.away_id in pf["fav_teams"]) and m.comp in pf["comps"] and m.id in STATE.rows]
        txt = f"Análisis del {day} listos: {len(fav)} partidos en las próximas 24 horas."
        if pf["notify"] and fav and not s.scalars(select(Notification).where(Notification.user_id == u.id, Notification.text.like(f"Análisis del {day}%"))).first():
            s.add(Notification(user_id=u.id, text=txt, link="/oportunidades"))

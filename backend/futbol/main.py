"""API HTTP y servidor de la aplicación web."""
from __future__ import annotations

import json
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from urllib.parse import urlparse

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select

from . import auth, jobs, track
from .config import COMPS, DIST, LEAGUES
from .db import Bet, BetResult, Match, Notification, Odd, Prediction, PredictionResult, Session as Sess, Team, User, init_db, kv_get, kv_set, now, session
from .engine import analysis, builder, picks
from .engine.markets import GROUPS, MARKETS, label, valid
from .engine.state import STATE
from .sources import espn, external
from .sources.footballdata import upsert_odds


def _np(o):
    if isinstance(o, np.generic):
        return o.item()
    raise TypeError(type(o))


class NJ(JSONResponse):
    def render(self, content):
        return json.dumps(content, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=_np).encode()


def ok(x):
    return NJ(x)


@asynccontextmanager
async def life(_):
    init_db()
    if not os.environ.get("PIZARRA_NO_JOBS"):
        jobs.start()
    elif not STATE.ready:
        STATE.refit()
    yield


app = FastAPI(title="Pizarra", lifespan=life, default_response_class=NJ, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(req: Request, call):
    if req.method not in ("GET", "HEAD", "OPTIONS"):
        o = req.headers.get("origin")
        if o and urlparse(o).netloc != req.headers.get("host"):
            return NJ({"detail": "Origen no permitido."}, 403)
        if int(req.headers.get("content-length") or 0) > 200_000:
            return NJ({"detail": "Petición demasiado grande."}, 413)
    if req.url.path.startswith("/api"):
        jobs.STATUS["last_client"] = time.time()
    r = await call(req)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: https://a.espncdn.com; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'self'"
    if req.url.scheme == "https":
        r.headers["Strict-Transport-Security"] = "max-age=31536000"
    if req.url.path.startswith("/api"):
        r.headers["Cache-Control"] = "no-store"
    return r


def need_engine():
    if not STATE.ready:
        raise HTTPException(503, "Preparando los datos: " + jobs.STATUS["phase"] + ".")


Me = Depends(auth.current)
Eng = Depends(need_engine)


# ------------------------------------------------------------------ cuentas
class Cred(BaseModel):
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=1, max_length=200)
    name: str = Field("", max_length=80)
    code: str = Field("", max_length=80)


def user_json(u):
    return {"id": u.id, "email": u.email, "name": u.name, "is_owner": u.is_owner, "settings": picks.prefs(u)}


def signup_mode(s):
    n = s.scalar(select(func.count()).select_from(User))
    code = bool(os.environ.get("SIGNUP_CODE"))
    return {"first": n == 0, "open": n == 0 or bool(kv_get(s, "signup_open")), "code": code}


@app.get("/api/status")
def status():
    with session() as s:
        return ok({"signup": signup_mode(s), "ready": STATE.ready, "phase": jobs.STATUS["phase"], "error": jobs.STATUS["error"]})


@app.post("/api/auth/register")
def register(c: Cred, req: Request):
    ip = req.client.host if req.client else "?"
    auth.throttle("r" + ip); auth.throttle("codigo", 20)
    with session() as s:
        m = signup_mode(s)
        if not m["open"]:
            raise HTTPException(403, "El registro está cerrado. La cuenta principal puede abrirlo en Configuración.")
        if not m["code"] and os.environ.get("RAILWAY_ENVIRONMENT_ID"):
            raise HTTPException(403, "Falta definir SIGNUP_CODE en el servidor. Sin ese código no se pueden crear cuentas.")
        if m["code"] and not secrets.compare_digest(c.code.encode(), os.environ["SIGNUP_CODE"].encode()):
            auth.fail("r" + ip); auth.fail("codigo")
            raise HTTPException(403, "Código de registro incorrecto.")
        if len(c.password) < 10:
            raise HTTPException(422, "La contraseña debe tener al menos 10 caracteres.")
        e = c.email.strip().lower()
        if s.scalars(select(User).where(User.email == e)).first():
            auth.fail("r" + ip)
            raise HTTPException(409, "Ya existe una cuenta con ese correo.")
        u = User(email=e, name=c.name.strip() or e.split("@")[0], pw=auth.PH.hash(c.password), is_owner=m["first"], settings={})
        s.add(u); s.flush()
        r = NJ(user_json(u)); auth.login(s, u, req, r)
        return r


@app.post("/api/auth/login")
def login(c: Cred, req: Request):
    e = c.email.strip().lower(); k = f"l{req.client.host if req.client else ''}"
    auth.throttle(k); auth.throttle("l" + e)
    with session() as s:
        u = s.scalars(select(User).where(User.email == e)).first()
        if not auth.verify(u, c.password):
            auth.fail(k); auth.fail("l" + e)
            raise HTTPException(401, "Correo o contraseña incorrectos.")
        s.execute(delete(Sess).where(Sess.expires < now()))
        r = NJ(user_json(u)); auth.login(s, u, req, r)
        return r


@app.post("/api/auth/logout")
def logout(req: Request):
    r = NJ({"ok": True}); auth.logout(req, r)
    return r


@app.get("/api/me")
def me(u: User = Me):
    with session() as s:
        n = s.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == u.id, Notification.read.is_(False)))
    return ok({**user_json(u), "unread": n})


class Limits(BaseModel):
    day: Optional[float] = Field(None, ge=0, le=1e6)
    week: Optional[float] = Field(None, ge=0, le=1e6)
    month: Optional[float] = Field(None, ge=0, le=1e6)


class Settings(BaseModel):
    fav_comps: List[str] = []
    fav_teams: List[int] = Field([], max_length=200)
    markets: List[str] = list(MARKETS)
    comps: List[str] = list(COMPS)
    min_odds: float = Field(1.15, ge=1.01, le=100)
    max_odds: float = Field(15, ge=1.02, le=1000)
    max_risk: str = Field("alto", pattern="^(bajo|medio|alto)$")
    legs: int = Field(4, ge=2, le=12)
    es_only: bool = True
    notify: bool = True
    limits: Limits = Limits()


@app.put("/api/settings")
def put_settings(x: Settings, u: User = Me):
    if x.min_odds >= x.max_odds:
        raise HTTPException(422, "La cuota mínima debe ser menor que la máxima.")
    d = x.model_dump()
    d["markets"] = [m for m in d["markets"] if m in MARKETS]; d["comps"] = [c for c in d["comps"] if c in COMPS]; d["fav_comps"] = [c for c in d["fav_comps"] if c in COMPS]
    with session() as s:
        o = s.get(User, u.id); o.settings = d
        return ok(user_json(o))


# ------------------------------------------------------------------ catálogo
@app.get("/api/catalog")
def catalog(u: User = Me):
    return ok({"comps": list(COMPS.values()), "markets": [{"code": k, "name": v[0], "sels": [{"code": s, "label": label(k, s)} for s in v[1]]} for k, v in MARKETS.items()], "groups": GROUPS})


def period(start, end, comps, u, max_days=31):
    try:
        a, b = (datetime.fromisoformat(x.replace("Z", "+00:00")) for x in (start, end))
        a, b = (x if x.tzinfo else x.replace(tzinfo=timezone.utc) for x in (a, b))
    except ValueError:
        raise HTTPException(422, "Fechas no válidas.")
    if not timedelta(0) < b - a <= timedelta(days=max_days):
        raise HTTPException(422, "Intervalo de fechas no válido.")
    c = [x for x in comps.split(",") if x in COMPS] if comps else picks.prefs(u)["comps"]
    return a, b, c


def light(s, m):
    """Ficha de lista: partido y probabilidades 1X2 si hay análisis."""
    d = analysis.match_dict(m)
    if m.status == "scheduled" and m.kickoff > now():
        c = STATE.core(m.id, STATE.odds(s, m.id))
        if c and c["enough"]:
            d["p"] = [round(c["probs"][("1X2", x)][0], 4) for x in "1X2"]; d["xg"] = [round(c["lh"], 2), round(c["la"], 2)]
            g = lambda a, b: round(c["probs"][(a, b)][0], 4)
            d["q"] = {"o25": g("OU2.5", "over"), "btts": g("BTTS", "yes"), "corners": round(c["mch"] + c["mca"], 1), "cards": round(c["mk"], 1), "conf": STATE.confidence(c, "1X2")["level"], "odds": c["has_market"]}
        else:
            d["nodata"] = True
    return d


@app.get("/api/matches")
def matches(start: str, end: str, comps: str = "", u: User = Me, _=Eng):
    a, b, c = period(start, end, comps, u)
    with session() as s:
        ms = s.scalars(select(Match).where(Match.kickoff >= a, Match.kickoff < b, Match.comp.in_(c)).order_by(Match.kickoff, Match.comp).limit(1200)).all()
        return ok({"items": [light(s, m) for m in ms], "sources": sources(s)})


def sources(s):
    f = kv_get(s, "source:fixtures") or {}
    from .db import KV
    at = {k: (r.updated_at.isoformat() if (r := s.get(KV, "job:" + k)) else None) for k in ("data", "live", "train")}
    return {"data_at": at["data"], "live_at": at["live"], "train_at": at["train"], "odds_published": f.get("published"), "fitted_at": STATE.fitted.isoformat() if STATE.ready else None}


@app.get("/api/search")
def search(q: str, u: User = Me, _=Eng):
    q = q.strip()[:60]
    if len(q) < 2:
        return ok({"teams": [], "matches": []})
    from .sources.espn import norm
    k = norm(q)
    hit = sorted((t for t in STATE.teams.values() if k in norm(t["name"]) or q.lower() in t["name"].lower()), key=lambda t: (t["league"] is None, len(t["name"])))[:12]
    ids = [t["id"] for t in hit]
    with session() as s:
        ms = s.scalars(select(Match).where(or_(Match.home_id.in_(ids), Match.away_id.in_(ids)), Match.kickoff > now() - timedelta(hours=3), Match.status != "postponed").order_by(Match.kickoff).limit(12)).all() if ids else []
        return ok({"teams": hit, "matches": [analysis.match_dict(m) for m in ms]})


@app.get("/api/match/{mid}")
def match(mid: int, u: User = Me, _=Eng):
    warn = None
    try:
        external.api_football(mid)
    except Exception as e:
        warn = str(e)[:160]
    a = analysis.analyze(mid, u.id, picks.prefs(u)["es_only"])
    if not a:
        raise HTTPException(404, "Ese partido no existe.")
    a["warning"] = warn
    if a["prediction"]:
        with session() as s:
            a["absent"] = (builder_data(s, s.get(Match, mid), a["odds"])["data"] or {}).get("absent")
    a["odds"] = [o for o in a["odds"] if o["market"] in MARKETS]
    return ok(a)


# ------------------------------------------------------------------ apuestas
def chosen(s, start, end, comps, ids, u):
    a, b, c = period(start, end, comps, u, 10)
    ms = picks.upcoming(s, a, b, c)
    return [m for m in ms if m.id in set(ids)] if ids else ms


@app.get("/api/singles")
def singles(start: str, end: str, comps: str = "", u: User = Me, _=Eng):
    with session() as s:
        return ok({**picks.singles(s, chosen(s, start, end, comps, None, u), u), "sources": sources(s), "ev_adj": STATE.report.get("ev_adj")})


@app.get("/api/ranking")
def ranking(start: str, end: str, comps: str = "", u: User = Me, _=Eng):
    with session() as s:
        return ok({**picks.ranking(s, chosen(s, start, end, comps, None, u), u), "sources": sources(s), "ev_adj": STATE.report.get("ev_adj")})


class ComboReq(BaseModel):
    start: str
    end: str
    comps: str = ""
    ids: List[int] = Field([], max_length=400)
    mode: str = Field(pattern="^(conservadora|equilibrada|alta|muyalta|personalizada)$")
    markets: List[str] = []
    target: float = Field(5, ge=1.2, le=1000)
    max_legs: int = Field(4, ge=2, le=12)


@app.post("/api/combos")
def combos(x: ComboReq, u: User = Me, _=Eng):
    with session() as s:
        ms = chosen(s, x.start, x.end, x.comps, x.ids, u)
        return ok(picks.combos(s, ms, u, x.mode, custom={"markets": x.markets, "target": x.target, "max_legs": x.max_legs}))


class Sel(BaseModel):
    match_id: int
    market: str
    sel: str


def good(l):
    return valid(l.market, l.sel) or (builder.split(l.market) is not None and l.sel == "over")


class EvalReq(BaseModel):
    legs: List[Sel] = Field(min_length=1, max_length=20)


@app.post("/api/combos/evaluate")
def evaluate(x: EvalReq, u: User = Me, _=Eng):
    if any(not good(l) for l in x.legs) or len({(l.match_id, l.market) for l in x.legs}) < len(x.legs):
        raise HTTPException(422, "Selecciones no válidas o repetidas en el mismo mercado.")
    with session() as s:
        r = picks.evaluate(s, [l.model_dump() for l in x.legs], u)
        if not r:
            raise HTTPException(409, "Alguna selección ya no está disponible: el partido ha empezado o no tiene datos suficientes.")
        return ok(r)


# ------------------------------------------------------------------ crear apuesta
def sim_of(c):
    return {"M": [round(float(v), 7) for v in c["M"].ravel()], "mch": c["mch"], "mca": c["mca"], "mk": c["mk"]}


def builder_data(s, m, odds):
    """Jugadores del partido con sus probabilidades, o el motivo por el que no las hay."""
    if m.status != "scheduled" or m.kickoff <= now():
        return {"data": None, "why_none": "El partido ya ha empezado o terminado."}
    b, why = builder.build(s, m.id, odds)
    return {"data": b, "why_none": why}


@app.get("/api/builder/{mid}")
def get_builder(mid: int, u: User = Me, _=Eng):
    with session() as s:
        m = s.get(Match, mid)
        if not m:
            raise HTTPException(404, "Ese partido no existe.")
        odds = STATE.odds(s, mid, u.id); r = builder_data(s, m, odds); md = analysis.match_dict(m)
        c = STATE.core(mid, odds) if r["data"] else None
        rows = analysis.market_rows(c, odds, picks.prefs(u)["es_only"]) if c else []
        for x in rows:
            x["label"] = label(x["market"], x["sel"], md["home"]["name"], md["away"]["name"])
        sm = espn.summary(m) if c and m.kickoff - now() < timedelta(hours=3) else None
        return ok({**r, "match": md, "rows": rows, "sim": sim_of(c) if c else None, "lineups": (sm or {}).get("lineups") or None, "meta": {"phi": STATE.art["phi"], "corr": STATE.art["corr"]}})


# ------------------------------------------------------------------ cuotas
@app.get("/api/odds/{mid}")
def odds(mid: int, u: User = Me, _=Eng):
    with session() as s:
        m = s.get(Match, mid)
        if not m:
            raise HTTPException(404, "Ese partido no existe.")
        od = STATE.odds(s, mid, u.id)
        hist = s.scalars(select(Odd).where(Odd.match_id == mid, Odd.market.in_(MARKETS), or_(Odd.user_id.is_(None), Odd.user_id == u.id)).order_by(Odd.captured_at, Odd.id)).all()
        c = STATE.core(mid, od) if m.status == "scheduled" else None
        pr = {f"{k[0]}|{k[1]}": round(v[0], 4) for k, v in c["probs"].items()} if c and c["enough"] else None
        mk = {}
        for k, (name, sels) in MARKETS.items():
            by = {}
            for o in od:
                if o["market"] == k:
                    by.setdefault(o["book"], {})[o["sel"]] = o
            if not by:
                continue
            q = STATE.consensus(od, k)
            mk[k] = {"name": name, "sels": [{"code": x, "label": label(k, x, STATE.teams[m.home_id]["name"], STATE.teams[m.away_id]["name"])} for x in sels],
                     "books": [{"book": b, "es": next(iter(v.values()))["es"], "manual": next(iter(v.values()))["manual"], "at": min(x["at"] for x in v.values()), "stale": any(x["stale"] for x in v.values()), "prices": {a: z["price"] for a, z in v.items()},
                                "margin": round(sum(1 / v[x]["price"] for x in sels) - 1, 4) if all(x in v for x in sels) and k != "DC" else None} for b, v in sorted(by.items())],
                     "fair": [round(float(x), 4) for x in q] if q is not None and k != "DC" else None}
        return ok({"match": analysis.match_dict(m), "markets": mk, "probs": pr, "ev_adj": STATE.report.get("ev_adj"),
                   "history": [{"book": h.book, "market": h.market, "sel": h.sel, "price": h.price, "at": h.captured_at.isoformat(), "source": h.source} for h in hist]})


class ManualOdd(BaseModel):
    match_id: int
    market: str
    sel: str
    price: float = Field(gt=1, le=1000)
    book: str = Field("Mi cuota", min_length=1, max_length=60)


@app.post("/api/odds")
def add_odd(x: ManualOdd, u: User = Me):
    if not valid(x.market, x.sel):
        raise HTTPException(422, "Mercado no válido.")
    with session() as s:
        m = s.get(Match, x.match_id)
        if not m or m.status != "scheduled" or m.kickoff <= now():
            raise HTTPException(409, "Solo se pueden añadir cuotas antes del inicio del partido.")
        upsert_odds(s, x.match_id, x.book.strip() + " (manual)", x.market, x.sel, x.price, "manual", now(), u.id)
    return ok({"ok": True})


@app.delete("/api/odds/{mid}/manual")
def del_odds(mid: int, u: User = Me):
    with session() as s:
        s.execute(delete(Odd).where(Odd.match_id == mid, Odd.user_id == u.id))
    return ok({"ok": True})


# ------------------------------------------------------------------ estadísticas
@app.get("/api/standings/{comp}")
def standings(comp: str, u: User = Me, _=Eng):
    if comp not in COMPS:
        raise HTTPException(404, "Competición desconocida.")
    st = espn.standings(comp)
    with session() as s:
        ids = {t.espn_id: t.id for t in s.scalars(select(Team).where(Team.espn_id.isnot(None)))}
    for g in (st or {}).get("groups", []):
        for r in g["rows"]:
            r["id"] = ids.get(r["espn_id"]); r["logo"] = (STATE.teams.get(r["id"]) or {}).get("logo"); r["note"] = analysis.zone(r["note"])
    rows = []
    if comp in LEAGUES:
        df = STATE.df; d = df[(df.comp == comp) & (df.season == df.season.max()) & df.done]
        for t in sorted(set(d.home_id) | set(d.away_id)):
            x = analysis._side(d[(d.home_id == t) | (d.away_id == t)], t)
            a, rec = analysis._avg(x), analysis._rec(x)
            rows.append({"team": STATE.teams[t], "elo": analysis.r(STATE.elo.get(t), 0), "pj": rec["n"], "ppg": rec["ppg"], "gf": rec["gf_avg"], "ga": rec["ga_avg"], **{k: v["v"] for k, v in a.items()}})
    return ok({"standings": st, "teams": rows})


@app.get("/api/team/{tid}")
def team(tid: int, u: User = Me, _=Eng):
    if tid not in STATE.teams:
        raise HTTPException(404, "Ese equipo no existe.")
    with session() as s:
        p = analysis.team_profile(tid, None, None, s)
        nx = s.scalars(select(Match).where(or_(Match.home_id == tid, Match.away_id == tid), Match.kickoff > now(), Match.status == "scheduled").order_by(Match.kickoff).limit(5)).all()
        p["next"] = [light(s, m) for m in nx]
    return ok(p)


@app.get("/api/report")
def report(u: User = Me, _=Eng):
    return ok(STATE.report)


# ------------------------------------------------------------------ seguimiento
@app.get("/api/performance")
def performance(only: str = "", u: User = Me):
    with session() as s:
        return ok(track.performance(s, only))


@app.get("/api/predictions")
def predictions(page: int = 0, state: str = "", market: str = "", comp: str = "", u: User = Me):
    with session() as s:
        q = select(Prediction, Match, PredictionResult).join(Match, Match.id == Prediction.match_id).outerjoin(PredictionResult, PredictionResult.prediction_id == Prediction.id)
        if state == "pendientes":
            q = q.where(PredictionResult.prediction_id.is_(None))
        if state == "aciertos":
            q = q.where(PredictionResult.won.is_(True))
        if state == "fallos":
            q = q.where(PredictionResult.won.is_(False))
        if market:
            q = q.where(Prediction.market == market)
        if comp:
            q = q.where(Prediction.comp == comp)
        rows = s.execute(q.order_by(Match.kickoff.desc(), Prediction.id).offset(max(page, 0) * 50).limit(51)).all()
        tm = STATE.teams if STATE.ready else {t.id: {"id": t.id, "name": t.name, "logo": t.logo} for t in s.scalars(select(Team))}
        return ok({"more": len(rows) > 50, "items": [{"id": p.id, "match": analysis.match_dict(m, tm), "market": p.market, "line": p.line, "prob": p.prob, "price": p.price, "book": p.book, "confidence": p.confidence, "category": p.category,
                                                      "created_at": p.created_at.isoformat(), "settled": r is not None, "won": r.won if r else None} for p, m, r in rows[:50]]})


class BetReq(EvalReq):
    stake: float = Field(0, ge=0, le=1e6)
    price: Optional[float] = Field(None, gt=1, le=1e6)
    kind: str = Field("simple", max_length=20)


@app.post("/api/bets")
def add_bet(x: BetReq, u: User = Me, _=Eng):
    if any(not good(l) for l in x.legs) or len({(l.match_id, l.market) for l in x.legs}) < len(x.legs):
        raise HTTPException(422, "Selecciones no válidas.")
    with session() as s:
        for k, b in track.bankroll(s, u).items():
            if b["limit"] is not None and b["spent"] + x.stake > b["limit"] + 1e-9:
                n = {"day": "diario", "week": "semanal", "month": "mensual"}[k]
                raise HTTPException(409, f"Esta apuesta supera tu límite {n} de {b['limit']:.2f} € (llevas {b['spent']:.2f} €). No se ha guardado.")
        r = picks.evaluate(s, [l.model_dump() for l in x.legs], u)
        if not r:
            raise HTTPException(409, "Alguna selección ya no está disponible.")
        price = x.price or r["odds"]
        if x.stake and not price:
            raise HTTPException(422, "Indica la cuota total que te ofrece la casa para registrar el importe.")
        legs = [{"match_id": l["match"]["id"], "market": l["market"], "sel": l["sel"], "label": l["label"], "odds": l["odds"], "est": l["est"], "prob": l["prob"], "home": l["match"]["home"]["name"], "away": l["match"]["away"]["name"], "kickoff": l["match"]["kickoff"], "comp": l["match"]["comp"]["code"]} for l in r["legs"]]
        b = Bet(user_id=u.id, kind=x.kind if len(legs) > 1 else "simple", legs=json.loads(json.dumps(legs, default=_np)), price=price, prob=float(r["prob"]), stake=x.stake, created_at=now())
        s.add(b); s.flush()
        return ok({"id": b.id})


@app.get("/api/bets")
def bets(u: User = Me):
    with session() as s:
        rows = s.execute(select(Bet, BetResult).outerjoin(BetResult, BetResult.bet_id == Bet.id).where(Bet.user_id == u.id).order_by(Bet.id.desc()).limit(300)).all()
        items = []
        for b, r in rows:
            legs = [{**l, "state": track.leg_state(s, l)} for l in b.legs]
            items.append({"id": b.id, "kind": b.kind, "legs": legs, "price": b.price, "prob": b.prob, "stake": b.stake, "created_at": b.created_at.isoformat(), "settled": r is not None, "won": r.won if r else None, "returned": r.returned if r else None,
                          "deletable": all(datetime.fromisoformat(l["kickoff"]) > now() for l in b.legs)})
        done = [i for i in items if i["settled"] and i["won"] is not None]
        st = sum(i["stake"] or 0 for i in done); rt = sum(i["returned"] or 0 for i in done)
        lost = 0
        for i in done:
            if i["won"]:
                break
            lost += 1
        return ok({"items": items, "summary": {"n": len(done), "won": sum(bool(i["won"]) for i in done), "staked": round(st, 2), "returned": round(rt, 2), "roi": round(rt / st - 1, 4) if st else None,
                                               "expected_hits": round(sum(i["prob"] for i in done), 2)}, "bankroll": track.bankroll(s, u), "losing_streak": lost})


@app.delete("/api/bets/{bid}")
def del_bet(bid: int, u: User = Me):
    with session() as s:
        b = s.get(Bet, bid)
        if not b or b.user_id != u.id:
            raise HTTPException(404, "Esa apuesta no existe.")
        if any(datetime.fromisoformat(l["kickoff"]) <= now() for l in b.legs):
            raise HTTPException(409, "Ya ha empezado un partido: el registro no se puede borrar.")
        s.delete(b)
    return ok({"ok": True})


# ------------------------------------------------------------------ avisos y administración
@app.get("/api/notifications")
def notifications(u: User = Me):
    with session() as s:
        xs = s.scalars(select(Notification).where(Notification.user_id == u.id).order_by(Notification.id.desc()).limit(30)).all()
        out = [{"id": n.id, "text": n.text, "link": n.link, "read": n.read, "at": n.created_at.isoformat()} for n in xs]
        for n in xs:
            n.read = True
        return ok({"items": out})


SRC = {"footballdata": "football-data.co.uk: resultados y estadísticas", "fixtures": "football-data.co.uk: cuotas de la jornada", "espn": "ESPN: calendario, clasificaciones y cuotas de DraftKings", "prices": "ESPN: cuotas de Bet365 y DraftKings, también por jugador", "live": "ESPN: resultados en directo", "players": "ESPN: estadísticas de jugadores",
       "oddsapi": "The Odds API: cuotas", "apifootball": "API-Football: lesiones y cuotas"}


@app.get("/api/sources")
def get_sources(u: User = Me):
    from .db import KV
    with session() as s:
        out = []
        for k, n in SRC.items():
            r = s.get(KV, "source:" + k); v = r.value if r else {}
            opt = k in external.ENV
            out.append({"id": k, "name": n, "ok": v.get("ok") if r else None, "errors": v.get("errors"), "at": r.updated_at.isoformat() if r else None, "published": v.get("published"), "needs_key": opt, "has_key": bool(external.key(k)) if opt else None, "left": v.get("left")})
        return ok({"items": out, "phase": jobs.STATUS["phase"], "busy": jobs.STATUS["busy"], "signup_open": bool(kv_get(s, "signup_open")), "times": sources(s)})


class KeyReq(BaseModel):
    name: str = Field(pattern="^(oddsapi|apifootball)$")
    value: str = Field("", max_length=200)


@app.put("/api/admin/key")
def put_key(x: KeyReq, u: User = Depends(auth.owner)):
    with session() as s:
        kv_set(s, "key:" + x.name, x.value.strip() or None)
    if x.value:
        jobs.force_refresh()
    return ok({"ok": True})


@app.post("/api/admin/refresh")
def refresh(u: User = Depends(auth.owner)):
    jobs.force_refresh()
    return ok({"ok": True})


class SignupReq(BaseModel):
    open: bool


@app.put("/api/admin/signup")
def put_signup(x: SignupReq, u: User = Depends(auth.owner)):
    with session() as s:
        kv_set(s, "signup_open", x.open)
    return ok({"ok": True})


@app.get("/{path:path}")
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "No existe.")
    f = (DIST / path).resolve()
    if path and f.is_file() and DIST.resolve() in f.parents:
        return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {"Cache-Control": "no-cache"})
    if not (DIST / "index.html").exists():
        raise HTTPException(503, "Falta compilar la interfaz (frontend/dist).")
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})

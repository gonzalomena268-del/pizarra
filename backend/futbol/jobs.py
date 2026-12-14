"""Actualización automática en segundo plano."""
from __future__ import annotations

import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from . import track
from .config import COMPS, CUPS, DATA, ROOT
from .db import KV, Match, User, kv_get, kv_set, now, session
from .engine.state import STATE
from .sources import espn, external, footballdata, players, prices

BATCH = 600      # partidos con datos de jugadores que se descargan en cada vuelta (None: todos)
STATUS = {"phase": "iniciando", "busy": False, "error": None, "last_client": 0.0}
_wake = threading.Event()
_force = {"data": False}


def age(name):
    with session() as s:
        r = s.get(KV, "job:" + name)
        return (now() - r.updated_at).total_seconds() if r else 1e12


def mark(name):
    with session() as s:
        kv_set(s, "job:" + name, True)


def step(name, fn):
    """Ejecuta una tarea; un fallo de una fuente no detiene las demás y queda visible en Configuración."""
    try:
        return fn()
    except Exception as e:
        traceback.print_exc()
        with session() as s:
            kv_set(s, f"source:{name}", {"ok": False, "errors": [str(e)[:200]]})


def train():
    subprocess.run([sys.executable, "-m", "futbol.engine.train"], cwd=str(ROOT / "backend"), check=True, stdout=subprocess.DEVNULL)


def bootstrap():
    STATUS["phase"] = "Descargando los resultados desde 2022 (varios minutos, solo la primera vez)"
    footballdata.ingest_all(); footballdata.ingest_fixtures()
    STATUS["phase"] = "Cargando calendario, escudos y copas"
    espn.sync_season(); espn.sync_season(CUPS, back=datetime(footballdata.current_season() - 3, 7, 1, tzinfo=timezone.utc))
    footballdata.ingest_fixtures()
    STATUS["phase"] = "Entrenando y evaluando los modelos"
    train(); mark("train"); mark("data"); mark("calendar")


def sync_players():
    """Datos por jugador. La primera vez son miles de partidos: se reparten en varias vueltas y después se entrena."""
    STATUS["phase"] = "Descargando las estadísticas de los jugadores"
    n = players.sync(log=lambda *_: None, limit=BATCH)
    STATUS["backlog"] = BATCH is not None and n >= BATCH
    if not STATUS["backlog"] and STATE.ready and not STATE.art["players"]:
        train(); mark("train")
    return n


def after_data():
    STATUS["phase"] = "Recalculando pronósticos"
    STATE.refit()
    with session() as s:
        track.settle_all(s); track.record(s)
    with session() as s:
        track.notify(s)


def odds_comps(s):
    """Competiciones a consultar con clave: las favoritas o, si no hay, las cinco grandes y Champions."""
    fav = {c for u in s.scalars(select(User)) for c in ((u.settings or {}).get("fav_comps") or [])}
    soon = set(s.scalars(select(Match.comp).where(Match.status == "scheduled", Match.kickoff.between(now(), now() + timedelta(days=3))).distinct()))
    return [c for c in (fav or {"SP1", "E0", "I1", "D1", "F1", "UCL"}) if c in soon][:8]


def tick():
    if not (DATA / "model.joblib").exists():
        bootstrap(); after_data()
    if not STATE.ready and not STATE.refit():
        STATUS["phase"] = "Entrenando los modelos con las últimas mejoras"
        train(); mark("train")
    if not STATE.ready:
        after_data()
    if age("data") > 3 * 3600 or _force["data"]:
        _force["data"] = False
        STATUS["phase"] = "Actualizando resultados, calendario y cuotas"
        step("footballdata", lambda: footballdata.ingest_all(refresh_only=True, log=lambda *_: None))
        step("fixtures", footballdata.ingest_fixtures)
        full = age("calendar") > 24 * 3600
        step("espn", lambda: espn.sync_season(log=lambda *_: None, back=None if full else now() - timedelta(days=4), ahead_days=45 if full else 10))
        if full:
            mark("calendar")
        if external.key("oddsapi") and age("oddsapi") > 20 * 3600:     # el plan gratuito da 500 consultas al mes y cada liga gasta 2
            mark("oddsapi")
            with session() as s:
                cs = odds_comps(s)
            for c in cs:
                step("oddsapi", lambda c=c: external.odds_api(c))
        step("players", sync_players)
        STATUS["phase"] = "Consultando las cuotas de las casas"
        step("prices", lambda: prices.sync(log=lambda *_: None))
        mark("data"); after_data()
    elif STATUS.get("backlog"):
        step("players", sync_players); after_data()
    if age("train") > 7 * 86400:
        STATUS["phase"] = "Reentrenando los modelos con los últimos resultados"
        step("train", train); mark("train"); after_data()
    # directo
    active = time.time() - STATUS["last_client"] < 300
    with session() as s:
        live = list(s.scalars(select(Match.comp).where(Match.status.in_(("scheduled", "live")), Match.kickoff.between(now() - timedelta(hours=4), now() + timedelta(minutes=5))).distinct()))
        fin = s.scalar(select(func.count()).select_from(Match).where(Match.status == "finished"))
    if live and age("live") > (55 if active else 900):
        step("live", lambda: espn.refresh_live(live)); mark("live")
        with session() as s:
            if s.scalar(select(func.count()).select_from(Match).where(Match.status == "finished")) != fin:
                track.settle_all(s)


def loop():
    while True:
        STATUS["busy"] = True
        try:
            tick(); STATUS["error"] = None
        except Exception as e:
            traceback.print_exc(); STATUS["error"] = str(e)[:200]
        STATUS["busy"] = False; STATUS["phase"] = "al día" if STATE.ready else "esperando para reintentar"
        _wake.wait(20 if STATE.ready else 60); _wake.clear()


def start():
    threading.Thread(target=loop, daemon=True, name="jobs").start()


def force_refresh():
    _force["data"] = True; _wake.set()

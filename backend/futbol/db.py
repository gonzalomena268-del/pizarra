"""Esquema de base de datos (PostgreSQL o SQLite) y sesión."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import (JSON, BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, create_engine, event, text)
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.types import TypeDecorator

from .config import database_url

Base = declarative_base()


def now() -> datetime:
    return datetime.now(timezone.utc)


class UTC(TypeDecorator):
    """Fecha siempre en UTC y con zona, también en SQLite."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, v, dialect):
        if v is None:
            return None
        return (v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v.astimezone(timezone.utc))

    def process_result_value(self, v, dialect):
        if v is None:
            return None
        return v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v.astimezone(timezone.utc)


class Team(Base):
    __tablename__ = "teams"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    fd_name = Column(String(120), unique=True)
    espn_id = Column(String(20), unique=True)
    logo = Column(String(300))
    country = Column(String(60))
    league = Column(String(8), index=True)  # liga de la temporada más reciente


class Match(Base):
    """Datos reales: partidos, resultados y estadísticas observadas."""
    __tablename__ = "matches"
    id = Column(Integer, primary_key=True)
    comp = Column(String(8), index=True, nullable=False)
    season = Column(Integer, index=True, nullable=False)  # año de inicio
    kickoff = Column(UTC, index=True, nullable=False)
    home_id = Column(ForeignKey("teams.id"), index=True, nullable=False)
    away_id = Column(ForeignKey("teams.id"), index=True, nullable=False)
    status = Column(String(12), default="scheduled", index=True)  # scheduled live finished postponed
    minute = Column(String(16))
    neutral = Column(Boolean, default=False)
    venue = Column(String(160))
    referee = Column(String(80))
    hg = Column(Integer); ag = Column(Integer)        # 90 minutos
    hthg = Column(Integer); htag = Column(Integer)
    hxg = Column(Float); axg = Column(Float)
    hs = Column(Integer); as_ = Column("as", Integer)
    hst = Column(Integer); ast = Column(Integer)
    hf = Column(Integer); af = Column(Integer)
    hc = Column(Integer); ac = Column(Integer)
    hy = Column(Integer); ay = Column(Integer)
    hr = Column(Integer); ar = Column(Integer)
    hposs = Column(Float); aposs = Column(Float)
    goals = Column(JSON)          # [{min, side}] si la fuente lo publica
    hist_odds = Column(JSON)      # cuotas históricas medias/máximas previas y de cierre
    espn_id = Column(String(20), unique=True)
    stats_source = Column(String(40))
    stats_at = Column(UTC)
    updated_at = Column(UTC, default=now)
    source = Column(String(40))
    __table_args__ = (Index("ix_pair", "comp", "season", "home_id", "away_id"),)


class Player(Base):
    """Jugadores. id: identificador de ESPN."""
    __tablename__ = "players"
    id = Column(BigInteger, primary_key=True, autoincrement=False)
    name = Column(String(120), nullable=False)
    pos = Column(String(8))                # última posición conocida como titular
    num = Column(String(4))


class Appearance(Base):
    """Convocatoria y estadísticas reales de un jugador en un partido. mins=0: convocado sin jugar."""
    __tablename__ = "appearances"
    match_id = Column(ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True)
    player_id = Column(ForeignKey("players.id"), primary_key=True, index=True)
    team_id = Column(ForeignKey("teams.id"), index=True, nullable=False)
    home = Column(Boolean, nullable=False)
    starter = Column(Boolean, nullable=False)
    mins = Column(Integer, nullable=False)
    pos = Column(String(8))
    fc = Column(Integer); fa = Column(Integer)     # faltas cometidas / recibidas
    sh = Column(Integer); sot = Column(Integer)
    g = Column(Integer); a = Column(Integer)
    yc = Column(Integer); rc = Column(Integer)


class Odd(Base):
    """Cuotas reales. source: api | manual. Cada cambio es una fila nueva (histórico)."""
    __tablename__ = "odds"
    id = Column(Integer, primary_key=True)
    match_id = Column(ForeignKey("matches.id"), index=True, nullable=False)
    book = Column(String(60), nullable=False)
    market = Column(String(24), nullable=False)
    sel = Column(String(24), nullable=False)
    price = Column(Float, nullable=False)
    source = Column(String(40), nullable=False)
    user_id = Column(ForeignKey("users.id"), index=True)  # solo manuales
    captured_at = Column(UTC, nullable=False, default=now)   # hora del dato en origen
    seen_at = Column(UTC, nullable=False, default=now)       # última comprobación
    current = Column(Boolean, default=True, index=True)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(200), unique=True, nullable=False)
    name = Column(String(80))
    pw = Column(String(300), nullable=False)
    is_owner = Column(Boolean, default=False)
    settings = Column(JSON, default=dict)
    created_at = Column(UTC, default=now)


class Session(Base):
    __tablename__ = "sessions"
    id = Column(String(64), primary_key=True)  # sha256 del token
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    expires = Column(UTC, nullable=False)


class Prediction(Base):
    """Pronósticos registrados antes del inicio. Solo inserción (protegido por triggers)."""
    __tablename__ = "predictions"
    id = Column(Integer, primary_key=True)
    match_id = Column(ForeignKey("matches.id"), index=True, nullable=False)
    market = Column(String(24), nullable=False)
    sel = Column(String(24), nullable=False)
    line = Column(String(80), nullable=False)
    prob = Column(Float, nullable=False)
    prob_model = Column(Float)
    price = Column(Float); book = Column(String(60))
    confidence = Column(String(10), nullable=False)
    category = Column(String(20))          # recomendación simple, o null si solo seguimiento
    comp = Column(String(8), index=True)
    model_version = Column(String(40))
    created_at = Column(UTC, nullable=False, default=now)
    __table_args__ = (UniqueConstraint("match_id", "market", "sel", name="uq_pred"),)


class PredictionResult(Base):
    __tablename__ = "prediction_results"
    prediction_id = Column(ForeignKey("predictions.id"), primary_key=True)
    won = Column(Boolean)                  # null = anulada
    settled_at = Column(UTC, default=now)


class Bet(Base):
    """Apuesta simple o combinada guardada por un usuario."""
    __tablename__ = "bets"
    id = Column(Integer, primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    kind = Column(String(20), nullable=False)
    legs = Column(JSON, nullable=False)
    price = Column(Float)
    prob = Column(Float, nullable=False)
    stake = Column(Float, default=0)
    created_at = Column(UTC, nullable=False, default=now)


class BetResult(Base):
    __tablename__ = "bet_results"
    bet_id = Column(ForeignKey("bets.id", ondelete="CASCADE"), primary_key=True)
    won = Column(Boolean)
    returned = Column(Float, default=0)
    settled_at = Column(UTC, default=now)


class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True)
    user_id = Column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    text = Column(Text, nullable=False)
    link = Column(String(200))
    read = Column(Boolean, default=False)
    created_at = Column(UTC, default=now)


class KV(Base):
    """Caché y ajustes del servidor."""
    __tablename__ = "kv"
    key = Column(String(160), primary_key=True)
    value = Column(JSON)
    updated_at = Column(UTC, default=now)


_url = database_url()
engine = create_engine(_url, pool_pre_ping=True,
                       connect_args={"check_same_thread": False, "timeout": 60} if _url.startswith("sqlite") else {})
if _url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _pragma(c, _):
        c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA synchronous=NORMAL")

SessionLocal = sessionmaker(engine, expire_on_commit=False)


@contextmanager
def session():
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


_IMMUTABLE = ("predictions", "prediction_results", "bets", "bet_results")


def init_db():
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        if engine.dialect.name == "sqlite":
            for t in _IMMUTABLE:
                c.execute(text(f"CREATE TRIGGER IF NOT EXISTS {t}_ro BEFORE UPDATE ON {t} "
                               f"BEGIN SELECT RAISE(ABORT, 'registro inmutable'); END"))
            c.execute(text("CREATE TRIGGER IF NOT EXISTS predictions_nd BEFORE DELETE ON predictions "
                           "BEGIN SELECT RAISE(ABORT, 'registro inmutable'); END"))
        else:
            c.execute(text("CREATE OR REPLACE FUNCTION pizarra_ro() RETURNS trigger AS $$ "
                           "BEGIN RAISE EXCEPTION 'registro inmutable'; END $$ LANGUAGE plpgsql"))
            for t in _IMMUTABLE:
                ev = "UPDATE OR DELETE" if t == "predictions" else "UPDATE"
                c.execute(text(f"DROP TRIGGER IF EXISTS {t}_ro ON {t}"))
                c.execute(text(f"CREATE TRIGGER {t}_ro BEFORE {ev} ON {t} FOR EACH ROW EXECUTE FUNCTION pizarra_ro()"))


def kv_get(s, key, default=None, max_age=None):
    r = s.get(KV, key)
    if not r or (max_age is not None and (now() - r.updated_at).total_seconds() > max_age):
        return default
    return r.value


def kv_set(s, key, value):
    r = s.get(KV, key)
    if r:
        r.value = value; r.updated_at = now()
    else:
        s.add(KV(key=key, value=value, updated_at=now()))
    s.flush()

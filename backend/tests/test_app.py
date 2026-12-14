import math
from datetime import timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from futbol import track
from futbol.db import Match, Odd, Prediction, PredictionResult, engine, now, session
from futbol.engine import frame
from futbol.engine.state import STATE
from futbol.main import app


@pytest.fixture(scope="module")
def c():
    with TestClient(app, base_url="http://localhost") as c:
        r = c.post("/api/auth/register", json={"email": "prueba@example.com", "password": "clave-de-prueba-1"})
        assert r.status_code == 200 and r.json()["is_owner"]
        assert "httponly" in r.headers["set-cookie"].lower() and "samesite=lax" in r.headers["set-cookie"].lower()
        yield c


@pytest.fixture(scope="module")
def per():
    return {"start": now().isoformat(), "end": (now() + timedelta(days=3)).isoformat()}


def test_auth():
    with TestClient(app, base_url="http://localhost") as x:
        assert x.get("/api/me").status_code == 401 and x.get("/api/ranking?start=a&end=b").status_code == 401


def test_security(c):
    assert c.post("/api/auth/register", json={"email": "b@example.com", "password": "otra-clave-larga"}).status_code == 403  # registro cerrado
    assert c.post("/api/admin/refresh", headers={"origin": "http://malo.example"}).status_code == 403
    with session() as s:
        from futbol.db import User
        assert s.scalars(select(User)).first().pw.startswith("$argon2")
    with TestClient(app, base_url="http://localhost") as x:
        codes = [x.post("/api/auth/login", json={"email": "nadie@example.com", "password": "x"}).status_code for _ in range(10)]
        assert codes[0] == 401 and codes[-1] == 429
    from futbol import auth
    auth._fails.clear()


def test_no_lookahead():
    """Las variables de un partido no cambian si se borra todo lo posterior."""
    df = frame.load(); cut = len(df) // 2
    a, _ = frame.sequential(df.copy()); b, _ = frame.sequential(df.iloc[:cut + 1].copy())
    for k in ("eh", "ea", "fh", "gh", "nh"):
        assert np.allclose(a[k].iloc[:cut + 1], b[k], equal_nan=True)


def test_match_is_coherent(c, per):
    ms = [m for m in c.get("/api/matches", params=per).json()["items"] if m.get("p")]
    assert ms
    for m in ms[:8]:
        assert sum(m["p"]) == pytest.approx(1, abs=1e-3)
        a = c.get(f"/api/match/{m['id']}").json()
        mk = {(x["market"], x["sel"]): x for x in a["prediction"]["markets"]}
        P = lambda a, b: mk[(a, b)]["prob"]
        assert P("DC", "1X") == pytest.approx(P("1X2", "1") + P("1X2", "X"), abs=2e-3)
        assert P("OU1.5", "over") >= P("OU2.5", "over") >= P("OU3.5", "over") and P("OU1.5", "over") >= P("BTTS", "yes")
        for x in mk.values():
            assert x["fair"] == pytest.approx(1 / x["prob"], abs=0.0051 + 5.1e-5 / x["prob"] ** 2) and x["range"][0] <= x["prob"] <= x["range"][1]
            if x["odds"]:
                assert x["ev_raw"] == pytest.approx(x["prob"] * x["odds"] - 1, abs=1e-3) and x["ev"] <= x["ev_raw"] + 1e-9 and x["book"]


def test_odds_are_real(c, per):
    """Toda cuota mostrada existe en la base con operador, fuente y hora."""
    for x in c.get("/api/ranking", params=per).json()["items"]:
        with session() as s:
            o = s.scalars(select(Odd).where(Odd.match_id == x["match"]["id"], Odd.book == x["book"], Odd.market == x["market"], Odd.sel == x["sel"], Odd.current.is_(True))).first()
            assert o and o.price == x["odds"] and o.source


def test_combos(c, per):
    for mode, lo, hi in (("conservadora", 1.7, 3.2), ("equilibrada", 4, 9), ("alta", 15, 45)):
        r = c.post("/api/combos", json={**per, "mode": mode}).json()
        assert r["items"] or r["why_none"]
        for i in r["items"]:
            assert lo - .01 <= i["odds"] <= hi + .01 and math.prod(l["odds"] for l in i["legs"]) == pytest.approx(i["odds"], abs=0.01)
            assert len({l["match"]["id"] for l in i["legs"]}) == len(i["legs"]) and i["range"][0] <= i["prob"] <= i["range"][1]
    ids = [m["id"] for m in c.get("/api/matches", params=per).json()["items"] if m.get("p")][:12]
    r = c.post("/api/combos", json={**per, "mode": "personalizada", "ids": ids, "markets": ["1X2"], "target": 6, "max_legs": 3}).json()
    for i in r["items"]:
        assert len(i["legs"]) <= 3 and all(l["market"] == "1X2" and l["match"]["id"] in ids for l in i["legs"]) and 5.4 <= i["odds"] <= 7.21


def test_correlation(c, per):
    mid = next(m["id"] for m in c.get("/api/matches", params=per).json()["items"] if m.get("p"))
    L = lambda *x: {"legs": [{"match_id": mid, "market": a, "sel": b} for a, b in x]}
    r = c.post("/api/combos/evaluate", json=L(("OU2.5", "over"), ("BTTS", "yes"))).json()
    assert r["prob"] > r["naive"] * 1.1 and r["odds"] is None and r["odds_note"]
    r = c.post("/api/combos/evaluate", json=L(("OU1.5", "under"), ("BTTS", "yes"))).json()
    assert r["prob"] < 1e-4   # imposible a la vez


def test_manual_odds_limits_and_bets(c, per):
    mid = next(m["id"] for m in c.get("/api/matches", params=per).json()["items"] if m.get("p"))
    assert c.post("/api/odds", json={"match_id": mid, "market": "BTTS", "sel": "yes", "price": 2.05, "book": "Codere"}).status_code == 200
    x = next(x for x in c.get(f"/api/match/{mid}").json()["prediction"]["markets"] if x["market"] == "BTTS" and x["sel"] == "yes")
    assert x["odds"] == 2.05 and x["odds_manual"]
    st = c.get("/api/me").json()["settings"]; st["limits"]["day"] = 10
    assert c.put("/api/settings", json=st).status_code == 200
    leg = {"legs": [{"match_id": mid, "market": "BTTS", "sel": "yes"}]}
    assert c.post("/api/bets", json={**leg, "stake": 8}).status_code == 200
    r = c.post("/api/bets", json={**leg, "stake": 5}); assert r.status_code == 409 and "límite diario" in r.json()["detail"]
    b = c.get("/api/bets").json(); assert b["bankroll"]["day"]["spent"] == 8 and len(b["items"]) == 1
    # liquidación
    with session() as s:
        m = s.get(Match, mid); old = (m.status, m.hg, m.ag); m.status, m.hg, m.ag = "finished", 1, 1
    with session() as s:
        track.settle_all(s)
    b = c.get("/api/bets").json()["items"][0]; assert b["won"] is True and b["returned"] == pytest.approx(16.4)
    with session() as s:
        m = s.get(Match, mid); m.status, m.hg, m.ag = old


def test_predictions_are_immutable():
    with session() as s:
        n = track.record(s)
        assert n or s.scalars(select(Prediction)).first()
        assert track.record(s) == 0   # no duplica
        p = s.scalars(select(Prediction)).first(); m = s.get(Match, p.match_id)
        assert p.created_at < m.kickoff
    for q in ("UPDATE predictions SET prob=0.99", "DELETE FROM predictions"):
        with pytest.raises(Exception, match="inmutable"):
            with engine.begin() as e:
                e.execute(text(q))


def test_pages(c):
    for u in ("/api/report", "/api/performance", "/api/predictions", "/api/sources", "/api/catalog", "/api/notifications", "/api/search?q=madrid"):
        assert c.get(u).status_code == 200, u
    assert "key:" not in c.get("/api/sources").text
    assert c.get("/api/..%2f..%2fdata%2fpizarra.db").status_code == 404


class Resp:
    headers = {"x-requests-remaining": "497"}

    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d


def _next_match():
    with session() as s:
        m = s.scalars(select(Match).where(Match.comp.in_(("SP1", "E0", "I1")), Match.status == "scheduled", Match.kickoff > now() + timedelta(hours=1)).order_by(Match.kickoff)).first()
        return m, STATE.teams[m.home_id]["name"], STATE.teams[m.away_id]["name"]


def test_the_odds_api_adapter(c, monkeypatch):
    """Formato documentado por The Odds API v4; no sustituye a una prueba con clave real."""
    from futbol.sources import external as x
    m, h, a = _next_match()
    z = now().isoformat()
    ev = {"home_team": h + " CF", "away_team": a, "commence_time": m.kickoff.isoformat(), "bookmakers": [
        {"key": "codere", "title": "Codere", "last_update": z, "markets": [{"key": "h2h", "last_update": z, "outcomes": [{"name": h + " CF", "price": 2.11}, {"name": a, "price": 3.6}, {"name": "Draw", "price": 3.3}]},
                                                                           {"key": "totals", "last_update": z, "outcomes": [{"name": "Over", "price": 1.95, "point": 2.5}, {"name": "Under", "price": 1.87, "point": 2.5}]}]},
        {"key": "matchbook", "title": "Matchbook", "last_update": z, "markets": [{"key": "h2h", "outcomes": [{"name": "Draw", "price": 99}]}]}]}
    monkeypatch.setattr(x, "key", lambda n: "k"); monkeypatch.setattr(x, "get", lambda *a, **k: Resp([ev, {**ev, "home_team": "Equipo Inexistente", "away_team": "Otro Distinto"}]))
    assert x.odds_api(m.comp) == 5 and x.odds_api(m.comp) == 0
    with session() as s:
        o = {(q.market, q.sel): q.price for q in s.scalars(select(Odd).where(Odd.match_id == m.id, Odd.source == "The Odds API"))}
    assert o == {("1X2", "1"): 2.11, ("1X2", "2"): 3.6, ("1X2", "X"): 3.3, ("OU2.5", "over"): 1.95, ("OU2.5", "under"): 1.87}


def test_api_football_adapter(c, monkeypatch):
    from futbol.config import COMPS
    from futbol.sources import external as x
    m, h, a = _next_match()
    data = {"/fixtures": [{"fixture": {"id": 9, "date": m.kickoff.isoformat()}, "league": {"id": COMPS[m.comp]["apif"]}, "teams": {"home": {"name": h}, "away": {"name": a}}}],
            "/injuries": [{"player": {"name": "Jugador de prueba", "type": "Missing Fixture", "reason": "Knee Injury"}, "team": {"name": a}}],
            "/odds": [{"update": now().isoformat(), "bookmakers": [{"name": "Betsson", "bets": [{"name": "Both Teams Score", "values": [{"value": "Yes", "odd": "1.80"}, {"value": "No", "odd": "1.95"}]}]}]}]}
    monkeypatch.setattr(x, "key", lambda n: "k"); monkeypatch.setattr(x, "_af", lambda p, **k: data[p])
    assert x.api_football(m.id)
    r = c.get(f"/api/match/{m.id}").json()
    assert r["injuries"]["items"][0]["team"] == "away"
    b = next(q for q in r["prediction"]["markets"] if q["market"] == "BTTS" and q["sel"] == "no")
    assert b["odds"] == 1.95 and b["book"] == "Betsson" and b["implied_fair"]


def test_key_never_leaks(monkeypatch):
    from futbol.sources import http
    class R:
        status_code = 401
    monkeypatch.setattr(http.client, "get", lambda *a, **k: R())
    with pytest.raises(PermissionError) as e:
        http.get("https://api.the-odds-api.com/v4/x?apiKey=SECRETO")
    assert "SECRETO" not in str(e.value)


def test_player_builder(c, per):
    """Crear apuesta: jugadores reales, probabilidades ordenadas y conjunta posible."""
    from futbol.db import Appearance
    if STATE.shares is None:
        pytest.skip("sin datos de jugadores")
    ms = [m for m in c.get("/api/matches", params=per).json()["items"] if m.get("p")]
    d = next(x for x in (c.get(f"/api/builder/{m['id']}").json() for m in ms) if x["data"])
    b, mid = d["data"], d["match"]["id"]
    assert len({p["side"] for p in b["players"]}) == 2 and d["rows"] and len(d["sim"]["M"]) == 121
    L = {k: i for i, k in enumerate(b["lines"])}
    for p in b["players"]:
        q = lambda k: p["p"][L[k]]
        assert q("FC0.5") >= q("FC1.5") >= q("FC2.5") and q("TI0.5") >= q("TI1.5") and all(lo <= v <= hi for lo, v, hi in zip(p["lo"], p["p"], p["hi"]))
    with session() as s:      # nadie aparece con un equipo con el que no ha jugado
        for p in b["players"]:
            assert s.scalars(select(Appearance).where(Appearance.player_id == p["id"], Appearance.team_id == d["match"][p["side"]]["id"])).first()
    a, z = [p for p in b["players"] if p["grp"] > 2][:2]
    legs = [{"match_id": mid, "market": f"J{a['id']}.GO0.5", "sel": "over"}, {"match_id": mid, "market": f"J{a['id']}.TP0.5", "sel": "over"}, {"match_id": mid, "market": f"J{z['id']}.FC0.5", "sel": "over"}]
    r = c.post("/api/combos/evaluate", json={"legs": legs}).json()
    assert 0 < r["prob"] <= min(x["prob"] for x in r["legs"]) + 1e-9 and r["odds"] is None
    two = c.post("/api/combos/evaluate", json={"legs": legs[:2]}).json()
    assert two["prob"] == pytest.approx(a["p"][L["GO0.5"]], rel=0.1)      # marcar implica un tiro a puerta
    for bad in ("J1.GO0.5", "J1.XX0.5", f"J{a['id']}.GO7.5", "J1;.GO0.5"):
        assert c.post("/api/combos/evaluate", json={"legs": [{"match_id": mid, "market": bad, "sel": "over"}]}).status_code in (409, 422)
    assert c.post("/api/combos/evaluate", json={"legs": [{**legs[0], "sel": "under"}]}).status_code == 422


def test_player_settlement():
    from types import SimpleNamespace as N
    from futbol.engine import builder
    row = N(mins=80, fc=2, fa=0, sh=3, sot=1, g=0, a=1, yc=0, rc=1)
    for mk, w in (("FC1.5", True), ("FC2.5", False), ("FR0.5", False), ("TI2.5", True), ("TP1.5", False), ("GO0.5", False), ("AS0.5", True), ("GA0.5", True), ("TA0.5", True)):
        assert builder.settle("J7." + mk, row) is w
    assert builder.settle("J7.GO0.5", None) == "void" and builder.settle("J7.GO0.5", N(mins=0)) == "void"


def test_parse_free_odds():
    from futbol.sources.espn import parse_odds
    q = lambda l, o: {"close": {"line": l, "odds": o}}
    d = {"odds": [{"moneyline": {"home": q("", "+220"), "away": q("", "+110"), "draw": q("", "+280")}, "total": {"over": q("o2.5", "-140"), "under": q("u2.5", "+110")}}]}
    assert parse_odds(d) == [("1X2", "1", 3.2), ("1X2", "X", 3.8), ("1X2", "2", 2.1), ("OU2.5", "over", 1.714), ("OU2.5", "under", 2.1)]
    assert parse_odds({}) == [] and parse_odds({"odds": [None]}) == [] and parse_odds({"odds": [{"moneyline": {"home": q("", "OFF")}}]}) == []


def test_parse_prices():
    """Cuotas de jugadores y de partido: la primera fila de cada línea es «más»; lo que no cuadra se descarta."""
    from futbol.sources.prices import frac, parse_b365, parse_props
    ref = lambda k, i: {k[:-1]: {"$ref": f"http://x/{k}/{i}?lang=en"}}
    row = lambda n, v, t=None, **k: {"type": {"name": n}, "current": {"over": {"value": v}, **({"target": {"value": t}} if t else {})}, **k}
    r = parse_props([row("Fouls Committed Milestones", 1.5, 2.0, **ref("athletes", 7)), row("To Receive a Card", 2.7, **ref("athletes", 7)), row("Shots Milestones", 9.0, 6.0, **ref("athletes", 7)),
                     row("Both Teams To Score", 1.8), row("Both Teams To Score", 2.0), row("Total Corners", 1.71, 8.5), row("Total Corners", 2.15, 9.5), row("Total Corners", 2.0, 8.5), row("Total Corners", 1.6, 9.5),
                     row("Team Total Goals", 2.65, 1.5, **ref("teams", 1)), row("Team Total Goals", 1.4, 1.5, **ref("teams", 1)), row("Team Total Goals", 3.0, 0.5, **ref("teams", 2)), row("Team Total Goals", 3.0, 0.5, **ref("teams", 2)),
                     row("Double Chance", 1.5, **ref("teams", 1)), row("Double Chance", 1.4, **ref("teams", 2)), row("Double Chance", 1.36)], "1", "2")
    d = {(m, s): v for m, s, v in r}
    assert d[("J7.FC1.5", "over")] == 1.5 and d[("J7.TA0.5", "over")] == 2.7 and not any(m.startswith("J7.TI") for m, _ in d)
    assert d[("BTTS", "yes")] == 1.8 and d[("CO8.5", "over")] == 1.71 and d[("CO9.5", "under")] == 1.6 and d[("HG1.5", "under")] == 1.4
    assert d[("DC", "1X")] == 1.5 and d[("DC", "12")] == 1.36 and ("AG0.5", "over") not in d
    assert frac("10/11") == 1.909 and frac("x") is None and frac(None) is None
    b = {"bettingOdds": {"teamOdds": {"preMatchFullTimeResultHome": {"value": "4/5"}, "preMatchFullTimeResultDraw": {"value": "14/5"}, "preMatchFullTimeResultAway": {"value": "16/5"}, "preMatchOverUnderHandicap": {"value": "2.75"},
                         "preMatchGoalLineOver": {"value": "7/8"}, "preMatchGoalLineUnder": {"value": "39/40"}}, "playerOdds": {"preMatchAnyTimeGoalScorer": [{"player": "José Pérez", "value": "6/5"}, {"player": "Otro"}]}}}
    assert parse_b365(b, {"jose perez": 9}) == [("1X2", "1", 1.8), ("1X2", "X", 3.8), ("1X2", "2", 4.2), ("J9.GO0.5", "over", 2.2)] and parse_b365(None, {}) == []


def test_best_price_ignores_gone_odds():
    """Una cuota vieja y más alta que las de hoy no se enseña como si siguiera existiendo."""
    from futbol.engine.analysis import best_price
    o = lambda p, stale=False, es=True, book="Bet365": {"price": p, "stale": stale, "es": es, "manual": False, "book": book}
    dk = lambda p: o(p, es=False, book="DraftKings")
    assert best_price([o(3.0, True), dk(2.75)])["book"] == "DraftKings" and best_price([o(3.0, True), dk(2.95)])["price"] == 3.0
    assert best_price([o(3.0, True), o(2.6)])["price"] == 2.6 and best_price([dk(2.75)]) is None and best_price([dk(2.75)], False)["price"] == 2.75


def test_combo_price_is_what_a_house_pays(c, per):
    """Crear apuesta: la cuota aproximada sale de las cuotas de cada selección y no de la probabilidad de Pizarra."""
    if STATE.shares is None:
        pytest.skip("sin datos de jugadores")
    ms = [m for m in c.get("/api/matches", params=per).json()["items"] if m.get("p")]
    d = next(x for x in (c.get(f"/api/builder/{m['id']}").json() for m in ms) if x["data"]); b, mid = d["data"], d["match"]["id"]
    L = {k: i for i, k in enumerate(b["lines"])}
    for p in b["players"]:
        assert all(v > 1 for v, _ in p["px"]) and all(v * q <= 1.01 for v, q in ((p["px"][L[k]][0], p["p"][L[k]]) for k in ("FC0.5", "FR0.5", "TI0.5", "GO0.5", "TP0.5")) if v < 20)      # sin cuota publicada nunca se promete valor
    ps = [p for p in b["players"] if p["grp"] > 1][:3]; legs = [{"match_id": mid, "market": f"J{p['id']}.FC0.5", "sel": "over"} for p in ps]
    r = c.post("/api/combos/evaluate", json={"legs": legs}).json(); es = [x["est"] for x in r["legs"]]
    assert r["odds"] is None and max(es) <= r["est"] + 0.01 and r["est"] <= np.prod(es) + 0.01 and r["est"] < r["fair"] and r["ev_est"] == pytest.approx(r["prob"] * r["est"] - 1, abs=0.01)


def test_many_options_and_long_combos(c, per):
    """Cada partido ofrece varias opciones y se pueden combinar doce del mismo partido sin que la probabilidad se quede en cero."""
    d = c.get("/api/singles", params=per).json()["categories"]
    for cat in ("conservadora", "equilibrada", "riesgo"):
        for x in d[cat]:
            ks = [(y["market"], y["sel"]) for y in [x, *x["more"]]]
            assert len(set(ks)) == len(ks) and all(y["est"] > 1 for y in x["more"])
    assert any(len(x["more"]) >= 5 for x in d["riesgo"]) and any(len(x["players"]) >= 4 for x in d["equilibrada"])
    if STATE.shares is None:
        pytest.skip("sin datos de jugadores")
    ms = [m for m in c.get("/api/matches", params=per).json()["items"] if m.get("p")]
    b = next(x for x in (c.get(f"/api/builder/{m['id']}").json() for m in ms) if x["data"]); ps = [p for p in b["data"]["players"] if p["grp"] > 0][:12]
    legs = [{"match_id": b["match"]["id"], "market": f"J{p['id']}.FC0.5", "sel": "over"} for p in ps]
    r = c.post("/api/combos/evaluate", json={"legs": legs}).json(); naive = np.prod([x["prob"] for x in r["legs"]])
    assert 0 < r["prob"] == pytest.approx(naive, rel=0.6) and max(x["est"] for x in r["legs"]) < r["est"] < r["fair"]
    bad = [{"match_id": b["match"]["id"], "market": "OU1.5", "sel": "under"}, {"match_id": b["match"]["id"], "market": "OU2.5", "sel": "over"}]
    assert c.post("/api/combos/evaluate", json={"legs": bad}).json()["prob"] == 0
    assert c.post("/api/combos", json={**per, "mode": "muyalta"}).status_code == 200

"""Configuración general: rutas, competiciones y operadores."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("PIZARRA_DATA", ROOT / "data"))
DATA.mkdir(parents=True, exist_ok=True)
(DATA / "raw").mkdir(exist_ok=True)
DIST = ROOT / "frontend" / "dist"


def database_url() -> str:
    url = os.environ.get("DATABASE_URL") or f"sqlite:///{DATA / 'pizarra.db'}"
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg://" + url[len(old):]
    return url


# code, nombre, país, bandera, slug ESPN, nivel, código CSV de football-data.co.uk, clave The Odds API, id API-Football
_L = [
    ("SP1", "LaLiga", "España", "🇪🇸", "esp.1", 1, "SP1", "soccer_spain_la_liga", 140),
    ("SP2", "LaLiga Hypermotion", "España", "🇪🇸", "esp.2", 2, "SP2", "soccer_spain_segunda_division", 141),
    ("E0", "Premier League", "Inglaterra", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "eng.1", 1, "E0", "soccer_epl", 39),
    ("E1", "Championship", "Inglaterra", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "eng.2", 2, "E1", "soccer_efl_champ", 40),
    ("E2", "League One", "Inglaterra", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "eng.3", 3, "E2", "soccer_england_league1", 41),
    ("E3", "League Two", "Inglaterra", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "eng.4", 4, "E3", "soccer_england_league2", 42),
    ("I1", "Serie A", "Italia", "🇮🇹", "ita.1", 1, "I1", "soccer_italy_serie_a", 135),
    ("I2", "Serie B", "Italia", "🇮🇹", "ita.2", 2, "I2", "soccer_italy_serie_b", 136),
    ("D1", "Bundesliga", "Alemania", "🇩🇪", "ger.1", 1, "D1", "soccer_germany_bundesliga", 78),
    ("D2", "2. Bundesliga", "Alemania", "🇩🇪", "ger.2", 2, "D2", "soccer_germany_bundesliga2", 79),
    ("F1", "Ligue 1", "Francia", "🇫🇷", "fra.1", 1, "F1", "soccer_france_ligue_one", 61),
    ("F2", "Ligue 2", "Francia", "🇫🇷", "fra.2", 2, "F2", "soccer_france_ligue_two", 62),
    ("P1", "Primeira Liga", "Portugal", "🇵🇹", "por.1", 1, "P1", "soccer_portugal_primeira_liga", 94),
    ("N1", "Eredivisie", "Países Bajos", "🇳🇱", "ned.1", 1, "N1", "soccer_netherlands_eredivisie", 88),
    ("B1", "Pro League", "Bélgica", "🇧🇪", "bel.1", 1, "B1", "soccer_belgium_first_div", 144),
    ("T1", "Süper Lig", "Turquía", "🇹🇷", "tur.1", 1, "T1", "soccer_turkey_super_league", 203),
    ("G1", "Super League", "Grecia", "🇬🇷", "gre.1", 1, "G1", "soccer_greece_super_league", 197),
    ("SC0", "Premiership", "Escocia", "🏴󠁧󠁢󠁳󠁣󠁴󠁿", "sco.1", 1, "SC0", "soccer_spl", 179),
    ("SC1", "Championship escocesa", "Escocia", "🏴󠁧󠁢󠁳󠁣󠁴󠁿", "sco.2", 2, "SC1", None, 180),
    ("UCL", "Champions League", "Europa", "🇪🇺", "uefa.champions", 1, None, "soccer_uefa_champs_league", 2),
    ("UEL", "Europa League", "Europa", "🇪🇺", "uefa.europa", 1, None, "soccer_uefa_europa_league", 3),
    ("UECL", "Conference League", "Europa", "🇪🇺", "uefa.europa.conf", 1, None, "soccer_uefa_europa_conference_league", 848),
    ("CDR", "Copa del Rey", "España", "🇪🇸", "esp.copa_del_rey", 1, None, "soccer_spain_copa_del_rey", 143),
    ("FAC", "FA Cup", "Inglaterra", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "eng.fa", 1, None, "soccer_fa_cup", 45),
    ("EFL", "EFL Cup", "Inglaterra", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "eng.league_cup", 1, None, "soccer_england_efl_cup", 48),
    ("DFB", "DFB-Pokal", "Alemania", "🇩🇪", "ger.dfb_pokal", 1, None, "soccer_germany_dfb_pokal", 81),
    ("CIT", "Coppa Italia", "Italia", "🇮🇹", "ita.coppa_italia", 1, None, "soccer_italy_coppa_italia", 137),
    ("CDF", "Coupe de France", "Francia", "🇫🇷", "fra.coupe_de_france", 1, None, "soccer_france_coupe_de_france", 66),
]
_K = ("code", "name", "country", "flag", "espn", "tier", "fd", "oddsapi", "apif")
COMPS = {r[0]: dict(zip(_K, r)) for r in _L}
LEAGUES = [c for c, v in COMPS.items() if v["fd"]]
CUPS = [c for c, v in COMPS.items() if not v["fd"]]
for _c, _v in COMPS.items():
    _v["is_league"] = bool(_v["fd"])

# Temporadas usadas para entrenar (código football-data.co.uk)
FIRST_SEASON = 2022

# Prefijos de columnas de football-data.co.uk -> operador.
# es=True: operador con licencia de juego en España según su oferta .es
BOOKS = {
    "B365": {"name": "Bet365", "es": True},
    "BW": {"name": "bwin", "es": True},
    "BFD": {"name": "Betfred", "es": False},
    "BV": {"name": "BetVictor", "es": False},
    "PP": {"name": "Paddy Power", "es": False},
    "SKB": {"name": "Sky Bet", "es": False},
}
BOOKS_ES = {"Bet365", "bwin", "William Hill", "Betfair", "Betsson", "888sport", "Betway", "Codere", "Sportium", "Marca Apuestas", "Winamax"}

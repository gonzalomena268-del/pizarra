"""python -m futbol.ingest [--full]"""
from __future__ import annotations

import sys
from datetime import datetime, timezone

from .config import CUPS
from .db import init_db
from .sources import espn, footballdata

if __name__ == "__main__":
    init_db()
    full = "--full" in sys.argv
    print(footballdata.ingest_all(refresh_only=not full))
    print(footballdata.ingest_fixtures())
    print(espn.sync_season())
    if full:
        y = footballdata.current_season() - 3
        print(espn.sync_season(CUPS, back=datetime(y, 7, 1, tzinfo=timezone.utc)))
    print(footballdata.ingest_fixtures())

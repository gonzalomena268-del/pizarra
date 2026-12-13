"""Las pruebas trabajan sobre una copia temporal de los datos: nunca tocan la base real."""
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
tmp = Path(tempfile.mkdtemp(prefix="pizarra-test-"))
src = Path(os.environ.get("PIZARRA_ORIGEN", ROOT / "data"))
if not os.environ.get("DATABASE_URL") and (src / "pizarra.db").exists():
    a, b = sqlite3.connect(src / "pizarra.db"), sqlite3.connect(tmp / "pizarra.db")
    a.backup(b)
    for t in ("bet_results", "bets", "notifications", "sessions"):
        b.execute(f"DELETE FROM {t}")
    b.execute("DELETE FROM odds WHERE user_id IS NOT NULL"); b.execute("DELETE FROM users"); b.execute("DELETE FROM kv WHERE key LIKE 'key:%' OR key='signup_open'")
    b.commit(); a.close(); b.close()
if (src / "model.joblib").exists():
    shutil.copy(src / "model.joblib", tmp)
os.environ["PIZARRA_DATA"] = str(tmp)
os.environ["PIZARRA_NO_JOBS"] = "1"

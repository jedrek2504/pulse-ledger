from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "blood_pressure_journal.db"
XLSX_PATH = ROOT / "blood_pressure_journal.xlsx"
HOST = "127.0.0.1"
DEFAULT_PORT = 8765

from __future__ import annotations

import csv
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from io import StringIO
from typing import Any

from pulseledger.config import DB_PATH, LEGACY_DB_PATH, XLSX_PATH
from pulseledger.schemas import ReadingCreate


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with closing(connect()) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                measured_at TEXT NOT NULL UNIQUE,
                sys INTEGER NOT NULL,
                dia INTEGER NOT NULL,
                pulse INTEGER NOT NULL,
                afib INTEGER NOT NULL DEFAULT 0,
                arrhythmia INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                image_data TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.commit()


def bootstrap() -> None:
    if LEGACY_DB_PATH.exists() and not DB_PATH.exists():
        shutil.copy2(LEGACY_DB_PATH, DB_PATH)
    init_db()
    if XLSX_PATH.exists() and not get_meta("xlsx_imported"):
        from pulseledger.xlsx_importer import import_xlsx

        count = import_xlsx(XLSX_PATH)
        set_meta("xlsx_imported", f"{datetime.now().isoformat()} ({count} rows)")


def get_meta(key: str) -> str | None:
    with closing(connect()) as conn:
        row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row["value"])


def set_meta(key: str, value: str) -> None:
    with closing(connect()) as conn:
        conn.execute(
            """
            INSERT INTO app_meta(key, value) VALUES(?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )
        conn.commit()


def list_readings() -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM readings ORDER BY measured_at DESC, id DESC"
        ).fetchall()
        return [dict(row) for row in rows]


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {
            "count": 0,
            "avg_sys": None,
            "avg_dia": None,
            "avg_pulse": None,
            "afib": 0,
            "arrhythmia": 0,
            "max_sys": None,
            "max_dia": None,
            "max_pulse": None,
        }
    return {
        "count": len(rows),
        "avg_sys": round(sum(r["sys"] for r in rows) / len(rows), 1),
        "avg_dia": round(sum(r["dia"] for r in rows) / len(rows), 1),
        "avg_pulse": round(sum(r["pulse"] for r in rows) / len(rows), 1),
        "afib": sum(1 for r in rows if r["afib"]),
        "arrhythmia": sum(1 for r in rows if r["arrhythmia"]),
        "max_sys": max(r["sys"] for r in rows),
        "max_dia": max(r["dia"] for r in rows),
        "max_pulse": max(r["pulse"] for r in rows),
    }


def state(imported: int | None = None) -> dict[str, Any]:
    rows = list_readings()
    payload: dict[str, Any] = {"readings": rows, "metrics": metrics(rows)}
    if imported is not None:
        payload["imported"] = imported
    return payload


def create_reading(reading: ReadingCreate) -> dict[str, Any]:
    values = reading.model_dump()
    values["afib"] = 1 if reading.afib else 0
    values["arrhythmia"] = 1 if reading.arrhythmia else 0
    with closing(connect()) as conn:
        conn.execute(
            """
            INSERT INTO readings
                (measured_at, sys, dia, pulse, afib, arrhythmia, notes, image_data)
            VALUES
                (:measured_at, :sys, :dia, :pulse, :afib, :arrhythmia, :notes, :image_data)
            """,
            values,
        )
        conn.commit()
    return state()


def update_reading(reading_id: int, reading: ReadingCreate) -> dict[str, Any]:
    values = reading.model_dump()
    values["id"] = reading_id
    values["afib"] = 1 if reading.afib else 0
    values["arrhythmia"] = 1 if reading.arrhythmia else 0
    with closing(connect()) as conn:
        existing = conn.execute("SELECT id FROM readings WHERE id = ?", (reading_id,)).fetchone()
        if existing is None:
            raise LookupError("Reading not found")
        conn.execute(
            """
            UPDATE readings
            SET measured_at = :measured_at,
                sys = :sys,
                dia = :dia,
                pulse = :pulse,
                afib = :afib,
                arrhythmia = :arrhythmia,
                notes = :notes,
                image_data = :image_data,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = :id
            """,
            values,
        )
        conn.commit()
    return state()


def delete_reading(reading_id: int) -> dict[str, Any]:
    with closing(connect()) as conn:
        conn.execute("DELETE FROM readings WHERE id = ?", (reading_id,))
        conn.commit()
    return state()


def insert_import_rows(rows: list[tuple[Any, ...]]) -> int:
    with closing(connect()) as conn:
        before = conn.total_changes
        conn.executemany(
            """
            INSERT OR IGNORE INTO readings
                (measured_at, sys, dia, pulse, afib, arrhythmia, notes, image_data)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [row if len(row) == 8 else (*row, None) for row in rows],
        )
        conn.commit()
        return conn.total_changes - before


def human_dt(value: str) -> str:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M").strftime("%Y-%m-%d %H:%M")


def csv_export() -> bytes:
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(["date_time", "sys", "dia", "pulse", "afib", "arrhythmia", "notes", "has_photo"])
    for reading in reversed(list_readings()):
        writer.writerow(
            [
                human_dt(reading["measured_at"]),
                reading["sys"],
                reading["dia"],
                reading["pulse"],
                "yes" if reading["afib"] else "no",
                "yes" if reading["arrhythmia"] else "no",
                reading["notes"],
                "yes" if reading["image_data"] else "no",
            ]
        )
    return out.getvalue().encode("utf-8")

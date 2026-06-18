from __future__ import annotations

from datetime import datetime

from fastapi.templating import Jinja2Templates

from bp_journal.config import ROOT
from bp_journal.repository import human_dt, list_readings, metrics


templates = Jinja2Templates(directory=ROOT / "bp_journal" / "templates")


def report_context() -> dict[str, object]:
    readings = list(reversed(list_readings()))
    flagged = [
        reading
        for reading in readings
        if reading["afib"] or reading["arrhythmia"] or reading["sys"] >= 140 or reading["dia"] >= 90
    ]
    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "metrics": metrics(readings),
        "readings": readings,
        "flagged": flagged,
        "human_dt": human_dt,
    }

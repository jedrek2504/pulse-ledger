from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

from pulseledger.repository import insert_import_rows, list_readings, metrics


HEADERS = [
    "measured_at",
    "sys",
    "dia",
    "pulse",
    "afib",
    "arrhythmia",
    "notes",
    "has_photo",
    "image_data",
]


def snapshot_filename() -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    return f"pulseledger_snapshot_{stamp}.xlsx"


def export_snapshot() -> bytes:
    readings = list(reversed(list_readings()))
    workbook = Workbook()
    journal = workbook.active
    journal.title = "Readings"
    journal.append(HEADERS)

    for reading in readings:
        journal.append(
            [
                reading["measured_at"],
                reading["sys"],
                reading["dia"],
                reading["pulse"],
                "yes" if reading["afib"] else "no",
                "yes" if reading["arrhythmia"] else "no",
                reading["notes"],
                "yes" if reading["image_data"] else "no",
                reading["image_data"] or "",
            ]
        )

    _format_readings_sheet(journal)
    _add_summary_sheet(workbook, readings)
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def import_snapshot(path: Path) -> int:
    workbook = load_workbook(path, data_only=True)
    sheet = workbook["Readings"] if "Readings" in workbook.sheetnames else workbook.active
    header_cells = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
    header_map = {str(name).strip().lower(): index for index, name in enumerate(header_cells) if name}

    rows: list[tuple[Any, ...]] = []
    for row in sheet.iter_rows(min_row=2, values_only=True):
        measured_at = _cell(row, header_map, "measured_at")
        if not measured_at:
            continue
        rows.append(
            (
                _normalize_datetime(measured_at),
                int(_cell(row, header_map, "sys")),
                int(_cell(row, header_map, "dia")),
                int(_cell(row, header_map, "pulse")),
                _bool_flag(_cell(row, header_map, "afib")),
                _bool_flag(_cell(row, header_map, "arrhythmia")),
                _cell(row, header_map, "notes") or "",
                _cell(row, header_map, "image_data") or None,
            )
        )
    return insert_import_rows(rows)


def _cell(row: tuple[Any, ...], header_map: dict[str, int], key: str) -> Any:
    index = header_map.get(key)
    if index is None or index >= len(row):
        return None
    return row[index]


def _normalize_datetime(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M")
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%dT%H:%M")
        except ValueError:
            pass
    raise ValueError(f"Unsupported date/time value in snapshot: {text}")


def _bool_flag(value: Any) -> int:
    return 1 if str(value).strip().lower() in {"1", "true", "yes", "tak"} else 0


def _format_readings_sheet(sheet: Any) -> None:
    header_fill = PatternFill("solid", fgColor="E8F3F1")
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
    sheet.freeze_panes = "A2"
    widths = {
        "A": 20,
        "B": 10,
        "C": 10,
        "D": 10,
        "E": 12,
        "F": 14,
        "G": 36,
        "H": 12,
        "I": 18,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    if sheet.max_row > 1:
        ref = f"A1:I{sheet.max_row}"
        table = Table(displayName="PulseLedgerReadings", ref=ref)
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        sheet.add_table(table)


def _add_summary_sheet(workbook: Workbook, readings: list[dict[str, Any]]) -> None:
    sheet = workbook.create_sheet("Summary")
    summary = metrics(readings)
    sheet.append(["PulseLedger snapshot"])
    sheet.append(["Generated at", datetime.now().strftime("%Y-%m-%d %H:%M")])
    sheet.append(["Readings", summary["count"]])
    sheet.append(["Average SYS", summary["avg_sys"]])
    sheet.append(["Average DIA", summary["avg_dia"]])
    sheet.append(["Average pulse", summary["avg_pulse"]])
    sheet.append(["AFib flags", summary["afib"]])
    sheet.append(["Arrhythmia flags", summary["arrhythmia"]])
    sheet["A1"].font = Font(bold=True, size=14)
    sheet.column_dimensions["A"].width = 22
    sheet.column_dimensions["B"].width = 20

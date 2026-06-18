from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from pulseledger.repository import insert_import_rows


def import_xlsx(path: Path) -> int:
    try:
        rows = _read_with_openpyxl(path)
    except ImportError:
        rows = _read_with_xml(path)
    return insert_import_rows(rows)


def _excel_datetime(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M")
    if isinstance(value, (int, float)):
        dt = datetime(1899, 12, 30) + timedelta(days=float(value))
        return dt.strftime("%Y-%m-%dT%H:%M")
    return datetime.strptime(str(value), "%Y-%m-%d %H:%M").strftime("%Y-%m-%dT%H:%M")


def _bool_flag(value: Any) -> int:
    return 1 if str(value).strip().upper() == "TAK" else 0


def _read_with_openpyxl(path: Path) -> list[tuple[Any, ...]]:
    import openpyxl

    workbook = openpyxl.load_workbook(path, data_only=True)
    sheet = workbook["Dziennik"] if "Dziennik" in workbook.sheetnames else workbook.worksheets[0]
    rows: list[tuple[Any, ...]] = []
    for row in sheet.iter_rows(min_row=5, values_only=True):
        if not row or not row[0]:
            continue
        rows.append(
            (
                _excel_datetime(row[0]),
                int(row[1]),
                int(row[2]),
                int(row[3]),
                _bool_flag(row[4]),
                _bool_flag(row[5]),
                row[6] or "",
            )
        )
    return rows


def _read_with_xml(path: Path) -> list[tuple[Any, ...]]:
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

    def gettext(el: ET.Element | None) -> str:
        return "" if el is None else "".join(el.itertext())

    def colnum(ref: str) -> int:
        n = 0
        for ch in "".join(c for c in ref if c.isalpha()):
            n = n * 26 + ord(ch.upper()) - 64
        return n

    with ZipFile(path) as zipped:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zipped.namelist():
            root = ET.fromstring(zipped.read("xl/sharedStrings.xml"))
            shared = [gettext(si) for si in root.findall("m:si", ns)]

        sheet = ET.fromstring(zipped.read("xl/worksheets/sheet1.xml"))
        rows: list[tuple[Any, ...]] = []
        for row in sheet.findall("m:sheetData/m:row", ns):
            if int(row.attrib.get("r", "0")) < 5:
                continue
            values: dict[int, str] = {}
            for cell in row.findall("m:c", ns):
                v = cell.find("m:v", ns)
                if v is None:
                    continue
                raw = gettext(v)
                if cell.attrib.get("t") == "s" and raw.isdigit():
                    raw = shared[int(raw)]
                values[colnum(cell.attrib.get("r", ""))] = raw
            if not values.get(1):
                continue
            rows.append(
                (
                    _excel_datetime(float(values[1])),
                    int(float(values.get(2, 0))),
                    int(float(values.get(3, 0))),
                    int(float(values.get(4, 0))),
                    _bool_flag(values.get(5)),
                    _bool_flag(values.get(6)),
                    values.get(7, ""),
                )
            )
    return rows

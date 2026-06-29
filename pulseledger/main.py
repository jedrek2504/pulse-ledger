from __future__ import annotations

import os
import sqlite3
import threading
import webbrowser
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from pulseledger.config import DEFAULT_PORT, HOST, ROOT, XLSX_PATH
from pulseledger.excel_snapshots import export_snapshot, import_snapshot, snapshot_filename
from pulseledger.photo_detector import analyze_photo, photo_review_draft
from pulseledger.repository import bootstrap, create_reading, csv_export, delete_reading, set_meta, state, update_reading
from pulseledger.reports import report_context, templates
from pulseledger.schemas import ReadingCreate
from pulseledger.xlsx_importer import import_xlsx


def choose_port(start: int) -> int:
    import socket

    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((HOST, port))
            except OSError:
                continue
            return port
    raise RuntimeError("No free local port found")


def create_app() -> FastAPI:
    bootstrap()
    app = FastAPI(title="PulseLedger")
    static_dir = ROOT / "pulseledger" / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse("index.html", {"request": request})

    @app.get("/favicon.ico")
    def favicon() -> Response:
        return Response(status_code=204)

    @app.get("/api/state")
    def api_state() -> dict[str, object]:
        return state()

    @app.post("/api/readings")
    def api_create_reading(reading: ReadingCreate) -> dict[str, object]:
        try:
            return create_reading(reading)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="A reading already exists for that date/time.") from exc

    @app.put("/api/readings/{reading_id}")
    def api_update_reading(reading_id: int, reading: ReadingCreate) -> dict[str, object]:
        try:
            return update_reading(reading_id, reading)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="Reading not found.") from exc
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="A reading already exists for that date/time.") from exc

    @app.delete("/api/readings/{reading_id}")
    def api_delete_reading(reading_id: int) -> dict[str, object]:
        return delete_reading(reading_id)

    @app.post("/api/import-xlsx")
    def api_import_xlsx() -> dict[str, object]:
        if not XLSX_PATH.exists():
            raise HTTPException(status_code=404, detail="blood_pressure_journal.xlsx was not found.")
        imported = import_xlsx(XLSX_PATH)
        set_meta("xlsx_imported", f"manual import ({imported} rows)")
        return state(imported=imported)

    @app.post("/api/import-snapshot")
    async def api_import_snapshot(file: UploadFile = File(...)) -> dict[str, object]:
        if not file.filename or not file.filename.lower().endswith(".xlsx"):
            raise HTTPException(status_code=400, detail="Choose a .xlsx PulseLedger snapshot.")
        upload_dir = ROOT / ".pulseledger_uploads"
        upload_dir.mkdir(exist_ok=True)
        temp_path = upload_dir / f"restore_{os.getpid()}_{file.filename}"
        try:
            temp_path.write_bytes(await file.read())
            imported = import_snapshot(temp_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            temp_path.unlink(missing_ok=True)
        return state(imported=imported)

    @app.post("/api/extract-photos")
    async def api_extract_photos(
        date: str = Form(...),
        files: list[UploadFile] = File(...),
    ) -> dict[str, object]:
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Choose a date for the photo readings.") from exc
        if not files:
            raise HTTPException(status_code=400, detail="Choose at least one device photo.")
        items = []
        for file in files:
            filename = file.filename or "photo"
            if not file.content_type or not file.content_type.startswith("image/"):
                raise HTTPException(status_code=400, detail=f"{filename} is not an image.")
            content = await file.read()
            if not content:
                raise HTTPException(status_code=400, detail=f"{filename} is empty.")
            try:
                items.append(analyze_photo(content, filename, date, file.content_type))
            except Exception:
                items.append(
                    photo_review_draft(
                        content,
                        filename,
                        date,
                        file.content_type,
                        "Could not analyze automatically. Fill in the values manually.",
                    )
                )
        return {"items": items}

    @app.get("/report", response_class=HTMLResponse)
    def report(request: Request) -> HTMLResponse:
        context = {"request": request, **report_context()}
        return templates.TemplateResponse("report.html", context)

    @app.get("/export.csv")
    def export_csv() -> StreamingResponse:
        return StreamingResponse(
            iter([csv_export()]),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="pulseledger_readings.csv"'},
        )

    @app.get("/export.xlsx")
    def export_xlsx() -> StreamingResponse:
        return StreamingResponse(
            iter([export_snapshot()]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{snapshot_filename()}"'},
        )

    return app


app = create_app()


def run() -> int:
    port_value = os.environ.get("PULSELEDGER_PORT") or os.environ.get("BP_JOURNAL_PORT")
    port = int(port_value) if port_value else choose_port(DEFAULT_PORT)
    url = f"http://{HOST}:{port}/"
    print(f"PulseLedger running at {url}")
    print(f"Project: {Path.cwd()}")
    print("Press Ctrl+C to stop.")
    no_browser = os.environ.get("PULSELEDGER_NO_BROWSER") or os.environ.get("BP_JOURNAL_NO_BROWSER")
    if no_browser != "1":
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(
        "pulseledger.main:app",
        host=HOST,
        port=port,
        reload=False,
        access_log=(os.environ.get("PULSELEDGER_ACCESS_LOG") or os.environ.get("BP_JOURNAL_ACCESS_LOG")) == "1",
        log_level=os.environ.get("PULSELEDGER_LOG_LEVEL") or os.environ.get("BP_JOURNAL_LOG_LEVEL", "warning"),
    )
    return 0

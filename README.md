# PulseLedger

Local FastAPI app for managing blood pressure, pulse, AFib and arrhythmia records.

## Run

```bash
./scripts/dev.sh
```

The script creates `.venv`, installs dependencies from `requirements.txt`, then
starts the app. The app usually runs at:

```text
http://127.0.0.1:8765/
```

You can also run it manually:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python app.py
```

## Project Layout

```text
app.py                    # small launcher
bp_journal/
  main.py                 # FastAPI routes and startup
  repository.py           # SQLite reads/writes and metrics
  schemas.py              # Pydantic request validation
  xlsx_importer.py        # Excel import
  reports.py              # report context
  templates/              # HTML templates
  static/                 # CSS and JavaScript
requirements.txt
scripts/dev.sh
```

## Features

- Add and delete readings.
- Track SYS, DIA, pulse, AFib, arrhythmia and notes.
- Paste, drag/drop, or upload a photo of the blood pressure device.
- View metrics and a simple trend chart.
- Generate a printable cardiologist report at `/report`.
- Export records as CSV at `/export.csv`.

The app creates `blood_pressure_journal.db` locally. On first run it imports rows
from `blood_pressure_journal.xlsx` if that workbook is present. The workbook is
not modified.

Local health data files are ignored by Git:

- `blood_pressure_journal.db`
- `blood_pressure_journal.xlsx`

## Version Control

This repository is ready for GitHub once remote access is available again.

```bash
git remote add origin git@github.com:<your-user>/pulseledger.git
git branch -M main
git push -u origin main
```

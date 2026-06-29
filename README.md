# PulseLedger

Local FastAPI app for managing blood pressure, pulse, AFib and arrhythmia records.

## Run

```bash
./scripts/dev.sh
```

The script creates `.venv`, installs dependencies from `requirements.txt`, then
starts the app and prints the URL to open in your browser. The app usually runs at:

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
pulseledger/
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
- Paste, drag/drop, or upload a single photo with a manual reading.
- Bulk-import device photos by selecting a date, extracting time/SYS/DIA/pulse
  and AFib/arrhythmia flags, then approving each draft reading.
- View metrics and a simple trend chart.
- Generate a printable cardiologist report at `/report`.
- Export a restorable Excel snapshot at `/export.xlsx`.
- Restore/merge records from an Excel snapshot in the app.
- Export records as CSV at `/export.csv`.

## Data Storage

SQLite is the source of truth. The app stores records in `pulseledger.db`.
If an older `blood_pressure_journal.db` exists and `pulseledger.db` does not,
PulseLedger copies it to `pulseledger.db` so existing local data remains visible
under the new app name.

Excel is used for snapshots and migration:

- Use **Excel snapshot** to download a restorable `.xlsx` backup.
- Use **Restore snapshot** to import records from a snapshot if the app database
  ever needs to be rebuilt.
- Use **Import legacy workbook** only to import the original
  `blood_pressure_journal.xlsx` file.

Imports merge records by date/time and skip duplicates. The original workbook is
not modified.

Local health data files are ignored by Git:

- `blood_pressure_journal.db`
- `pulseledger.db`
- `blood_pressure_journal.xlsx`

## Version Control

This repository is ready for GitHub once remote access is available again.

```bash
git remote add origin git@github.com:<your-user>/pulseledger.git
git branch -M main
git push -u origin main
```

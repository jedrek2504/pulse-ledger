#!/usr/bin/env bash
set -euo pipefail

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

. .venv/bin/activate
python -m pip install -r requirements.txt
export PULSELEDGER_NO_BROWSER="${PULSELEDGER_NO_BROWSER:-1}"
python app.py

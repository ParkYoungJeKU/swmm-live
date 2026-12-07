#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if ! command -v python3.12 >/dev/null; then
    echo "Install Python 3.12 first: brew install python@3.12" >&2
    exit 1
fi
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python check_environment.py
echo "Ready: .venv/bin/python server.py example.inp"

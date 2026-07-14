#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install --upgrade pip
backend/.venv/bin/python -m pip install -r backend/requirements.txt
printf '%s\n' "Setup complete. Run ./run.sh"

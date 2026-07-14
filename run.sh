#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ ! -x backend/.venv/bin/python ]; then
  ./setup.sh
fi
exec backend/.venv/bin/python -m backend.launcher

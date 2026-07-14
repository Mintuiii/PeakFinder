#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
cd frontend
npm ci
npm run build
cd ..
python3 -m venv backend/.venv-build
backend/.venv-build/bin/python -m pip install --upgrade pip
backend/.venv-build/bin/python -m pip install -r backend/requirements-build.txt
backend/.venv-build/bin/python -m PyInstaller --noconfirm --clean peak_finder.spec
printf '%s\n' "Build complete in dist/"

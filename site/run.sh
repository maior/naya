#!/bin/bash
# The site on this computer: http://127.0.0.1:9038 (page) and http://127.0.0.1:9037 (API). Ctrl+C ends both.
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/uvicorn ] || { python3 -m venv .venv && .venv/bin/pip install -q -r api/requirements.txt; }
[ -d web/node_modules ] || (cd web && npm install)
python3 try/make.py  # the page /try: once it fetches Python for the browser, 12 MB
trap 'kill 0' EXIT
.venv/bin/uvicorn main:app --app-dir api --host 127.0.0.1 --port 9037 &
if [ "$1" = dev ]; then (cd web && npm run dev) & else (cd web && npm run build && npm start) & fi
wait

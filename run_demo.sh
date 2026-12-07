#!/usr/bin/env bash
# Starts GuideLens (API + web UI) at http://localhost:8000 . Ctrl+C stops it.
set -e
cd "$(dirname "$0")"
source venv/bin/activate
if lsof -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port 8000 is already in use. Stop the old server first:  kill \$(lsof -tiTCP:8000 -sTCP:LISTEN)"; exit 1
fi
(sleep 8; open http://localhost:8000 2>/dev/null || true) &
cd backend && exec uvicorn main:app --port 8000

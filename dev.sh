#!/usr/bin/env bash
# Runs Predictara: backend on port 8000, frontend on port 3000. Ctrl+C stops both.
#
#   ./dev.sh          use the database in PREDICTARA-BACKEND/.env (your live Supabase)
#   ./dev.sh local    use a local demo database with demo accounts (safe for testing)
#   ./dev.sh stop     stop a Predictara that is already running
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
MODE="${1:-live}"

pids_on() { lsof -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null || true; }

if [ "$MODE" = "stop" ]; then
  for port in 8000 3000; do
    p=$(pids_on $port)
    if [ -n "$p" ]; then kill $p && echo "Stopped whatever was running on port $port."; else echo "Nothing running on port $port."; fi
  done
  exit 0
fi

if [ "$MODE" != "live" ] && [ "$MODE" != "local" ]; then
  echo "Usage: ./dev.sh [local|stop]"; exit 1
fi

for port in 8000 3000; do
  if [ -n "$(pids_on $port)" ]; then
    echo "Port $port is already in use (Predictara may already be running)."
    echo "Open http://localhost:3000, or run './dev.sh stop' first and try again."
    exit 1
  fi
done

# First-time setup
if [ ! -d "$ROOT/PREDICTARA-BACKEND/.venv" ]; then
  echo "Setting up the backend (first run only)..."
  python3 -m venv "$ROOT/PREDICTARA-BACKEND/.venv"
  "$ROOT/PREDICTARA-BACKEND/.venv/bin/pip" install -q -r "$ROOT/PREDICTARA-BACKEND/requirements.txt"
fi
if [ ! -d "$ROOT/PREDICTARA-FRONTEND/node_modules" ]; then
  echo "Setting up the frontend (first run only)..."
  (cd "$ROOT/PREDICTARA-FRONTEND" && npm install)
fi

if [ "$MODE" = "local" ]; then
  export DATABASE_URL="sqlite:///./predictara.db"
  export SEED_DEMO_DATA=true
  DB_LABEL="local demo database (PREDICTARA-BACKEND/predictara.db)"
else
  DB_LABEL="database from PREDICTARA-BACKEND/.env (live)"
fi

(cd "$ROOT/PREDICTARA-BACKEND" && .venv/bin/uvicorn app.main:app --reload --port 8000) &
BACK=$!
(cd "$ROOT/PREDICTARA-FRONTEND" && npm run dev) &
FRONT=$!
trap 'kill $BACK $FRONT 2>/dev/null; echo; echo "Predictara stopped."' EXIT INT TERM

sleep 3
echo
echo "  Predictara is starting with the $DB_LABEL"
echo "  App:      http://localhost:3000"
echo "  API docs: http://localhost:8000/docs"
echo "  Press Ctrl+C to stop."
echo
wait

#!/usr/bin/env bash
# Starts the API and the web app, and stops both with Ctrl+C.
#   ./scripts/dev.sh          start
#   ./scripts/dev.sh --demo   first create demo@example.com with a filled demo project
set -euo pipefail
cd "$(dirname "$0")/.."
server=backend/.venv/bin/agentops-server
[ -x "$server" ] && [ -d frontend/node_modules ] || { echo "Run ./scripts/setup.sh first."; exit 1; }
[ "${1:-}" = "--demo" ] && "$server" demo

pids=()
stop() { trap - EXIT INT TERM; kill "${pids[@]}" 2>/dev/null || true; wait 2>/dev/null || true; }
trap stop EXIT INT TERM
"$server" serve --port 8000 & pids+=($!)
(cd frontend && exec node node_modules/next/dist/bin/next dev -H 127.0.0.1 -p 3000) & pids+=($!)
echo "AgentOps: http://127.0.0.1:3000   API: http://127.0.0.1:8000/api/docs"
# Bash 3.2, which macOS ships, has no "wait -n". This notices when either one stops.
while kill -0 "${pids[0]}" 2>/dev/null && kill -0 "${pids[1]}" 2>/dev/null; do sleep 1; done

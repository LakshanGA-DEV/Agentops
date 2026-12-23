#!/usr/bin/env bash
# Installs everything for local development on macOS or Linux. Nothing is installed outside this folder.
set -euo pipefail
cd "$(dirname "$0")/.."

python=""
for name in python3.14 python3.13 python3.12 python3.11 python3; do
  if command -v "$name" >/dev/null && "$name" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then python="$name"; break; fi
done
[ -n "$python" ] || { echo "Python 3.11 or newer is needed. On a Mac: brew install python@3.12"; exit 1; }
command -v node >/dev/null && node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit(a > 20 || (a === 20 && b >= 9) ? 0 : 1)' \
  || { echo "Node.js 20.9 or newer is needed. On a Mac: brew install node"; exit 1; }

echo "Backend ($("$python" --version))"
if command -v uv >/dev/null; then
  (cd backend && uv sync --all-extras --python "$python")
  uv pip install --quiet --python backend/.venv/bin/python -e ./sdk/python
else
  "$python" -m venv backend/.venv
  backend/.venv/bin/python -m pip install --quiet --upgrade pip
  backend/.venv/bin/python -m pip install --quiet -r backend/requirements-dev.txt
  backend/.venv/bin/python -m pip install --quiet --no-deps -e ./backend -e ./sdk/python
fi
echo "Web app (Node $(node --version))"
(cd frontend && npm ci)
echo
echo "Ready. Start it with: ./scripts/dev.sh"

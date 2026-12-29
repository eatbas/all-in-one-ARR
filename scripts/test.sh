#!/usr/bin/env bash
#
# Run the backend and the frontend test suite at the same time. They share no
# files, ports or databases. The script waits for both, prints both results and
# fails if either suite fails.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# shellcheck source=scripts/python_venv.sh
source "$ROOT_DIR/scripts/python_venv.sh"
locate_project_venv_python "$ROOT_DIR"
if [[ -z "$VENV_PY" || ! -d frontend/node_modules ]]; then
  echo "Error: dependencies are missing; run 'bash scripts/check.sh' once first." >&2
  exit 1
fi

# The backend writes to a log, so that the two outputs do not mix.
backend_log="$(mktemp)"
(cd backend && exec "$VENV_PY" -m pytest) >"$backend_log" 2>&1 &
backend_pid=$!
trap 'kill "$backend_pid" 2>/dev/null || true; rm -f "$backend_log"' EXIT
# A test runner may catch Ctrl-C and exit normally; stop this script as well.
trap 'exit 130' INT

echo "==> Frontend tests (the backend tests run in the background)"
frontend_status=0
(cd frontend && npm test) || frontend_status=$?

echo "==> Backend tests"
backend_status=0
wait "$backend_pid" || backend_status=$?
trap 'rm -f "$backend_log"' EXIT
cat "$backend_log"

if ((backend_status != 0 || frontend_status != 0)); then
  echo "Tests failed: backend exit ${backend_status}, frontend exit ${frontend_status}." >&2
  exit 1
fi

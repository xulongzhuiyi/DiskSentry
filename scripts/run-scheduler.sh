#!/bin/zsh
set -euo pipefail

ROOT="/Users/xulong/Work/Website/DiskSentry"
cd "$ROOT"
mkdir -p backend/data/logs
exec "$ROOT/.venv/bin/python" "$ROOT/backend/manage.py" run_due_scans "$@"

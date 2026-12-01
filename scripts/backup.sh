#!/bin/zsh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

exec "$ROOT/.venv/bin/python" "$ROOT/scripts/backup.py" --source backend/data --output backups/backend --keep-days 14

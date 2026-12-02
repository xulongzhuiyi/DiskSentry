#!/bin/zsh
set -euo pipefail

ROOT="/Users/xulong/Work/Website/DiskSentry"
cd "$ROOT"
mkdir -p backend/data/logs

# AI Key 不落盘到仓库：运行时从本机凭据文件读取，失败则跳过 AI 功能。
if [[ -f "$HOME/Work/Credentials/accounts.yaml" ]]; then
  KEY="$(/usr/bin/python3 - <<'PY' 2>/dev/null || true
import yaml
try:
    data = yaml.safe_load(open('/Users/xulong/Work/Credentials/accounts.yaml', encoding='utf-8'))
    print(((data or {}).get('ai_service') or {}).get('api_key') or '')
except Exception:
    print('')
PY
)"
  if [[ -n "$KEY" ]]; then
    export MIMO_API_KEY="$KEY"
  fi
fi

exec "$ROOT/.venv/bin/python" "$ROOT/backend/manage.py" runserver 127.0.0.1:8770 --noreload

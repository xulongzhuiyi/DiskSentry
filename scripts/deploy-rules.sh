#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
MANAGE="$ROOT/backend/manage.py"

rows="$("$PY" "$MANAGE" shell -v 0 -c "
from core.models import Server
for s in Server.objects.filter(enabled=True, is_local=False).order_by('pk'):
    print('|'.join([s.name, s.host, str(s.ssh_port), s.ssh_user, s.ssh_key_path, s.remote_python]))
")"

deployed=""
failed=0

while IFS='|' read -r name host port user key python; do
  [ -z "$host" ] && continue
  config_file="$ROOT/config/servers/$host.toml"
  if [ ! -f "$config_file" ]; then
    echo "缺少 $config_file，跳过 $name ($host)" >&2
    failed=$((failed + 1))
    continue
  fi
  echo "==> 下发规则 $name ($host)"
  ssh_opts=(-p "$port" -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30)
  if [ -n "$key" ]; then
    ssh_opts+=(-i "$key")
  fi
  if ! ssh "${ssh_opts[@]}" "$user@$host" \
    "mkdir -p /opt/disksentry/config && cat > /opt/disksentry/config/rules.toml" < "$config_file"; then
    echo "规则写入失败: $name ($host)" >&2
    failed=$((failed + 1))
    continue
  fi
  if ssh -n "${ssh_opts[@]}" "$user@$host" \
    "cd /opt/disksentry && PYTHONPATH=src '$python' -m disksentry --config config/rules.toml rules validate"; then
    echo "OK: $name ($host)"
    deployed="${deployed}${deployed:+,}$host"
  else
    echo "校验失败: $name ($host)" >&2
    failed=$((failed + 1))
  fi
done <<< "$rows"

if [ -n "$deployed" ]; then
  DEPLOYED_HOSTS="$deployed" "$PY" "$MANAGE" shell -v 0 -c "
import os
from core.models import Server
hosts = os.environ['DEPLOYED_HOSTS'].split(',')
servers = list(Server.objects.filter(enabled=True, is_local=False, host__in=hosts).order_by('pk'))
for server in servers:
    print(f'已更新规则: #{server.pk} {server.name} ({server.host})')
"
fi

if [ "$failed" -gt 0 ]; then
  echo "失败 $failed 台，请检查上方输出" >&2
  exit 1
fi

echo "全部完成；可在后台服务器详情页点击“生成 Dry-run 计划”查看新规则候选。"

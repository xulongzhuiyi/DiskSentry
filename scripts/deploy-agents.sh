#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
MANAGE="$ROOT/backend/manage.py"
TARBALL="$(mktemp /tmp/disksentry-agent.XXXXXX.tgz)"
trap 'rm -f "$TARBALL"' EXIT

build_payload() {
  local config_file="$1"
  local stage
  stage="$(mktemp -d /tmp/disksentry-stage.XXXXXX)"
  mkdir -p "$stage/src" "$stage/config"
  cp -R "$ROOT/src/disksentry" "$stage/src/disksentry"
  cp "$ROOT/pyproject.toml" "$stage/pyproject.toml"
  cp "$config_file" "$stage/config/rules.toml"
  COPYFILE_DISABLE=1 tar -czf "$TARBALL" \
    --exclude='__pycache__' \
    --exclude='*.egg-info' \
    -C "$stage" src config/rules.toml pyproject.toml
  rm -rf "$stage"
}

rows="$("$PY" "$MANAGE" shell -v 0 -c "
from core.models import Server
for s in Server.objects.filter(enabled=True, is_local=False).order_by('pk'):
    print('|'.join([s.name, s.host, str(s.ssh_port), s.ssh_user, s.ssh_key_path, s.remote_python]))
")"

deployed=""
failed=0

while IFS='|' read -r name host port user key python; do
  [ -z "$host" ] && continue
  echo "==> 部署 $name ($host)"
  config_file="$ROOT/config/servers/$host.toml"
  if [ ! -f "$config_file" ]; then
    config_file="$ROOT/config/rules.toml"
  fi
  build_payload "$config_file"
  ssh_opts=(-p "$port" -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30)
  if [ -n "$key" ]; then
    ssh_opts+=(-i "$key")
  fi
  if ! ssh "${ssh_opts[@]}" "$user@$host" \
    "mkdir -p /opt/disksentry/data /opt/disksentry/config && tar -xzf - -C /opt/disksentry" < "$TARBALL"; then
    echo "部署失败: $name ($host)" >&2
    failed=$((failed + 1))
    continue
  fi
  if ssh "${ssh_opts[@]}" "$user@$host" \
    "cd /opt/disksentry && PYTHONPATH=src '$python' -m disksentry --config config/rules.toml rules validate" < /dev/null; then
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
from django.utils import timezone
from core.models import ScanSchedule
hosts = os.environ['DEPLOYED_HOSTS'].split(',')
count = ScanSchedule.objects.filter(server__enabled=True, server__host__in=hosts).update(
    next_run_at=timezone.now()
)
print(f'已重置 {count} 个扫描计划，等待调度器执行')
"
fi

if [ "$failed" -gt 0 ]; then
  echo "失败 $failed 台，请检查上方输出" >&2
  exit 1
fi

echo "全部完成；调度器最多 5 分钟内执行扫描，也可以在后台点击“立即只读扫描”。"

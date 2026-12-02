#!/bin/zsh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="com.disksentry.admin"
SOURCE="$ROOT/deploy/$LABEL.plist"
TARGET="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

mkdir -p "$HOME/Library/LaunchAgents"
cp "$SOURCE" "$TARGET"

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$TARGET"
launchctl enable "$DOMAIN/$LABEL"
launchctl kickstart -k "$DOMAIN/$LABEL"

echo "已安装 $LABEL"
echo "plist: $TARGET"
echo "访问: http://127.0.0.1:8770/"
echo "状态: launchctl print $DOMAIN/$LABEL"
echo "日志: $ROOT/backend/data/logs/admin.out.log"

# 生产部署

> 适用于中央管理后台（Django），不是被监控服务器上的只读 agent。生产化配置已在代码中支持，但是否真正上线由部署环境决定。

## 1. 运行形态

```text
浏览器 / Claude Desktop
        |
  Nginx (HTTPS)
        |
  Gunicorn -> Django 后端 (127.0.0.1:8001)
        |
  SQLite 或 PostgreSQL
        |
  SSH -> 各服务器上的 disksentry agent（只读 CLI）
```

后台与 agent 分离：agent 只需要 Python 标准库；后台需要 `.venv` 中的 Django/Gunicorn 等依赖。

## 2. 依赖安装

```bash
cd /opt/disksentry
python3 -m venv .venv
.venv/bin/pip install -e ".[web,prod]"
```

`prod` 额外依赖：`gunicorn`、`psycopg[binary]`（仅 PostgreSQL 需要）。

## 3. 数据库

### 3.1 SQLite（默认，适合单机/小规模）

```bash
export DISKSENTRY_DB_ENGINE=sqlite
export DISKSENTRY_DB_PATH=/var/lib/disksentry/admin.sqlite3
.venv/bin/python backend/manage.py migrate
```

### 3.2 PostgreSQL

```sql
CREATE USER disksentry WITH PASSWORD '<strong-password>';
CREATE DATABASE disksentry OWNER disksentry;
```

```bash
export DISKSENTRY_DB_ENGINE=postgres
export DISKSENTRY_DB_NAME=disksentry
export DISKSENTRY_DB_USER=disksentry
export DISKSENTRY_DB_PASSWORD='<strong-password>'
export DISKSENTRY_DB_HOST=127.0.0.1
export DISKSENTRY_DB_PORT=5432
export DISKSENTRY_DB_CONN_MAX_AGE=60
.venv/bin/python backend/manage.py migrate
```

建议把环境变量写入 `/etc/disksentry.env`（权限 `0600`，属主为运行用户），由 systemd `EnvironmentFile` 加载；不要把口令写入代码、数据库或 Git。

## 4. Gunicorn

`deploy/gunicorn.conf.py` 默认监听 `127.0.0.1:8001`，3 个 worker，超时 600 秒（扫描可能较慢）。可用环境变量覆盖：

```bash
export DISKSENTRY_BIND=127.0.0.1:8001
export DISKSENTRY_WORKERS=3
export DISKSENTRY_THREADS=2
export DISKSENTRY_GUNICORN_TIMEOUT=600
```

手动验证：

```bash
cd /opt/disksentry/backend
../.venv/bin/gunicorn config.wsgi:application -c ../deploy/gunicorn.conf.py
```

systemd 示例见 `deploy/disksentry.service.example`。注意：

- `User=disksentry`，不要用 root。
- `ProtectHome=true` 会阻止读取 `/root/.ssh`；SSH 私钥应放在运行用户可读的位置（如 `/home/disksentry/.ssh/id_ed25519`，权限 `0600`）。
- 远程扫描需要该用户能免密 SSH 到被监控服务器。

## 5. Nginx 与 HTTPS

1. 先执行 `collectstatic`：

```bash
cd /opt/disksentry/backend
../.venv/bin/python manage.py collectstatic --noinput
```

2. 复制并修改 `deploy/nginx-disksentry.conf.example`：

```bash
sudo cp deploy/nginx-disksentry.conf.example /etc/nginx/sites-available/disksentry
sudo ln -s /etc/nginx/sites-available/disksentry /etc/nginx/sites-enabled/disksentry
sudo nginx -t && sudo systemctl reload nginx
```

3. 证书可用 Let's Encrypt/Certbot 或宝塔面板申请。示例中的证书路径按实际替换。

4. 在 `/etc/disksentry.env` 中启用 HTTPS 相关设置：

```bash
DJANGO_DEBUG=false
DJANGO_SECRET_KEY=<long-random-value>
DJANGO_ALLOWED_HOSTS=disksentry.example.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://disksentry.example.com
DJANGO_BEHIND_PROXY=true
DJANGO_SECURE_SSL_REDIRECT=true
DJANGO_SECURE_COOKIES=true
DJANGO_SECURE_HSTS_SECONDS=31536000
DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=true
DJANGO_SECURE_HSTS_PRELOAD=false
```

首次启用 HSTS 前确认域名与证书稳定；`PRELOAD` 只在确定长期使用 HTTPS 时打开。

## 6. 定时扫描

Linux systemd timer（每 5 分钟检查一次到期计划）：

```bash
sudo cp deploy/disksentry-scheduler.service.example /etc/systemd/system/disksentry-scheduler.service
sudo cp deploy/disksentry-scheduler.timer.example /etc/systemd/system/disksentry-scheduler.timer
sudo systemctl daemon-reload
sudo systemctl enable --now disksentry-scheduler.timer
systemctl list-timers disksentry-scheduler.timer
```

macOS 本地开发机使用 `scripts/install-scheduler.sh`（安装到 `~/Library/LaunchAgents`），或手动执行：

```bash
.venv/bin/python backend/manage.py run_due_scans --dry-run
```

`run_due_scans` 带文件锁，不会并发执行。远程扫描时请确保 SSH 超时（`DISKSENTRY_REMOTE_TIMEOUT`）大于扫描时间预算。

## 7. 备份

### 7.1 SQLite

```bash
./scripts/backup.sh
```

备份写入 `backups/backend/`，默认保留 14 天。生产环境建议加入 cron 或 launchd，并把备份复制到另一台机器/对象存储。

### 7.2 PostgreSQL

```bash
pg_dump --format=custom --file=/var/backups/disksentry-$(date +%F).dump disksentry
```

恢复：

```bash
pg_restore --clean --if-exists --dbname=disksentry /var/backups/disksentry-2026-12-02.dump
```

被监控服务器上的 `agent.db` 只是快照历史，可按需备份；后台数据库才包含服务器配置、告警和计划记录。

## 8. 上线检查清单

```bash
cd /opt/disksentry/backend
../.venv/bin/python manage.py check --deploy
../.venv/bin/python manage.py check
```

确认：

- `DJANGO_DEBUG=false`，`DJANGO_SECRET_KEY` 已设置且不是默认值。
- `DJANGO_ALLOWED_HOSTS` 只包含实际域名。
- `DISKSENTRY_API_TOKEN` 已设置；未设置时 Ninja API 全部拒绝。
- AI/Webhook/邮件凭据只从环境变量读取。
- SSH 私钥权限 `0600`，运行用户非 root。
- Nginx 只暴露 443（和 80 跳转），Gunicorn 只监听 127.0.0.1。
- 已执行 `collectstatic`，`/static/` 由 Nginx 提供。
- 已配置备份与恢复演练。
- 后台仍无删除执行器；所有清理计划都是 Dry-run。

## 9. 未包含

- 自动清理执行器。
- 容器化/Kubernetes。
- 多租户与细粒度 RBAC（当前依赖 Django Admin 权限）。
- 集中式日志/指标（可后续接入 Prometheus/Sentry）。

from __future__ import annotations

import os

bind = os.environ.get("DISKSENTRY_BIND", "127.0.0.1:8001")
workers = int(os.environ.get("DISKSENTRY_WORKERS", "3"))
threads = int(os.environ.get("DISKSENTRY_THREADS", "2"))
timeout = int(os.environ.get("DISKSENTRY_GUNICORN_TIMEOUT", "600"))
graceful_timeout = 30
keepalive = 5
accesslog = "-"
errorlog = "-"
capture_output = True
chdir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")

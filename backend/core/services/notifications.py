from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from ..models import Alert, NotificationSettings

logger = logging.getLogger("core")

SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2}


def _meets_min(severity: str, minimum: str) -> bool:
    return SEVERITY_RANK.get(severity, 0) >= SEVERITY_RANK.get(minimum, 1)


def notify_alert(alert: Alert) -> None:
    config = NotificationSettings.load()
    if not _meets_min(alert.severity, config.min_severity):
        return
    subject = f"[DiskSentry] {alert.get_severity_display()} {alert.kind} - {alert.server.name}"
    body = (
        f"服务器: {alert.server.name}\n"
        f"级别: {alert.severity}\n"
        f"类型: {alert.kind}\n"
        f"路径: {alert.path or '-'}\n"
        f"时间: {timezone.localtime(alert.created_at).isoformat(timespec='seconds')}\n\n"
        f"{alert.detail}\n\n"
        "本通知仅包含元数据。请登录 DiskSentry 管理后台查看详情。"
    )
    if config.email_enabled and config.recipient_list:
        try:
            send_mail(
                subject,
                body,
                settings.DEFAULT_FROM_EMAIL,
                config.recipient_list,
                fail_silently=False,
            )
        except Exception as exc:  # noqa: BLE001 - notification failure must not stop scans
            logger.warning(
                "email notification failed for alert %s: %s", alert.pk, type(exc).__name__
            )
    if config.webhook_enabled:
        import json
        import os
        import urllib.request

        url = os.environ.get(config.webhook_url_env, "").strip()
        if not url.startswith(("https://", "http://")):
            logger.warning("webhook URL is not configured or invalid; skipped")
            return
        payload = json.dumps(
            {
                "server": alert.server.name,
                "severity": alert.severity,
                "kind": alert.kind,
                "path": alert.path,
                "detail": alert.detail,
                "created_at": alert.created_at.isoformat(),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "DiskSentry/0.2"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - env-controlled endpoint
                response.read(1024)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "webhook notification failed for alert %s: %s", alert.pk, type(exc).__name__
            )

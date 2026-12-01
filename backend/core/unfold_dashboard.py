from __future__ import annotations

from .models import Alert, ScanJob, Server


def dashboard_callback(request, context):
    context.update(
        {
            "ds_server_count": Server.objects.count(),
            "ds_enabled_count": Server.objects.filter(enabled=True).count(),
            "ds_alert_count": Alert.objects.filter(acknowledged_at__isnull=True).count(),
            "ds_recent_jobs": ScanJob.objects.select_related("server").order_by("-created_at")[:5],
        }
    )
    return context

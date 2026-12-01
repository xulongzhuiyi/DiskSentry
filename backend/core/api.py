from __future__ import annotations

import secrets
from datetime import datetime

from django.conf import settings
from django.http import Http404
from django.shortcuts import get_object_or_404
from ninja import NinjaAPI, Schema
from ninja.security import APIKeyHeader

from .models import AISettings, Alert, NotificationSettings, ScanSnapshot, Server


class DiskSentryApiKey(APIKeyHeader):
    param_name = "X-API-Key"

    def authenticate(self, request, key):
        expected = settings.DISKSENTRY_API_TOKEN
        if not expected or not key:
            return None
        return key if secrets.compare_digest(str(key), str(expected)) else None


api = NinjaAPI(
    title="DiskSentry Admin API",
    version="0.2.0",
    description="只读管理 API。认证：X-API-Key（DISKSENTRY_API_TOKEN）。",
    auth=DiskSentryApiKey(),
)


class ServerOut(Schema):
    id: int
    name: str
    slug: str
    is_local: bool
    host: str
    ssh_port: int
    enabled: bool
    last_status: str
    last_scan_at: datetime | None = None
    active_alert_count: int


class SnapshotOut(Schema):
    id: int
    server_id: int
    server_name: str
    root: str
    status: str
    truncated: bool
    anomaly_count: int
    critical_count: int
    created_at: datetime
    payload: dict


class AlertOut(Schema):
    id: int
    server_id: int
    server_name: str
    severity: str
    kind: str
    path: str
    detail: str
    created_at: datetime
    is_active: bool


class StatusOut(Schema):
    api_token_configured: bool
    ai_enabled: bool
    ai_provider: str
    ai_model: str
    ai_key_configured: bool
    email_enabled: bool
    webhook_enabled: bool
    webhook_configured: bool


def _server_out(server: Server) -> dict:
    return {
        "id": server.pk,
        "name": server.name,
        "slug": server.slug,
        "is_local": server.is_local,
        "host": server.host,
        "ssh_port": server.ssh_port,
        "enabled": server.enabled,
        "last_status": server.last_status,
        "last_scan_at": server.last_scan_at,
        "active_alert_count": server.active_alert_count,
    }


def _snapshot_out(snapshot: ScanSnapshot) -> dict:
    return {
        "id": snapshot.pk,
        "server_id": snapshot.server_id,
        "server_name": snapshot.server.name,
        "root": snapshot.root,
        "status": snapshot.status,
        "truncated": snapshot.truncated,
        "anomaly_count": snapshot.anomaly_count,
        "critical_count": snapshot.critical_count,
        "created_at": snapshot.created_at,
        "payload": snapshot.payload,
    }


@api.get("/servers", response=list[ServerOut])
def list_servers(request):
    return [_server_out(server) for server in Server.objects.all().order_by("name")]


@api.get("/servers/{server_id}", response=ServerOut)
def get_server(request, server_id: int):
    return _server_out(get_object_or_404(Server, pk=server_id))


@api.get("/servers/{server_id}/latest", response=SnapshotOut)
def latest_snapshot(request, server_id: int):
    server = get_object_or_404(Server, pk=server_id)
    snapshot = server.snapshots.order_by("-created_at").first()
    if not snapshot:
        raise Http404("no snapshot")
    return _snapshot_out(snapshot)


@api.get("/servers/{server_id}/snapshots", response=list[SnapshotOut])
def snapshots(request, server_id: int, limit: int = 20):
    server = get_object_or_404(Server, pk=server_id)
    limit = max(1, min(limit, 200))
    return [_snapshot_out(item) for item in server.snapshots.order_by("-created_at")[:limit]]


@api.get("/alerts", response=list[AlertOut])
def alerts(request, active_only: bool = True, limit: int = 50):
    limit = max(1, min(limit, 200))
    queryset = Alert.objects.select_related("server").order_by("-created_at")
    if active_only:
        queryset = queryset.filter(acknowledged_at__isnull=True)
    return [
        {
            "id": item.pk,
            "server_id": item.server_id,
            "server_name": item.server.name,
            "severity": item.severity,
            "kind": item.kind,
            "path": item.path,
            "detail": item.detail,
            "created_at": item.created_at,
            "is_active": item.is_active,
        }
        for item in queryset[:limit]
    ]


@api.get("/status", response=StatusOut)
def status(request):
    ai = AISettings.load()
    notifications = NotificationSettings.load()
    return {
        "api_token_configured": bool(settings.DISKSENTRY_API_TOKEN),
        "ai_enabled": ai.enabled,
        "ai_provider": ai.provider,
        "ai_model": ai.model,
        "ai_key_configured": ai.api_key_configured,
        "email_enabled": notifications.email_enabled,
        "webhook_enabled": notifications.webhook_enabled,
        "webhook_configured": notifications.webhook_configured,
    }

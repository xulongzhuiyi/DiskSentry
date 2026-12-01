from __future__ import annotations

from django.contrib import admin
from django.utils import timezone
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.admin import StackedInline as UnfoldStackedInline

from .models import (
    AISettings,
    Alert,
    AuditEvent,
    HandlingPolicy,
    NotificationSettings,
    ScanJob,
    ScanSchedule,
    ScanSnapshot,
    Server,
    ThresholdSetting,
)


class ScanScheduleInline(UnfoldStackedInline):
    model = ScanSchedule
    extra = 0
    max_num = 1


class ThresholdSettingInline(UnfoldStackedInline):
    model = ThresholdSetting
    extra = 0
    max_num = 1


class HandlingPolicyInline(UnfoldStackedInline):
    model = HandlingPolicy
    extra = 0
    max_num = 1


@admin.register(Server)
class ServerAdmin(UnfoldModelAdmin):
    list_display = (
        "name",
        "connection_label",
        "enabled",
        "last_status",
        "last_scan_at",
        "active_alert_count",
    )
    list_filter = ("enabled", "is_local", "last_status")
    search_fields = ("name", "host", "tags", "notes")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ScanScheduleInline, ThresholdSettingInline, HandlingPolicyInline]
    readonly_fields = ("last_scan_at", "last_status", "last_error", "created_at", "updated_at")
    fieldsets = (
        ("基本信息", {"fields": ("name", "slug", "enabled", "is_local", "tags", "notes")}),
        (
            "远程连接（is_local 未勾选时使用）",
            {
                "fields": (
                    "host",
                    "ssh_port",
                    "ssh_user",
                    "ssh_key_path",
                    "remote_project_path",
                    "remote_python",
                    "remote_db_path",
                    "remote_config_path",
                )
            },
        ),
        (
            "最近状态",
            {"fields": ("last_scan_at", "last_status", "last_error", "created_at", "updated_at")},
        ),
    )


@admin.register(ScanSchedule)
class ScanScheduleAdmin(UnfoldModelAdmin):
    list_display = ("server", "enabled", "interval_minutes", "roots", "last_run_at", "next_run_at")
    list_filter = ("enabled",)
    search_fields = ("server__name",)


@admin.register(ThresholdSetting)
class ThresholdSettingAdmin(UnfoldModelAdmin):
    list_display = (
        "server",
        "disk_warn_pct",
        "disk_critical_pct",
        "dir_growth_min_bytes",
        "dir_growth_pct",
        "new_dir_min_bytes",
        "log_growth_min_bytes",
    )
    search_fields = ("server__name",)


@admin.register(HandlingPolicy)
class HandlingPolicyAdmin(UnfoldModelAdmin):
    list_display = ("server", "mode", "require_approval", "note")
    list_filter = ("mode", "require_approval")
    search_fields = ("server__name",)


@admin.register(AISettings)
class AISettingsAdmin(UnfoldModelAdmin):
    list_display = (
        "provider",
        "enabled",
        "model",
        "api_key_env",
        "api_key_configured",
        "min_severity",
    )
    readonly_fields = ("api_key_configured", "updated_at")

    def has_add_permission(self, request):
        return not AISettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(boolean=True, description="API Key 已配置")
    def api_key_configured(self, obj):
        return obj.api_key_configured if obj else False


@admin.register(NotificationSettings)
class NotificationSettingsAdmin(UnfoldModelAdmin):
    list_display = (
        "email_enabled",
        "email_recipients",
        "webhook_enabled",
        "webhook_url_env",
        "webhook_configured",
        "min_severity",
    )
    readonly_fields = ("webhook_configured", "updated_at")

    def has_add_permission(self, request):
        return not NotificationSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(boolean=True, description="Webhook 已配置")
    def webhook_configured(self, obj):
        return obj.webhook_configured if obj else False


@admin.register(ScanSnapshot)
class ScanSnapshotAdmin(UnfoldModelAdmin):
    list_display = (
        "server",
        "root",
        "status",
        "truncated",
        "anomaly_count",
        "critical_count",
        "created_at",
    )
    list_filter = ("status", "truncated", "server")
    search_fields = ("server__name", "root")
    readonly_fields = (
        "server",
        "root",
        "status",
        "truncated",
        "payload",
        "error",
        "ai_analysis",
        "started_at",
        "finished_at",
        "created_at",
    )
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False


@admin.register(ScanJob)
class ScanJobAdmin(UnfoldModelAdmin):
    list_display = ("server", "trigger", "status", "started_at", "finished_at", "duration_seconds")
    list_filter = ("trigger", "status", "server")
    search_fields = ("server__name", "error")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"


@admin.register(Alert)
class AlertAdmin(UnfoldModelAdmin):
    list_display = ("server", "severity", "kind", "path", "created_at", "acknowledged_at")
    list_filter = ("severity", "kind", "server")
    search_fields = ("server__name", "path", "detail")
    actions = ("acknowledge",)
    date_hierarchy = "created_at"

    @admin.action(description="标记所选告警为已确认")
    def acknowledge(self, request, queryset):
        updated = queryset.filter(acknowledged_at__isnull=True).update(
            acknowledged_at=timezone.now(), acknowledged_by=request.user
        )
        self.message_user(request, f"已确认 {updated} 条告警。")


@admin.register(AuditEvent)
class AuditEventAdmin(UnfoldModelAdmin):
    list_display = ("created_at", "action", "actor", "server")
    list_filter = ("action", "server")
    search_fields = ("action", "detail")
    readonly_fields = ("actor", "action", "server", "detail", "created_at")

    def has_add_permission(self, request):
        return False

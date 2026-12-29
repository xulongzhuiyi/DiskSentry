from __future__ import annotations

from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.admin import StackedInline as UnfoldStackedInline
from unfold.contrib.filters.admin import (
    BooleanRadioFilter,
    ChoicesDropdownFilter,
    RangeDateFilter,
    RelatedDropdownFilter,
)

from disksentry.util import human_bytes

from .models import (
    AISettings,
    Alert,
    AuditEvent,
    CleanupPlan,
    HandlingPolicy,
    NotificationSettings,
    ScanJob,
    ScanSchedule,
    ScanSnapshot,
    Server,
    ThresholdSetting,
)

BADGE_TONES = {
    "green": "bg-green-100 text-green-800 dark:bg-green-500/15 dark:text-green-300",
    "amber": "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300",
    "red": "bg-red-100 text-red-800 dark:bg-red-500/15 dark:text-red-300",
    "blue": "bg-blue-100 text-blue-800 dark:bg-blue-500/15 dark:text-blue-300",
    "gray": "bg-base-100 text-base-600 dark:bg-base-800 dark:text-base-300",
}
STATUS_TONES = {
    "success": "green",
    "partial": "amber",
    "error": "red",
    "running": "blue",
    "queued": "gray",
}
SEVERITY_TONES = {"critical": "red", "warning": "amber", "info": "blue"}


def badge(text: str, tone: str = "gray"):
    classes = BADGE_TONES.get(tone, BADGE_TONES["gray"])
    return format_html(
        '<span class="inline-flex items-center rounded-full px-2 py-0.5 text-xs '
        'font-medium {}">{}</span>',
        classes,
        text,
    )


class BadgeAdminMixin:
    empty_value_display = "-"
    list_per_page = 30
    show_full_result_count = True
    list_fullwidth = True

    @admin.display(description="启用", ordering="enabled")
    def enabled_badge(self, obj):
        return badge("启用" if obj.enabled else "停用", "green" if obj.enabled else "gray")

    @admin.display(description="状态", ordering="status")
    def status_badge(self, obj):
        label = obj.get_status_display() if hasattr(obj, "get_status_display") else obj.status
        return badge(label, STATUS_TONES.get(obj.status, "gray"))

    @admin.display(description="最近状态", ordering="last_status")
    def last_status_badge(self, obj):
        return badge(obj.last_status_display, STATUS_TONES.get(obj.last_status, "gray"))

    @admin.display(description="级别", ordering="severity")
    def severity_badge(self, obj):
        return badge(obj.get_severity_display(), SEVERITY_TONES.get(obj.severity, "gray"))

    @admin.display(description="触发", ordering="trigger")
    def trigger_badge(self, obj):
        return badge(obj.get_trigger_display(), "gray")

    @admin.display(description="处理方式", ordering="mode")
    def mode_badge(self, obj):
        return badge(obj.get_mode_display(), "blue")

    @admin.display(description="人工确认", ordering="require_approval")
    def approval_badge(self, obj):
        return badge(
            "需要" if obj.require_approval else "不需要",
            "amber" if obj.require_approval else "green",
        )

    @admin.display(description="截断", ordering="truncated")
    def truncated_badge(self, obj):
        return badge("是" if obj.truncated else "否", "amber" if obj.truncated else "gray")

    @admin.display(description="告警")
    def alert_count_badge(self, obj):
        count = obj.active_alert_count
        return badge(str(count), "red" if count else "gray")

    @admin.display(description="API Key")
    def api_key_badge(self, obj):
        configured = obj.api_key_configured
        return badge("已配置" if configured else "未配置", "green" if configured else "amber")

    @admin.display(description="邮件")
    def email_badge(self, obj):
        return badge(
            "启用" if obj.email_enabled else "未启用", "green" if obj.email_enabled else "gray"
        )

    @admin.display(description="Webhook")
    def webhook_badge(self, obj):
        if not obj.webhook_enabled:
            return badge("未启用", "gray")
        return badge(
            "已配置" if obj.webhook_configured else "缺少 URL",
            "green" if obj.webhook_configured else "amber",
        )

    @admin.display(description="根路径")
    def roots_display(self, obj):
        return format_html('<span class="font-mono text-xs">{}</span>', ", ".join(obj.roots or []))

    @admin.display(description="路径")
    def path_display(self, obj):
        return format_html('<span class="font-mono text-xs">{}</span>', (obj.path or "-")[:70])

    @admin.display(description="耗时")
    def duration_display(self, obj):
        value = obj.duration_seconds
        return f"{value}s" if value is not None else "-"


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
class ServerAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = (
        "name",
        "connection_display",
        "enabled_badge",
        "last_status_badge",
        "last_scan_at",
        "alert_count_badge",
    )
    list_display_links = ("name",)

    @admin.display(description="连接")
    def connection_display(self, obj):
        return format_html('<span class="font-mono text-xs">{}</span>', obj.connection_label)

    list_filter = (
        ("enabled", BooleanRadioFilter),
        ("is_local", BooleanRadioFilter),
    )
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
class ScanScheduleAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = (
        "server",
        "enabled_badge",
        "interval_minutes",
        "roots_display",
        "last_run_at",
        "next_run_at",
    )
    list_filter = (
        ("enabled", BooleanRadioFilter),
        ("server", RelatedDropdownFilter),
        ("next_run_at", RangeDateFilter),
    )
    search_fields = ("server__name",)
    list_select_related = ("server",)


@admin.register(ThresholdSetting)
class ThresholdSettingAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = (
        "server",
        "disk_warn_pct",
        "disk_critical_pct",
        "dir_growth_display",
        "dir_growth_pct",
        "new_dir_display",
        "log_growth_display",
    )
    list_filter = (("server", RelatedDropdownFilter),)
    search_fields = ("server__name",)
    list_select_related = ("server",)

    @admin.display(description="目录增长阈值")
    def dir_growth_display(self, obj):
        return human_bytes(obj.dir_growth_min_bytes)

    @admin.display(description="新增大目录阈值")
    def new_dir_display(self, obj):
        return human_bytes(obj.new_dir_min_bytes)

    @admin.display(description="日志增长阈值")
    def log_growth_display(self, obj):
        return human_bytes(obj.log_growth_min_bytes)


@admin.register(HandlingPolicy)
class HandlingPolicyAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = ("server", "mode_badge", "approval_badge", "note")
    list_filter = (
        ("mode", ChoicesDropdownFilter),
        ("require_approval", BooleanRadioFilter),
        ("server", RelatedDropdownFilter),
    )
    search_fields = ("server__name", "note")
    list_select_related = ("server",)


@admin.register(AISettings)
class AISettingsAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = (
        "provider",
        "enabled_badge",
        "model",
        "api_key_badge",
        "min_severity",
        "updated_at",
    )
    list_filter = (
        ("provider", ChoicesDropdownFilter),
        ("enabled", BooleanRadioFilter),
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
class NotificationSettingsAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = (
        "email_badge",
        "email_recipients",
        "webhook_badge",
        "webhook_url_env",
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
class ScanSnapshotAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = (
        "server",
        "root",
        "status_badge",
        "truncated_badge",
        "anomaly_count_display",
        "critical_count_display",
        "created_at",
    )
    list_filter = (
        ("server", RelatedDropdownFilter),
        ("status", ChoicesDropdownFilter),
        ("truncated", BooleanRadioFilter),
        ("created_at", RangeDateFilter),
    )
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
    list_select_related = ("server",)

    @admin.display(description="异常数")
    def anomaly_count_display(self, obj):
        return obj.anomaly_count

    @admin.display(description="严重异常")
    def critical_count_display(self, obj):
        if obj.critical_count:
            return badge(str(obj.critical_count), "red")
        return "0"

    def has_add_permission(self, request):
        return False


@admin.register(CleanupPlan)
class CleanupPlanAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = (
        "created_at",
        "server",
        "plan_id",
        "trigger_badge",
        "plan_status_badge",
        "file_count",
        "total_bytes_display",
        "risk",
    )
    list_filter = (
        ("server", RelatedDropdownFilter),
        ("trigger", ChoicesDropdownFilter),
        ("status", ChoicesDropdownFilter),
        ("risk", ChoicesDropdownFilter),
        ("created_at", RangeDateFilter),
    )
    search_fields = ("server__name", "plan_id", "rules", "note")
    readonly_fields = (
        "server",
        "snapshot",
        "plan_id",
        "trigger",
        "status",
        "rule_version",
        "rules",
        "file_count",
        "total_bytes",
        "risk",
        "note",
        "payload",
        "error",
        "reviewed_by",
        "reviewed_at",
        "review_note",
        "ai_analysis",
        "created_at",
    )
    date_hierarchy = "created_at"
    list_select_related = ("server",)

    @admin.display(description="状态", ordering="status")
    def plan_status_badge(self, obj):
        tones = {
            CleanupPlan.Status.PENDING: "amber",
            CleanupPlan.Status.CONFIRMED: "green",
            CleanupPlan.Status.REJECTED: "red",
            CleanupPlan.Status.EMPTY: "gray",
            CleanupPlan.Status.ERROR: "red",
        }
        return badge(obj.get_status_display(), tones.get(obj.status, "gray"))

    @admin.display(description="预计释放", ordering="total_bytes")
    def total_bytes_display(self, obj):
        return human_bytes(obj.total_bytes)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ScanJob)
class ScanJobAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = ("server", "trigger_badge", "status_badge", "duration_display", "created_at")
    list_filter = (
        ("trigger", ChoicesDropdownFilter),
        ("status", ChoicesDropdownFilter),
        ("server", RelatedDropdownFilter),
        ("created_at", RangeDateFilter),
    )
    search_fields = ("server__name", "error")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("server",)


@admin.register(Alert)
class AlertAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = (
        "server",
        "severity_badge",
        "kind",
        "path_display",
        "created_at",
        "acknowledged_at",
    )
    list_filter = (
        ("severity", ChoicesDropdownFilter),
        ("kind", admin.AllValuesFieldListFilter),
        ("server", RelatedDropdownFilter),
        ("created_at", RangeDateFilter),
    )
    search_fields = ("server__name", "path", "detail")
    actions = ("acknowledge",)
    date_hierarchy = "created_at"
    list_select_related = ("server",)

    @admin.action(description="标记所选告警为已确认")
    def acknowledge(self, request, queryset):
        updated = queryset.filter(acknowledged_at__isnull=True).update(
            acknowledged_at=timezone.now(), acknowledged_by=request.user
        )
        self.message_user(request, f"已确认 {updated} 条告警。")


@admin.register(AuditEvent)
class AuditEventAdmin(BadgeAdminMixin, UnfoldModelAdmin):
    list_display = ("created_at", "action", "actor", "server")
    list_filter = (
        ("action", admin.AllValuesFieldListFilter),
        ("server", RelatedDropdownFilter),
        ("created_at", RangeDateFilter),
    )
    search_fields = ("action", "detail")
    readonly_fields = ("actor", "action", "server", "detail", "created_at")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

from __future__ import annotations

import os
import re
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

HOST_RE = re.compile(r"^[A-Za-z0-9._:\-]+$")
PATH_RE = re.compile(r"^/[^\x00\n\r]*$")
PYTHON_RE = re.compile(r"^[A-Za-z0-9._/\-]+$")
ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def default_roots() -> list[str]:
    return ["/"]


class Server(models.Model):
    name = models.CharField(max_length=120, unique=True, verbose_name="名称")
    slug = models.SlugField(max_length=140, unique=True, blank=True, verbose_name="Slug")
    is_local = models.BooleanField(
        default=False,
        help_text="勾选表示扫描运行后台的主机；否则通过 SSH 远程执行。",
        verbose_name="本机",
    )
    host = models.CharField(max_length=255, blank=True, verbose_name="主机")
    ssh_port = models.PositiveIntegerField(
        default=22,
        validators=[MinValueValidator(1), MaxValueValidator(65535)],
        verbose_name="SSH 端口",
    )
    ssh_user = models.CharField(max_length=64, default="root", verbose_name="SSH 用户")
    ssh_key_path = models.CharField(
        max_length=500,
        blank=True,
        help_text="后台主机上的私钥路径，例如 /Users/you/.ssh/id_ed25519；留空使用 SSH agent。",
        verbose_name="SSH 私钥路径",
    )
    remote_project_path = models.CharField(
        max_length=500,
        default="/opt/disksentry",
        help_text="远程 DiskSentry 项目绝对路径。",
        verbose_name="远程项目路径",
    )
    remote_python = models.CharField(
        max_length=200, default="python3", verbose_name="远程 Python 命令"
    )
    remote_db_path = models.CharField(
        max_length=500,
        default="/tmp/disksentry-agent.db",
        help_text="远程 SQLite 快照路径（绝对路径）。",
        verbose_name="远程数据库路径",
    )
    remote_config_path = models.CharField(
        max_length=500,
        blank=True,
        help_text="远程规则配置路径；留空则使用阈值参数。",
        verbose_name="远程配置路径",
    )
    enabled = models.BooleanField(default=True, verbose_name="启用")
    tags = models.CharField(max_length=200, blank=True, verbose_name="标签")
    notes = models.TextField(blank=True, verbose_name="备注")
    last_scan_at = models.DateTimeField(null=True, blank=True, verbose_name="最近扫描")
    last_status = models.CharField(max_length=20, blank=True, verbose_name="最近状态")
    last_error = models.TextField(blank=True, verbose_name="最近错误")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        ordering = ["name"]
        verbose_name = "服务器"
        verbose_name_plural = "服务器"

    def __str__(self) -> str:
        return self.name

    def _validate_abs_path(self, field: str, value: str) -> None:
        if not value:
            return
        if not PATH_RE.match(value) or ".." in Path(value).parts:
            raise ValidationError({field: "必须是绝对路径，不能包含 .. 或换行。"})

    def clean(self) -> None:
        errors: dict[str, str] = {}
        if not self.is_local:
            if not self.host or not HOST_RE.match(self.host):
                errors["host"] = (
                    "远程服务器必须填写合法 host（字母、数字、点、冒号、下划线、短横线）。"
                )
            if not self.ssh_user or not HOST_RE.match(self.ssh_user):
                errors["ssh_user"] = "SSH 用户不合法。"
            if not self.remote_project_path:
                errors["remote_project_path"] = "远程项目路径不能为空。"
        if self.ssh_key_path:
            key_path = Path(os.path.expanduser(self.ssh_key_path))
            if not key_path.is_file():
                errors["ssh_key_path"] = f"私钥文件不存在: {key_path}"
        try:
            self._validate_abs_path("remote_project_path", self.remote_project_path)
            self._validate_abs_path("remote_db_path", self.remote_db_path)
            self._validate_abs_path("remote_config_path", self.remote_config_path)
        except ValidationError as exc:
            errors.update(exc.message_dict)
        if self.remote_python and not PYTHON_RE.match(self.remote_python):
            errors["remote_python"] = "Python 命令不合法。"
        if not (1 <= int(self.ssh_port or 0) <= 65535):
            errors["ssh_port"] = "SSH 端口必须在 1-65535。"
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name, allow_unicode=False) or "server"
            slug = base
            index = 2
            while Server.objects.exclude(pk=self.pk).filter(slug=slug).exists():
                slug = f"{base}-{index}"
                index += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def latest_snapshot(self):
        return self.snapshots.order_by("-created_at").first()

    @property
    def active_alert_count(self) -> int:
        return self.alerts.filter(acknowledged_at__isnull=True).count()

    @property
    def connection_label(self) -> str:
        if self.is_local:
            return "本机"
        return f"{self.ssh_user}@{self.host}:{self.ssh_port}"

    @property
    def last_status_display(self) -> str:
        return {
            "success": "成功",
            "partial": "部分成功",
            "error": "失败",
            "running": "运行中",
            "queued": "排队",
        }.get(self.last_status, self.last_status or "未扫描")


class ScanSchedule(models.Model):
    server = models.OneToOneField(
        Server, on_delete=models.CASCADE, related_name="schedule", verbose_name="服务器"
    )
    enabled = models.BooleanField(default=True, verbose_name="启用")
    interval_minutes = models.PositiveIntegerField(
        default=60,
        validators=[MinValueValidator(5), MaxValueValidator(10080)],
        verbose_name="间隔（分钟）",
    )
    roots = models.JSONField(default=default_roots, verbose_name="扫描根")
    depth = models.PositiveIntegerField(
        default=2, validators=[MaxValueValidator(64)], verbose_name="深度"
    )
    time_budget = models.PositiveIntegerField(default=120, verbose_name="时间预算（秒）")
    max_entries = models.PositiveIntegerField(default=200_000, verbose_name="最大条目")
    summary_depth = models.PositiveIntegerField(
        default=3, validators=[MaxValueValidator(64)], verbose_name="摘要深度"
    )
    summary_min_size = models.BigIntegerField(default=1024**3, verbose_name="摘要最小大小（字节）")
    large_top = models.PositiveIntegerField(default=100, verbose_name="大文件数量")
    min_large_size = models.BigIntegerField(
        default=100 * 1024**2, verbose_name="大文件阈值（字节）"
    )
    one_filesystem = models.BooleanField(default=True, verbose_name="仅同一文件系统")
    last_run_at = models.DateTimeField(null=True, blank=True, verbose_name="最近运行")
    next_run_at = models.DateTimeField(default=timezone.now, verbose_name="下次运行")

    class Meta:
        verbose_name = "扫描计划"
        verbose_name_plural = "扫描计划"

    def __str__(self) -> str:
        return f"{self.server.name} / 每 {self.interval_minutes} 分钟"

    def clean(self) -> None:
        errors: dict[str, str] = {}
        if not isinstance(self.roots, list) or not self.roots:
            errors["roots"] = "至少配置一个扫描根目录。"
        else:
            for root in self.roots:
                if not isinstance(root, str) or not PATH_RE.match(root) or ".." in Path(root).parts:
                    errors["roots"] = f"扫描根必须是绝对路径且不能包含 ..: {root!r}"
                    break
            if len(self.roots) > 6:
                errors["roots"] = "最多 6 个扫描根。"
        if not (5 <= int(self.interval_minutes or 0) <= 10080):
            errors["interval_minutes"] = "扫描间隔必须在 5 分钟到 7 天之间。"
        if errors:
            raise ValidationError(errors)

    def mark_ran(self, when=None) -> None:
        when = when or timezone.now()
        self.last_run_at = when
        self.next_run_at = when + timezone.timedelta(minutes=self.interval_minutes)
        self.save(update_fields=["last_run_at", "next_run_at"])


class ThresholdSetting(models.Model):
    server = models.OneToOneField(
        Server, on_delete=models.CASCADE, related_name="thresholds", verbose_name="服务器"
    )
    disk_warn_pct = models.FloatField(
        default=80.0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="磁盘预警（%）",
    )
    disk_critical_pct = models.FloatField(
        default=90.0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="磁盘严重（%）",
    )
    dir_growth_min_bytes = models.BigIntegerField(
        default=1024**3, verbose_name="目录增长最小增量（字节）"
    )
    dir_growth_pct = models.FloatField(default=25.0, verbose_name="目录增长最小百分比")
    new_dir_min_bytes = models.BigIntegerField(
        default=2 * 1024**3, verbose_name="新增大目录阈值（字节）"
    )
    log_growth_min_bytes = models.BigIntegerField(
        default=512 * 1024**2, verbose_name="日志增长阈值（字节）"
    )

    class Meta:
        verbose_name = "阈值设置"
        verbose_name_plural = "阈值设置"

    def __str__(self) -> str:
        return f"{self.server.name} 阈值"

    def clean(self) -> None:
        if self.disk_warn_pct > self.disk_critical_pct:
            raise ValidationError({"disk_warn_pct": "预警阈值不能高于严重阈值。"})


class HandlingPolicy(models.Model):
    class Mode(models.TextChoices):
        MANUAL = "manual", "仅提醒，人工处理"
        AI_ASSIST = "ai_assist", "AI 辅助分析，人工确认"
        AUTO_PLAN = "auto_plan", "自动生成 Dry-run 计划（不删除）"

    server = models.OneToOneField(
        Server, on_delete=models.CASCADE, related_name="policy", verbose_name="服务器"
    )
    mode = models.CharField(
        max_length=20, choices=Mode.choices, default=Mode.MANUAL, verbose_name="处理方式"
    )
    require_approval = models.BooleanField(
        default=True,
        help_text="当前没有执行器；任何清理都必须人工确认。",
        verbose_name="需要人工确认",
    )
    note = models.TextField(blank=True, verbose_name="备注")

    class Meta:
        verbose_name = "处理策略"
        verbose_name_plural = "处理策略"

    def __str__(self) -> str:
        return f"{self.server.name} / {self.get_mode_display()}"


class AISettings(models.Model):
    class Provider(models.TextChoices):
        ANTHROPIC = "anthropic", "Anthropic"
        OPENAI_COMPATIBLE = "openai_compatible", "OpenAI 兼容"

    provider = models.CharField(
        max_length=32, choices=Provider.choices, default=Provider.ANTHROPIC, verbose_name="提供商"
    )
    enabled = models.BooleanField(default=False, verbose_name="启用")
    model = models.CharField(max_length=120, default="claude-sonnet-5-5", verbose_name="模型")
    base_url = models.CharField(
        max_length=300,
        default="https://api.anthropic.com",
        help_text="Anthropic 默认 https://api.anthropic.com；OpenAI 兼容填到 /v1。",
        verbose_name="Base URL",
    )
    max_tokens = models.PositiveIntegerField(
        default=800, validators=[MaxValueValidator(8000)], verbose_name="最大 Token"
    )
    temperature = models.FloatField(
        default=0.2, validators=[MinValueValidator(0), MaxValueValidator(2)], verbose_name="温度"
    )
    api_key_env = models.CharField(
        max_length=120,
        default="ANTHROPIC_API_KEY",
        help_text="API Key 所在的环境变量名；密钥不写入数据库。",
        verbose_name="API Key 环境变量",
    )
    min_severity = models.CharField(
        max_length=20,
        choices=[("info", "info"), ("warning", "warning"), ("critical", "critical")],
        default="warning",
        verbose_name="最低级别",
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        verbose_name = "AI 设置"
        verbose_name_plural = "AI 设置"

    def __str__(self) -> str:
        return f"AI 设置（{self.get_provider_display()}）"

    @classmethod
    def load(cls) -> "AISettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def clean(self) -> None:
        if not ENV_RE.match(self.api_key_env or ""):
            raise ValidationError({"api_key_env": "环境变量名不合法。"})
        if self.provider == self.Provider.OPENAI_COMPATIBLE and not self.base_url:
            raise ValidationError({"base_url": "OpenAI 兼容模式需要 base_url。"})
        if self.base_url and not re.match(r"^https?://", self.base_url):
            raise ValidationError({"base_url": "base_url 必须是 http/https URL。"})

    @property
    def api_key_configured(self) -> bool:
        return bool(os.environ.get(self.api_key_env, "").strip())


class NotificationSettings(models.Model):
    email_enabled = models.BooleanField(default=False, verbose_name="启用邮件")
    email_recipients = models.TextField(blank=True, help_text="逗号分隔的收件人。")
    webhook_enabled = models.BooleanField(default=False, verbose_name="启用 Webhook")
    webhook_url_env = models.CharField(
        max_length=120,
        default="DISKSENTRY_WEBHOOK_URL",
        help_text="Webhook URL 所在的环境变量名；不写入数据库。",
        verbose_name="Webhook URL 环境变量",
    )
    min_severity = models.CharField(
        max_length=20,
        choices=[("info", "info"), ("warning", "warning"), ("critical", "critical")],
        default="warning",
        verbose_name="最低级别",
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        verbose_name = "通知设置"
        verbose_name_plural = "通知设置"

    def __str__(self) -> str:
        return "通知设置"

    @classmethod
    def load(cls) -> "NotificationSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def webhook_configured(self) -> bool:
        return bool(os.environ.get(self.webhook_url_env, "").strip())

    @property
    def recipient_list(self) -> list[str]:
        return [item.strip() for item in self.email_recipients.split(",") if item.strip()]


class ScanSnapshot(models.Model):
    class Status(models.TextChoices):
        SUCCESS = "success", "成功"
        PARTIAL = "partial", "部分成功"
        ERROR = "error", "失败"

    server = models.ForeignKey(
        Server, on_delete=models.CASCADE, related_name="snapshots", verbose_name="服务器"
    )
    root = models.CharField(max_length=500, verbose_name="扫描根")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.SUCCESS, verbose_name="状态"
    )
    truncated = models.BooleanField(default=False, verbose_name="截断")
    payload = models.JSONField(default=dict, verbose_name="报告 JSON")
    error = models.TextField(blank=True, verbose_name="错误")
    ai_analysis = models.TextField(blank=True, verbose_name="AI 分析")
    started_at = models.DateTimeField(null=True, blank=True, verbose_name="开始时间")
    finished_at = models.DateTimeField(null=True, blank=True, verbose_name="结束时间")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["server", "-created_at"])]
        verbose_name = "扫描快照"
        verbose_name_plural = "扫描快照"

    def __str__(self) -> str:
        return f"{self.server.name} {self.root} #{self.pk}"

    @property
    def anomalies(self) -> list[dict]:
        return list(self.payload.get("anomalies") or [])

    @property
    def anomaly_count(self) -> int:
        return len(self.anomalies)

    @property
    def critical_count(self) -> int:
        return sum(1 for item in self.anomalies if item.get("severity") == "critical")

    @property
    def run(self) -> dict:
        return self.payload.get("run") or {}

    @property
    def disk(self) -> list[dict]:
        return list(self.payload.get("disk") or [])

    @property
    def top_dirs(self) -> list[dict]:
        return list(self.payload.get("top_dirs") or [])

    @property
    def large_files(self) -> list[dict]:
        return list(self.payload.get("large_files") or [])

    @property
    def root_disk(self) -> dict | None:
        for item in self.disk:
            if item.get("mountpoint") == "/":
                return item
        return self.disk[0] if self.disk else None

    @property
    def anomaly_top(self) -> list[dict]:
        return self.anomalies[:3]


class CleanupPlan(models.Model):
    class Trigger(models.TextChoices):
        MANUAL = "manual", "手动"
        AUTO = "auto", "扫描后自动"

    class Status(models.TextChoices):
        PENDING = "pending_approval", "待人工确认"
        CONFIRMED = "confirmed", "已人工确认（未执行删除）"
        REJECTED = "rejected", "已驳回"
        EMPTY = "empty", "无候选"
        ERROR = "error", "生成失败"

    server = models.ForeignKey(
        Server, on_delete=models.CASCADE, related_name="plans", verbose_name="服务器"
    )
    snapshot = models.ForeignKey(
        ScanSnapshot,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="plans",
        verbose_name="关联快照",
    )
    plan_id = models.CharField(max_length=64, unique=True, verbose_name="计划 ID")
    trigger = models.CharField(
        max_length=20, choices=Trigger.choices, default=Trigger.MANUAL, verbose_name="触发方式"
    )
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.PENDING, verbose_name="状态"
    )
    rule_version = models.CharField(max_length=64, blank=True, verbose_name="规则版本")
    rules = models.JSONField(default=list, verbose_name="规则")
    file_count = models.PositiveIntegerField(default=0, verbose_name="候选文件数")
    total_bytes = models.BigIntegerField(default=0, verbose_name="预计释放字节")
    risk = models.CharField(max_length=16, default="low", verbose_name="风险")
    note = models.TextField(blank=True, verbose_name="备注")
    payload = models.JSONField(default=dict, verbose_name="计划 JSON")
    error = models.TextField(blank=True, verbose_name="错误")
    reviewed_by = models.CharField(max_length=150, blank=True, verbose_name="审核人")
    reviewed_at = models.DateTimeField(null=True, blank=True, verbose_name="审核时间")
    review_note = models.TextField(blank=True, verbose_name="审核备注")
    ai_analysis = models.TextField(blank=True, verbose_name="AI 清理建议")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["server", "-created_at"])]
        verbose_name = "清理计划"
        verbose_name_plural = "清理计划"

    def __str__(self) -> str:
        return f"{self.server.name} / {self.plan_id}"

    @property
    def items(self) -> list[dict]:
        return list(self.payload.get("items") or [])

    @property
    def category_totals(self) -> dict:
        return dict(self.payload.get("category_totals") or {})

    @property
    def roots(self) -> list[str]:
        return list(self.payload.get("roots") or [])

    @property
    def verification(self) -> list[str]:
        return list(self.payload.get("verification") or [])

    @property
    def earliest_mtime(self):
        return self.payload.get("earliest_mtime")

    @property
    def latest_mtime(self):
        return self.payload.get("latest_mtime")

    @property
    def is_empty(self) -> bool:
        return self.status == self.Status.EMPTY or self.file_count == 0


class ScanJob(models.Model):
    class Trigger(models.TextChoices):
        MANUAL = "manual", "手动"
        SCHEDULE = "schedule", "定时"
        API = "api", "API"

    class Status(models.TextChoices):
        QUEUED = "queued", "排队"
        RUNNING = "running", "运行中"
        SUCCESS = "success", "成功"
        PARTIAL = "partial", "部分成功"
        ERROR = "error", "失败"

    server = models.ForeignKey(
        Server, on_delete=models.CASCADE, related_name="jobs", verbose_name="服务器"
    )
    trigger = models.CharField(
        max_length=20, choices=Trigger.choices, default=Trigger.MANUAL, verbose_name="触发方式"
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.QUEUED, verbose_name="状态"
    )
    started_at = models.DateTimeField(null=True, blank=True, verbose_name="开始时间")
    finished_at = models.DateTimeField(null=True, blank=True, verbose_name="结束时间")
    error = models.TextField(blank=True, verbose_name="错误")
    snapshot = models.ForeignKey(
        ScanSnapshot,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="jobs",
        verbose_name="快照",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "扫描任务"
        verbose_name_plural = "扫描任务"

    def __str__(self) -> str:
        return f"{self.server.name} / {self.get_status_display()}"

    @property
    def duration_seconds(self) -> float | None:
        if not self.started_at:
            return None
        end = self.finished_at or timezone.now()
        return round((end - self.started_at).total_seconds(), 1)


class Alert(models.Model):
    class Severity(models.TextChoices):
        INFO = "info", "info"
        WARNING = "warning", "warning"
        CRITICAL = "critical", "critical"

    server = models.ForeignKey(
        Server, on_delete=models.CASCADE, related_name="alerts", verbose_name="服务器"
    )
    snapshot = models.ForeignKey(
        ScanSnapshot,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="alerts",
        verbose_name="快照",
    )
    severity = models.CharField(
        max_length=20, choices=Severity.choices, default=Severity.WARNING, verbose_name="级别"
    )
    kind = models.CharField(max_length=64, verbose_name="类型")
    path = models.CharField(max_length=500, blank=True, verbose_name="路径")
    detail = models.TextField(blank=True, verbose_name="说明")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    acknowledged_at = models.DateTimeField(null=True, blank=True, verbose_name="确认时间")
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        verbose_name="确认人",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["server", "acknowledged_at"]),
            models.Index(fields=["severity", "-created_at"]),
        ]
        verbose_name = "告警"
        verbose_name_plural = "告警"

    def __str__(self) -> str:
        return f"{self.server.name} / {self.severity} / {self.kind}"

    @property
    def is_active(self) -> bool:
        return self.acknowledged_at is None


class AuditEvent(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        verbose_name="操作人",
    )
    action = models.CharField(max_length=120, verbose_name="动作")
    server = models.ForeignKey(
        Server, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="服务器"
    )
    detail = models.JSONField(default=dict, verbose_name="详情")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "审计事件"
        verbose_name_plural = "审计事件"

    def __str__(self) -> str:
        return self.action

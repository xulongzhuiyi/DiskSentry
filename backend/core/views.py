from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    AISettings,
    Alert,
    AuditEvent,
    CleanupPlan,
    NotificationSettings,
    ScanJob,
    Server,
)
from .services.ai import AIServiceError, analyze_plan, analyze_snapshot
from .services.plan_advice import build_plan_guidance, guide_for_item
from .services.plans import PlanError, create_plan, rule_summary, rules_path
from .services.scanning import run_scan


@login_required
def dashboard(request):
    servers = list(Server.objects.all().order_by("name"))
    rows = [{"server": server, "latest": server.latest_snapshot} for server in servers]
    active_alerts = (
        Alert.objects.filter(acknowledged_at__isnull=True)
        .select_related("server")
        .order_by("-created_at")[:10]
    )
    recent_jobs = ScanJob.objects.select_related("server").order_by("-created_at")[:10]
    failed_jobs = ScanJob.objects.filter(
        status=ScanJob.Status.ERROR, created_at__gte=timezone.now() - timedelta(hours=24)
    ).count()
    context = {
        "rows": rows,
        "server_count": len(servers),
        "enabled_count": sum(1 for server in servers if server.enabled),
        "active_alert_count": Alert.objects.filter(acknowledged_at__isnull=True).count(),
        "failed_jobs": failed_jobs,
        "active_alerts": active_alerts,
        "recent_jobs": recent_jobs,
    }
    return render(request, "core/dashboard.html", context)


@login_required
def server_detail(request, pk: int):
    server = get_object_or_404(Server, pk=pk)
    recent_snapshots = list(server.snapshots.order_by("-created_at")[:60])
    latest_per_root: list = []
    seen_roots: set[str] = set()
    for snapshot in recent_snapshots:
        if snapshot.root not in seen_roots:
            seen_roots.add(snapshot.root)
            latest_per_root.append(snapshot)
    context = {
        "server": server,
        "latest_per_root": latest_per_root,
        "recent_snapshots": recent_snapshots[:20],
        "jobs": server.jobs.order_by("-created_at")[:10],
        "alerts": server.alerts.order_by("-created_at")[:10],
        "schedule": getattr(server, "schedule", None),
        "thresholds": getattr(server, "thresholds", None),
        "policy": getattr(server, "policy", None),
        "ai": AISettings.load(),
        "plans": server.plans.order_by("-created_at")[:5],
    }
    return render(request, "core/server_detail.html", context)


@login_required
@require_POST
def server_scan(request, pk: int):
    server = get_object_or_404(Server, pk=pk)
    job = run_scan(server, trigger=ScanJob.Trigger.MANUAL)
    if job.status in {ScanJob.Status.SUCCESS, ScanJob.Status.PARTIAL}:
        messages.success(request, f"扫描完成（{job.get_status_display()}），任务 #{job.pk}。")
    else:
        messages.error(
            request, f"扫描失败：{job.error.splitlines()[0] if job.error else '未知错误'}"
        )
    return redirect("core:server_detail", pk=server.pk)


@login_required
@require_POST
def server_ai_analyze(request, pk: int):
    server = get_object_or_404(Server, pk=pk)
    snapshot = server.latest_snapshot
    if not snapshot:
        messages.error(request, "还没有扫描快照。")
        return redirect("core:server_detail", pk=server.pk)
    try:
        analyze_snapshot(snapshot, force=True)
    except AIServiceError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "AI 分析已生成。")
    return redirect("core:server_detail", pk=server.pk)


@login_required
@require_POST
def server_plan(request, pk: int):
    server = get_object_or_404(Server, pk=pk)
    snapshot = server.latest_snapshot
    note = request.POST.get("note", "").strip()[:500]
    rule_ids = [item for item in request.POST.getlist("rules") if item] or None
    try:
        plan = create_plan(
            server,
            snapshot=snapshot,
            trigger=CleanupPlan.Trigger.MANUAL,
            rule_ids=rule_ids,
            note=note or "手动生成（Dry-run，仅候选，不删除）",
        )
    except PlanError as exc:
        messages.error(request, f"计划生成失败：{exc}")
        return redirect("core:server_detail", pk=server.pk)
    if plan.status == CleanupPlan.Status.EMPTY:
        messages.warning(request, plan.note or "没有候选文件。")
    else:
        messages.success(
            request, f"已生成 Dry-run 计划 {plan.plan_id}，候选 {plan.file_count} 个。"
        )
    return redirect("core:plan_detail", pk=plan.pk)


@login_required
def server_rules(request, pk: int):
    server = get_object_or_404(Server, pk=pk)
    summary = None
    error = ""
    try:
        summary = rule_summary(server)
    except PlanError as exc:
        error = str(exc)
    return render(
        request,
        "core/rules.html",
        {"server": server, "summary": summary, "error": error, "rules_path": rules_path(server)},
    )


@login_required
def plans(request):
    queryset = CleanupPlan.objects.select_related("server", "snapshot").order_by("-created_at")
    server_id = request.GET.get("server")
    if server_id:
        queryset = queryset.filter(server_id=server_id)
    context = {
        "plans": queryset[:200],
        "servers": Server.objects.order_by("name"),
        "server_id": server_id or "",
    }
    return render(request, "core/plans.html", context)


@login_required
def plan_detail(request, pk: int):
    plan = get_object_or_404(
        CleanupPlan.objects.select_related("server", "snapshot"), pk=pk
    )
    items = []
    for item in plan.items:
        enriched = dict(item)
        enriched["guide"] = guide_for_item(item)
        items.append(enriched)
    return render(
        request,
        "core/plan_detail.html",
        {
            "plan": plan,
            "items": items,
            "guidance": build_plan_guidance(plan),
            "ai": AISettings.load(),
        },
    )


@login_required
@require_POST
def plan_review(request, pk: int):
    plan = get_object_or_404(CleanupPlan.objects.select_related("server"), pk=pk)
    decision = request.POST.get("decision", "")
    if decision not in {"confirm", "reject"}:
        messages.error(request, "无效的审核操作。")
        return redirect("core:plan_detail", pk=plan.pk)
    if plan.status != CleanupPlan.Status.PENDING:
        messages.warning(request, "只有“待人工确认”的计划可以审核。")
        return redirect("core:plan_detail", pk=plan.pk)
    confirmed = decision == "confirm"
    plan.status = (
        CleanupPlan.Status.CONFIRMED if confirmed else CleanupPlan.Status.REJECTED
    )
    plan.reviewed_by = request.user.get_username()[:150]
    plan.reviewed_at = timezone.now()
    plan.review_note = request.POST.get("review_note", "").strip()[:2000]
    plan.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note"])
    AuditEvent.objects.create(
        actor=request.user,
        action="cleanup_plan_confirmed" if confirmed else "cleanup_plan_rejected",
        server=plan.server,
        detail={
            "plan_id": plan.plan_id,
            "decision": decision,
            "note": plan.review_note,
            "executed": False,
        },
    )
    if confirmed:
        messages.success(
            request, "已记录人工确认结果；当前版本没有删除执行器，不会删除任何文件。"
        )
    else:
        messages.success(request, "已驳回计划并记录审核结果。")
    return redirect("core:plan_detail", pk=plan.pk)


@login_required
@require_POST
def plan_ai_analyze(request, pk: int):
    plan = get_object_or_404(CleanupPlan.objects.select_related("server"), pk=pk)
    try:
        analyze_plan(plan, force=True)
    except AIServiceError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "AI 清理建议已生成。")
    return redirect("core:plan_detail", pk=plan.pk)


@login_required
def alerts(request):
    show = request.GET.get("show", "active")
    queryset = Alert.objects.select_related("server", "snapshot").order_by("-created_at")
    if show != "all":
        queryset = queryset.filter(acknowledged_at__isnull=True)
    context = {"alerts": queryset[:200], "show": show}
    return render(request, "core/alerts.html", context)


@login_required
@require_POST
def alert_ack(request, pk: int):
    alert = get_object_or_404(Alert, pk=pk)
    alert.acknowledged_at = timezone.now()
    alert.acknowledged_by = request.user
    alert.save(update_fields=["acknowledged_at", "acknowledged_by"])
    messages.success(request, "告警已确认。")
    return redirect("core:alerts")


@login_required
def status(request):
    ai = AISettings.load()
    notifications = NotificationSettings.load()
    context = {
        "ai": ai,
        "notifications": notifications,
        "api_token_configured": bool(settings.DISKSENTRY_API_TOKEN),
        "scheduler_command": "python manage.py run_due_scans",
    }
    return render(request, "core/status.html", context)

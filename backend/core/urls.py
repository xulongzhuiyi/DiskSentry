from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("servers/<int:pk>/", views.server_detail, name="server_detail"),
    path("servers/<int:pk>/scan/", views.server_scan, name="server_scan"),
    path("servers/<int:pk>/ai-analyze/", views.server_ai_analyze, name="server_ai_analyze"),
    path("servers/<int:pk>/plan/", views.server_plan, name="server_plan"),
    path("servers/<int:pk>/rules/", views.server_rules, name="server_rules"),
    path("plans/", views.plans, name="plans"),
    path("plans/<int:pk>/", views.plan_detail, name="plan_detail"),
    path("plans/<int:pk>/review/", views.plan_review, name="plan_review"),
    path("plans/<int:pk>/ai-analyze/", views.plan_ai_analyze, name="plan_ai_analyze"),
    path("alerts/", views.alerts, name="alerts"),
    path("alerts/<int:pk>/ack/", views.alert_ack, name="alert_ack"),
    path("status/", views.status, name="status"),
]

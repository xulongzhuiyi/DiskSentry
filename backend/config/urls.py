from core.api import api
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "DiskSentry 管理后台"
admin.site.site_title = "DiskSentry"
admin.site.index_title = "监控概览"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    path("", include("core.urls")),
]

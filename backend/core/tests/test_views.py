from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model

from core.models import ScanSchedule, ScanSnapshot, Server


@pytest.mark.django_db
def test_dashboard_requires_login(client):
    response = client.get("/")
    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]


@pytest.mark.django_db
def test_dashboard_and_detail(client, settings, tmp_path):
    settings.SERVER_DATA_DIR = tmp_path / "servers"
    user = get_user_model().objects.create_user("tester", password="pass12345")
    client.force_login(user)
    server = Server.objects.create(name="本机", is_local=True)
    ScanSchedule.objects.create(server=server, roots=[str(tmp_path)])

    assert client.get("/").status_code == 200
    assert client.get(f"/servers/{server.pk}/").status_code == 200


@pytest.mark.django_db
def test_scan_now_view(client, settings, tmp_path):
    settings.SERVER_DATA_DIR = tmp_path / "servers"
    root = tmp_path / "tree"
    root.mkdir()
    (root / "a.txt").write_text("a")
    user = get_user_model().objects.create_user("tester2", password="pass12345")
    client.force_login(user)
    server = Server.objects.create(name="本机扫描", is_local=True)
    ScanSchedule.objects.create(server=server, roots=[str(root)], depth=3, time_budget=10)

    response = client.post(f"/servers/{server.pk}/scan/")
    assert response.status_code == 302
    assert ScanSnapshot.objects.filter(server=server).exists()

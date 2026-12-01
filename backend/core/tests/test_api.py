from __future__ import annotations

import pytest

from core.models import Server


@pytest.mark.django_db
def test_api_requires_key(client, settings):
    settings.DISKSENTRY_API_TOKEN = "test-token"
    Server.objects.create(name="srv", is_local=True)

    assert client.get("/api/servers").status_code == 401
    assert client.get("/api/servers", HTTP_X_API_KEY="wrong").status_code == 401
    response = client.get("/api/servers", HTTP_X_API_KEY="test-token")
    assert response.status_code == 200
    assert response.json()[0]["name"] == "srv"


@pytest.mark.django_db
def test_api_status_and_latest(client, settings):
    settings.DISKSENTRY_API_TOKEN = "test-token"
    server = Server.objects.create(name="srv", is_local=True)
    response = client.get("/api/status", HTTP_X_API_KEY="test-token")
    assert response.status_code == 200
    assert response.json()["api_token_configured"] is True

    latest = client.get(f"/api/servers/{server.pk}/latest", HTTP_X_API_KEY="test-token")
    assert latest.status_code == 404

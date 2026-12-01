from __future__ import annotations

import pytest

from core.models import AISettings, ScanSnapshot, Server
from core.services.ai import AIServiceError, analyze_snapshot


@pytest.mark.django_db
def test_ai_disabled_returns_empty(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    AISettings.load()
    server = Server.objects.create(name="ai", is_local=True)
    snapshot = ScanSnapshot.objects.create(server=server, root="/", payload={})
    assert analyze_snapshot(snapshot) == ""


@pytest.mark.django_db
def test_ai_force_without_key_raises(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    config = AISettings.load()
    config.enabled = True
    config.save()
    server = Server.objects.create(name="ai2", is_local=True)
    snapshot = ScanSnapshot.objects.create(server=server, root="/", payload={})
    with pytest.raises(AIServiceError):
        analyze_snapshot(snapshot, force=True)

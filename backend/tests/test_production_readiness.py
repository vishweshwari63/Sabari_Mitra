"""Production readiness regression tests (health, WAL, deduplication, Gmail errors)."""

import logging.handlers

import pytest
from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.database import (
    enqueue_browser_command,
    get_active_browser_command,
    get_connection,
    init_db,
)
from backend.services import gmail_notifier
from backend.services.portal_monitor import _get_logger


@pytest.fixture()
def client(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    creds_dir = tmp_path / "credentials"
    creds_dir.mkdir(parents=True, exist_ok=True)
    token_file = creds_dir / "token.json"
    token_file.write_text('{"token":"secret-token","refresh_token":"secret-refresh"}', encoding="utf-8")

    monkeypatch.setenv("SABARI_MITRA_DATA_DIR", str(data_dir))
    monkeypatch.setenv("SABARI_MITRA_GMAIL_TOKEN", str(token_file))
    init_db()
    with TestClient(app_main.app) as c:
        yield c


def test_health_endpoint_checks_database_and_worker_status(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["monitor_status"] in ("STOPPED", "RUNNING", "PAUSED", "LOGIN_PAGE_AVAILABLE")
    assert "worker_running" in body
    assert "cooldown_until" in body


def test_sqlite_wal_mode_and_command_deduplication(client):
    with get_connection() as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"

    cmd_id = enqueue_browser_command("OPEN_PORTAL", {"target": "login"})
    assert get_active_browser_command("OPEN_PORTAL") == cmd_id
    assert get_active_browser_command("CHECK_AVAILABILITY") is None


def test_rotating_file_handler_configured(client):
    logger = _get_logger()
    assert any(isinstance(h, logging.handlers.RotatingFileHandler) for h in logger.handlers)


def test_gmail_access_not_configured_and_refresh_error_handled_safely(client, monkeypatch):
    def fake_access_not_configured(_r, _s, _b):
        raise RuntimeError(
            "HttpError 403: Gmail API has not been used in project 123 (accessNotConfigured)"
        )

    monkeypatch.setattr(gmail_notifier, "_send_via_gmail_api", fake_access_not_configured)
    res1 = gmail_notifier.send_gmail_notification("user@example.com")
    assert res1.sent is False
    assert "accessNotConfigured" in res1.message
    assert "secret-token" not in res1.message

    class RefreshError(Exception):
        pass

    def fake_refresh_err(_r, _s, _b):
        raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(gmail_notifier, "_send_via_gmail_api", fake_refresh_err)
    res2 = gmail_notifier.send_gmail_notification("user@example.com")
    assert res2.sent is False
    assert "Reconnect Gmail" in res2.message
    assert "secret-refresh" not in res2.message

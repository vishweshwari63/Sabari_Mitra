"""Tests for Gmail API Desktop App OAuth2 integration."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.database import init_db
from backend.services import gmail_notifier


@pytest.fixture()
def client(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    creds_dir = tmp_path / "credentials"
    creds_dir.mkdir(parents=True, exist_ok=True)
    creds_file = creds_dir / "gmail-oauth-client.json"
    creds_file.write_text('{"installed":{"client_id":"test"}}', encoding="utf-8")
    token_file = creds_dir / "token.json"

    monkeypatch.setenv("SABARI_MITRA_DATA_DIR", str(data_dir))
    monkeypatch.setenv("SABARI_MITRA_GMAIL_CREDS", str(creds_file))
    monkeypatch.setenv("SABARI_MITRA_GMAIL_TOKEN", str(token_file))
    init_db()

    with TestClient(app_main.app) as c:
        yield c, creds_file, token_file


def test_google_status_connect_test_and_disconnect(client, monkeypatch):
    c, creds_file, token_file = client

    # Initially disconnected
    s0 = c.get("/api/monitor/google/status").json()
    assert s0["client_configured"] is True
    assert s0["connected"] is False
    assert s0["token_exists"] is False
    assert s0["scope"] == "https://www.googleapis.com/auth/gmail.send"

    # Mock InstalledAppFlow for Desktop App OAuth2
    captured = {}

    class FakeCreds:
        valid = True
        expired = False
        refresh_token = "fake-refresh"

        def to_json(self):
            return '{"token":"fake-access","refresh_token":"fake-refresh"}'

    class FakeFlow:
        def run_local_server(self, port=0, open_browser=True, timeout_seconds=None):
            captured["port"] = port
            captured["open_browser"] = open_browser
            captured["timeout_seconds"] = timeout_seconds
            return FakeCreds()

    from google_auth_oauthlib import flow as oauth_flow

    def fake_from_secrets(path, scopes):
        captured["creds_path"] = path
        captured["scopes"] = scopes
        return FakeFlow()

    monkeypatch.setattr(oauth_flow.InstalledAppFlow, "from_client_secrets_file", fake_from_secrets)
    monkeypatch.setattr(gmail_notifier, "_load_and_refresh_credentials", lambda: FakeCreds())

    res_conn = c.post("/api/monitor/google/connect")
    assert res_conn.status_code == 200
    assert res_conn.json()["connected"] is True
    assert token_file.exists()
    assert captured["creds_path"] == str(creds_file)
    assert captured["scopes"] == ["https://www.googleapis.com/auth/gmail.send"]
    assert captured["port"] == 0
    assert captured["open_browser"] is True
    assert captured["timeout_seconds"] == 120

    # Test email endpoint
    monkeypatch.setattr(
        gmail_notifier,
        "_send_via_gmail_api",
        lambda recipient, subject, body: gmail_notifier.EmailDeliveryResult(
            True, "gmail_oauth2", f"Sent to {recipient}"
        ),
    )
    res_test = c.post(
        "/api/monitor/google/test-email",
        json={"recipient_email": "devotee@example.com"},
    )
    assert res_test.status_code == 200
    assert res_test.json()["sent"] is True
    assert res_test.json()["method"] == "gmail_oauth2"

    # Disconnect deletes token.json
    res_disc = c.post("/api/monitor/google/disconnect")
    assert res_disc.status_code == 200
    assert res_disc.json()["connected"] is False
    assert not token_file.exists()


def test_google_connect_handles_denied_consent_and_missing_client(client, monkeypatch):
    c, creds_file, _ = client

    from google_auth_oauthlib import flow as oauth_flow

    class DeniedFlow:
        def run_local_server(self, port=0, open_browser=True, timeout_seconds=None):
            raise RuntimeError("access_denied: user denied consent")

    monkeypatch.setattr(
        oauth_flow.InstalledAppFlow,
        "from_client_secrets_file",
        lambda _p, _s: DeniedFlow(),
    )
    res_denied = c.post("/api/monitor/google/connect")
    assert res_denied.status_code == 403

    # Missing client JSON -> 404
    creds_file.unlink()
    res_missing = c.post("/api/monitor/google/connect")
    assert res_missing.status_code == 404


def test_gitignore_excludes_credentials_and_tokens():
    gitignore = Path(".gitignore").read_text(encoding="utf-8")
    assert "backend/credentials/" in gitignore
    assert "*token*.json" in gitignore

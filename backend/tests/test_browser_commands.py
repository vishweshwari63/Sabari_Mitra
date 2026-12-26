"""Integration tests for SQLite browser_commands and PersistentBrowserManager worker flow."""

import pytest
from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.database import (
    claim_browser_command,
    enqueue_browser_command,
    get_browser_command,
    init_db,
    recover_processing_browser_commands,
)
from backend.services.availability_checker import get_persisted_availability
from backend.services.browser_manager import BrowserSnapshot
from backend.services.monitor_worker import (
    _probe_via_persistent_browser,
    process_browser_command,
)


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("SABARI_MITRA_DATA_DIR", str(tmp_path))
    init_db()
    return tmp_path


class FakePersistentBrowser:
    def __init__(self, *, running: bool = True):
        self.is_running = running
        self.calls = []

    def open_login_portal(self) -> BrowserSnapshot:
        self.calls.append("open_login_portal")
        return BrowserSnapshot(
            http_status=200,
            page_title="Sabarimala Virtual-Q Login",
            visible_text="Sabarimala Virtual-Q Login Sign In",
            has_password_input=True,
            has_login_controls=True,
            final_url="https://sabarimalaonline.org/#/login",
        )

    def inspect_login_portal(self) -> BrowserSnapshot:
        self.calls.append("inspect_login_portal")
        return BrowserSnapshot(
            http_status=200,
            page_title="Sabarimala Virtual-Q Login",
            visible_text="Sabarimala Virtual-Q Login Sign In",
            has_password_input=True,
            has_login_controls=True,
            final_url="https://sabarimalaonline.org/#/login",
        )

    def check_availability_page(self) -> BrowserSnapshot:
        self.calls.append("check_availability_page")
        return BrowserSnapshot(
            http_status=200,
            page_title="Sabarimala Darshan Availability",
            visible_text="2026-12-29 04:00 AM - 05:00 AM 05:00 AM - 06:00 AM",
            has_password_input=False,
            has_login_controls=False,
            final_url="https://sabarimalaonline.org/#/darshan",
        )

    def close(self) -> None:
        self.calls.append("close")
        self.is_running = False


def test_browser_command_atomic_claim_and_recovery(isolated_db):
    cmd_id = enqueue_browser_command("OPEN_PORTAL", {"target": "login"})
    claimed = claim_browser_command()
    assert claimed is not None
    assert claimed["id"] == cmd_id
    assert claimed["status"] == "PENDING"

    # Second claim must return None (atomic)
    assert claim_browser_command() is None

    # Simulate worker crash while PROCESSING -> recover_processing_browser_commands requeues it
    recovered = recover_processing_browser_commands()
    assert recovered == 1
    reclaimed = claim_browser_command()
    assert reclaimed is not None
    assert reclaimed["id"] == cmd_id


def test_worker_processes_open_availability_and_close_commands(isolated_db):
    browser = FakePersistentBrowser()

    # 1. OPEN_PORTAL
    open_id = enqueue_browser_command("OPEN_PORTAL", {"target": "login"})
    process_browser_command(claim_browser_command(), browser)
    open_res = get_browser_command(open_id)
    assert open_res["status"] == "COMPLETED"
    assert open_res["result"]["portal_state"] == "LOGIN_READY"
    assert "visible_text" not in open_res["result"]["snapshot"]

    # 2. CHECK_AVAILABILITY updates portal_availability in SQLite
    avail_id = enqueue_browser_command("CHECK_AVAILABILITY", {})
    process_browser_command(claim_browser_command(), browser)
    avail_res = get_browser_command(avail_id)
    assert avail_res["status"] == "COMPLETED"
    assert avail_res["result"]["availability_state"] == "AVAILABLE"
    persisted = get_persisted_availability()
    assert persisted["availability_state"] == "AVAILABLE"
    assert persisted["available_dates"][0]["date"] == "2026-12-29"

    # 3. CLOSE_BROWSER
    close_id = enqueue_browser_command("CLOSE_BROWSER", {})
    process_browser_command(claim_browser_command(), browser)
    close_res = get_browser_command(close_id)
    assert close_res["status"] == "COMPLETED"
    assert browser.is_running is False


def test_monitoring_inspects_active_persistent_browser_without_disrupting_login():
    browser = FakePersistentBrowser(running=True)
    probe = _probe_via_persistent_browser(browser)
    assert probe.state == "LOGIN_READY"
    assert browser.calls == ["inspect_login_portal"]


def test_close_browser_endpoint(isolated_db, monkeypatch):
    monkeypatch.setattr(
        app_main,
        "_dispatch_browser_command",
        lambda cmd, args=None, timeout_seconds=15.0: {"message": f"Executed {cmd}"},
    )
    with TestClient(app_main.app) as c:
        res = c.post("/api/browser/close")
        assert res.status_code == 200
        assert res.json()["closed"] is True

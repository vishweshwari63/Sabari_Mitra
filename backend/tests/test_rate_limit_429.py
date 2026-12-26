"""Tests for HTTP 429 safe recovery, shared cooldown, and restart persistence."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.database import (
    claim_browser_command,
    enqueue_browser_command,
    get_browser_command,
    init_db,
    set_portal_cooldown,
)
from backend.services.browser_manager import BrowserSnapshot
from backend.services.gmail_notifier import EmailDeliveryResult
from backend.services.monitor_worker import process_browser_command
from backend.services.portal_monitor import (
    DEFAULT_INTERVAL_SECONDS,
    RATE_LIMIT_STATUS_MESSAGE,
    PortalMonitorService,
    PortalProbeResult,
    compute_next_delay_seconds,
    get_monitor_state_dict,
)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SABARI_MITRA_DATA_DIR", str(tmp_path))
    init_db()
    monkeypatch.setattr(app_main, "_ensure_worker_running", lambda: None)
    with TestClient(app_main.app) as c:
        yield c


def test_http_429_with_retry_after_pauses_automatic_retries(client):
    now = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
    svc = PortalMonitorService(
        probe_fn=lambda _u: PortalProbeResult(
            state="RATE_LIMITED",
            http_status=429,
            page_title="429 Too Many Requests",
            retry_after_seconds=1800,
            error_category="RATE_LIMITED",
        ),
        now_fn=lambda: now,
        jitter_fn=lambda _a, _b: 0,
    )
    svc.start("devotee@example.com")
    state = svc.run_single_check()

    assert state["status"] == "PAUSED"
    assert state["last_state"] == "RATE_LIMITED"
    assert state["last_http_status"] == 429
    assert state["last_error_category"] == RATE_LIMIT_STATUS_MESSAGE
    assert state["cooldown_until"] == (now + timedelta(seconds=1800)).isoformat()


def test_http_429_without_retry_after_uses_exponential_backoff_with_jitter(client):
    d1 = compute_next_delay_seconds(1, retry_after_seconds=None, jitter_fn=lambda _a, _b: 45)
    d2 = compute_next_delay_seconds(2, retry_after_seconds=None, jitter_fn=lambda _a, _b: 45)
    d3 = compute_next_delay_seconds(3, retry_after_seconds=None, jitter_fn=lambda _a, _b: 45)

    assert d1 == DEFAULT_INTERVAL_SECONDS + 45
    assert d2 == DEFAULT_INTERVAL_SECONDS * 2 + 45
    assert d3 == DEFAULT_INTERVAL_SECONDS * 4 + 45

    now = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
    svc = PortalMonitorService(
        probe_fn=lambda _u: PortalProbeResult(
            state="RATE_LIMITED",
            http_status=429,
            page_title="429",
            retry_after_seconds=None,
            error_category="RATE_LIMITED",
        ),
        now_fn=lambda: now,
        jitter_fn=lambda _a, _b: 60,
    )
    svc.start("devotee@example.com")
    state = svc.run_single_check()
    assert state["status"] == "PAUSED"
    assert state["cooldown_until"] == (
        now + timedelta(seconds=DEFAULT_INTERVAL_SECONDS + 60)
    ).isoformat()


def test_worker_restart_while_cooldown_active_preserves_backoff(client):
    now = [datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)]
    probes = [0]

    def probe_429(_u):
        probes[0] += 1
        return PortalProbeResult("RATE_LIMITED", 429, "429", 900, "RATE_LIMITED")

    svc1 = PortalMonitorService(probe_fn=probe_429, now_fn=lambda: now[0])
    svc1.start("devotee@example.com")
    svc1.run_single_check()
    assert probes[0] == 1

    # Simulate worker restart + attempt to start/resume while cooldown is active
    init_db()
    svc2 = PortalMonitorService(probe_fn=probe_429, now_fn=lambda: now[0])
    resumed = svc2.resume()
    assert resumed["cooldown_until"] is not None
    svc2.run_single_check()
    # Must NOT probe during active cooldown
    assert probes[0] == 1


def test_manual_refresh_during_cooldown_is_blocked_and_never_fully_booked(client, monkeypatch):
    future_iso = (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat()
    set_portal_cooldown(future_iso)

    called = {"avail": False, "portal": False}
    monkeypatch.setattr(
        app_main,
        "check_official_availability",
        lambda: called.__setitem__("avail", True),
    )
    monkeypatch.setattr(
        app_main,
        "launch_official_portal",
        lambda _u: called.__setitem__("portal", True),
    )

    avail = client.post("/api/availability/check").json()
    assert avail["availability_state"] == "TEMPORARILY UNAVAILABLE"
    assert avail["http_status"] == 429
    assert RATE_LIMIT_STATUS_MESSAGE in avail["message"]
    assert called["avail"] is False

    portal = client.post("/api/portal/open", json={"batch_number": 1, "target": "login"}).json()
    assert portal["launched"] is False
    assert portal["portal_state"] == "RATE_LIMITED_429"
    assert portal["http_status"] == 429
    assert called["portal"] is False


def test_multiple_queued_checks_during_cooldown_do_not_hit_browser(client):
    future_iso = (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat()
    set_portal_cooldown(future_iso)

    class GuardedBrowser:
        def open_login_portal(self):
            raise AssertionError("open_login_portal must not be called during cooldown")

        def check_availability_page(self):
            raise AssertionError("check_availability_page must not be called during cooldown")

        def close(self):
            pass

    cmd1 = enqueue_browser_command("OPEN_PORTAL", {"target": "login"})
    cmd2 = enqueue_browser_command("CHECK_AVAILABILITY", {})
    browser = GuardedBrowser()

    process_browser_command(claim_browser_command(), browser)
    process_browser_command(claim_browser_command(), browser)

    r1 = get_browser_command(cmd1)
    r2 = get_browser_command(cmd2)
    assert r1["status"] == "FAILED"
    assert r2["status"] == "FAILED"
    assert RATE_LIMIT_STATUS_MESSAGE in r1["error_message"]
    assert RATE_LIMIT_STATUS_MESSAGE in r2["error_message"]


def test_recovery_after_cooldown_expires(client):
    now = [datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)]
    step = [0]

    def probe_fn(_u):
        step[0] += 1
        if step[0] == 1:
            return PortalProbeResult("RATE_LIMITED", 429, "429", 600, "RATE_LIMITED")
        return PortalProbeResult("LOGIN_READY", 200, "Sabarimala Login", None, None)

    svc = PortalMonitorService(
        probe_fn=probe_fn,
        notify_fn=lambda _r: EmailDeliveryResult(True, "gmail_oauth2", "Sent"),
        now_fn=lambda: now[0],
    )
    svc.start("devotee@example.com")
    s1 = svc.run_single_check()
    assert s1["status"] == "PAUSED"
    assert s1["cooldown_until"] is not None

    # Advance past 600s cooldown and resume
    now[0] += timedelta(seconds=601)
    svc.resume()
    s2 = svc.run_single_check()
    assert s2["status"] == "LOGIN_PAGE_AVAILABLE"
    assert s2["last_state"] == "LOGIN_READY"
    assert s2["cooldown_until"] is None
    assert get_monitor_state_dict()["notification_sent"] is True

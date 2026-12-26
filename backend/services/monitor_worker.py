"""Standalone SABARI MITRA worker.

Owns the persistent Chrome browser and processes SQLite browser commands.
Also preserves the existing portal-monitor scheduling and reuses the persistent
browser context so monitoring never launches conflicting browsers or skips checks.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import time
from datetime import datetime, timezone

from backend.app.config import SABARIMALA_DARSHAN_URL, SABARIMALA_LOGIN_URL
from backend.app.database import (
    claim_browser_command,
    complete_browser_command,
    fail_browser_command,
    get_active_cooldown,
    get_connection,
    init_db,
    recover_processing_browser_commands,
    utc_now_iso,
)
from backend.app.portal_recovery import classify_portal_response
from backend.services.availability_checker import (
    classify_availability_response,
    extract_dates_and_slots,
    save_availability_result,
)
from backend.services.browser_manager import PersistentBrowserManager
from backend.services.portal_monitor import (
    RATE_LIMIT_STATUS_MESSAGE,
    PortalMonitorService,
    PortalProbeResult,
    acquire_worker_lock,
    detect_login_page_state,
    get_monitor_state_dict,
    record_rate_limit,
    release_worker_lock,
)

_shutdown_requested = False


def _handle_signal(_signum, _frame) -> None:
    global _shutdown_requested
    _shutdown_requested = True


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _safe_snapshot(snapshot) -> dict:
    """Return only non-sensitive browser diagnostics.

    Never persist page text, cookies, credentials, or authentication tokens.
    """
    return {
        "http_status": snapshot.http_status,
        "page_title": snapshot.page_title[:200],
        "has_password_input": snapshot.has_password_input,
        "has_login_controls": snapshot.has_login_controls,
        "final_url": snapshot.final_url,
    }


def process_browser_command(
    command: dict,
    browser: PersistentBrowserManager,
) -> None:
    """Execute one claimed command and persist its result."""
    command_id = command["id"]
    command_name = command["command"]
    raw_args = command.get("arguments_json") or "{}"
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
    except Exception:
        args = {}

    try:
        if command_name in ("OPEN_PORTAL", "CHECK_AVAILABILITY"):
            cooldown = get_active_cooldown()
            if cooldown is not None:
                fail_browser_command(
                    command_id,
                    f"{RATE_LIMIT_STATUS_MESSAGE} Next permitted check at {cooldown}.",
                )
                return

        if command_name == "OPEN_PORTAL":
            target = args.get("target", "login")
            if target == "darshan":
                snapshot = browser.check_availability_page()
            else:
                snapshot = browser.open_login_portal()

            if snapshot.http_status == 429:
                record_rate_limit(retry_after_seconds=snapshot.retry_after_seconds)

            portal_state = classify_portal_response(
                snapshot.http_status,
                snapshot.page_title,
                snapshot.visible_text,
                has_login_controls=snapshot.has_login_controls,
            )
            result = {
                "message": (
                    RATE_LIMIT_STATUS_MESSAGE
                    if snapshot.http_status == 429
                    else f"Opened {snapshot.final_url or SABARIMALA_LOGIN_URL} in dedicated Chrome."
                ),
                "portal_state": portal_state,
                "snapshot": _safe_snapshot(snapshot),
            }

        elif command_name == "CHECK_AVAILABILITY":
            snapshot = browser.check_availability_page()
            if snapshot.http_status == 429:
                record_rate_limit(retry_after_seconds=snapshot.retry_after_seconds)

            parsed_dates = extract_dates_and_slots(snapshot.visible_text)
            avail_result = classify_availability_response(
                http_status=snapshot.http_status,
                page_title=snapshot.page_title,
                visible_text=snapshot.visible_text,
                parsed_dates=parsed_dates,
                source_url=snapshot.final_url or SABARIMALA_DARSHAN_URL,
            )
            saved_avail = save_availability_result(avail_result)
            result = {
                "message": avail_result.message,
                "availability_state": saved_avail["availability_state"],
                "available_dates": saved_avail["available_dates"],
                "snapshot": _safe_snapshot(snapshot),
            }

        elif command_name == "CLOSE_BROWSER":
            browser.close()
            result = {"message": "Dedicated Chrome browser closed."}

        else:
            raise ValueError("Unsupported browser command.")

        complete_browser_command(command_id, result)
        print(f"Browser command {command_id} completed: {command_name}", flush=True)

    except Exception as exc:
        safe_error = f"Browser operation failed ({type(exc).__name__})."
        fail_browser_command(command_id, safe_error)
        print(f"Browser command {command_id} failed: {type(exc).__name__}", flush=True)


def _probe_via_persistent_browser(browser: PersistentBrowserManager) -> PortalProbeResult:
    """Monitor check using the single persistent Chrome session without disrupting login."""
    try:
        if browser.is_running:
            snapshot = browser.inspect_login_portal()
        else:
            snapshot = browser.open_login_portal()

        state = detect_login_page_state(
            http_status=snapshot.http_status,
            page_title=snapshot.page_title,
            visible_text=snapshot.visible_text,
            navigation_completed=True,
            login_form_visible=snapshot.has_password_input,
            login_controls_present=snapshot.has_login_controls,
        )
        return PortalProbeResult(
            state=state,
            http_status=snapshot.http_status,
            page_title=snapshot.page_title,
            retry_after_seconds=snapshot.retry_after_seconds,
            error_category=None if state == "LOGIN_READY" else state,
        )
    except Exception as exc:
        state = detect_login_page_state(
            http_status=None,
            page_title=None,
            visible_text=None,
            navigation_completed=False,
            error_message=f"{type(exc).__name__}: {exc}",
        )
        return PortalProbeResult(
            state=state,
            http_status=None,
            page_title=None,
            retry_after_seconds=None,
            error_category=f"{state} ({type(exc).__name__})",
        )


def run_worker_loop(poll_interval_seconds: int = 2) -> int:
    """Run the command processor and monitor scheduler using one persistent browser."""
    init_db()

    if not acquire_worker_lock():
        print("Another SABARI MITRA monitor worker is already running. Exiting.", flush=True)
        return 1

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    browser = PersistentBrowserManager()
    service = PortalMonitorService(
        probe_fn=lambda _url: _probe_via_persistent_browser(browser)
    )

    try:
        recovered = recover_processing_browser_commands()
        if recovered:
            print(f"Recovered {recovered} interrupted browser command(s).", flush=True)

        while not _shutdown_requested:
            with get_connection() as conn:
                conn.execute(
                    """
                    UPDATE monitor_state
                    SET worker_heartbeat_at = ?,
                        updated_at = ?
                    WHERE id = 1
                    """,
                    (utc_now_iso(), utc_now_iso()),
                )

            command = claim_browser_command()
            if command is not None:
                process_browser_command(command, browser)

            state = get_monitor_state_dict()
            now = datetime.now(timezone.utc)

            if state["status"] == "RUNNING":
                next_check = _parse_iso(state.get("next_check_at"))
                if next_check is None or now >= next_check:
                    service.run_single_check()

            elif (
                state["status"] == "LOGIN_PAGE_AVAILABLE"
                and not state["notification_sent"]
            ):
                next_email = _parse_iso(state.get("notification_next_retry_at"))
                if next_email is None or now >= next_email:
                    service.attempt_pending_notification()

            for _ in range(poll_interval_seconds):
                if _shutdown_requested:
                    break
                time.sleep(1)

    finally:
        try:
            browser.close()
        except Exception:
            pass
        release_worker_lock(os.getpid())
        print("SABARI MITRA worker stopped.", flush=True)

    return 0


if __name__ == "__main__":
    sys.exit(run_worker_loop())

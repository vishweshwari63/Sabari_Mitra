"""Visible browser launcher for the official Sabarimala Virtual-Q portal.

Strictly opens https://sabarimalaonline.org/#/login (or #/darshan) in a visible
Chromium window via Playwright and passively classifies the loaded page state
using HTTP response status, page title, and visible page content.

Does NOT automate login, OTP, CAPTCHA, form filling, profile selection,
script injection, proxy rotation, fingerprint spoofing, or booking submission.
"""

import threading
from dataclasses import dataclass
from typing import Optional

from .config import SABARIMALA_LOGIN_URL
from .portal_recovery import PortalState, classify_portal_response

_lock = threading.Lock()
_active_browsers: list[tuple[object, object]] = []


@dataclass
class PortalLaunchResult:
    launched: bool
    portal_state: PortalState
    http_status: Optional[int]
    page_title: Optional[str]
    message: str


def _user_message_for_state(state: PortalState, url: str) -> str:
    if state == "LOGIN_READY":
        return (
            f"Portal Accessible: {url} is open in a visible Chromium window. "
            "Please log in and complete OTP/CAPTCHA manually."
        )
    if state == "CLOUDFRONT_403":
        return (
            "Temporary access denied (CloudFront 403). All booking interactions have been "
            "stopped and your local pilgrim batches & booking details are preserved."
        )
    if state == "RATE_LIMITED_429":
        return (
            "Portal is currently rate-limiting requests (HTTP 429). "
            "Your local booking preparation is preserved; please wait before retrying."
        )
    if state == "SERVER_ERROR":
        return (
            "The official portal returned a temporary server error (5xx). "
            "Your local booking details are preserved."
        )
    if state == "NETWORK_ERROR":
        return (
            "Network error while connecting to the official portal. "
            "Check your internet connection and retry when ready."
        )
    if state == "PAGE_LOADING":
        return (
            "The official portal is still loading or timed out before rendering. "
            "Your local booking details are preserved."
        )
    return (
        "Could not verify the official portal login page (unexpected response). "
        "Your local booking details are preserved."
    )


def launch_official_portal(url: str = SABARIMALA_LOGIN_URL) -> PortalLaunchResult:
    """Launch a visible Playwright Chromium browser at the official portal URL.

    Keeps the browser open for manual user login when LOGIN_READY. If CloudFront
    403 or an error state is detected, closes the blocked window and reports the
    detected state so the user can use controlled recovery.
    """
    ready_event = threading.Event()
    result_holder: list[Optional[PortalLaunchResult]] = [None]

    def _run_browser() -> None:
        playwright = None
        browser = None
        try:
            from playwright.sync_api import sync_playwright

            playwright = sync_playwright().start()
            browser = playwright.chromium.launch(headless=False)
            page = browser.new_page()

            response = page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=60000,
            )
            page.wait_for_timeout(3000)

            http_status = response.status if response is not None else None
            try:
                page_title = page.title()
            except Exception:
                page_title = None

            try:
                visible_text = page.inner_text("body")
            except Exception:
                visible_text = ""

            try:
                has_login_controls = (
                    page.locator("input[type='password']").count() > 0
                    or page.locator("input").count() > 0
                )
            except Exception:
                has_login_controls = False

            state = classify_portal_response(
                http_status,
                page_title,
                visible_text,
                has_login_controls=has_login_controls,
            )
            msg = _user_message_for_state(state, url)

            if state != "LOGIN_READY":
                browser.close()
                playwright.stop()
                result_holder[0] = PortalLaunchResult(
                    launched=False,
                    portal_state=state,
                    http_status=http_status,
                    page_title=page_title,
                    message=msg,
                )
                ready_event.set()
                return

            with _lock:
                _active_browsers.append((playwright, browser))

            result_holder[0] = PortalLaunchResult(
                launched=True,
                portal_state=state,
                http_status=http_status,
                page_title=page_title,
                message=msg,
            )
            ready_event.set()

            # Keep thread alive while user interacts manually with the browser window
            while browser.is_connected():
                page.wait_for_timeout(1000)

            browser.close()
            playwright.stop()
        except Exception as exc:  # pragma: no cover - runtime browser guard
            state = classify_portal_response(
                None,
                None,
                None,
                error_message=f"{type(exc).__name__}: {exc}",
            )
            result_holder[0] = PortalLaunchResult(
                launched=False,
                portal_state=state,
                http_status=None,
                page_title=None,
                message=_user_message_for_state(state, url),
            )
            try:
                if browser is not None:
                    browser.close()
            except Exception:
                pass
            try:
                if playwright is not None:
                    playwright.stop()
            except Exception:
                pass
            ready_event.set()

    thread = threading.Thread(target=_run_browser, daemon=True)
    thread.start()
    ready_event.wait(timeout=65)

    if result_holder[0] is not None:
        return result_holder[0]

    return PortalLaunchResult(
        launched=False,
        portal_state="PAGE_LOADING",
        http_status=None,
        page_title=None,
        message=_user_message_for_state("PAGE_LOADING", url),
    )

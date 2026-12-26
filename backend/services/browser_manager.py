
"""Persistent visible Chrome manager for SABARI MITRA.

This module must be owned by one worker process.
Never share Playwright objects between processes or threads.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from playwright.sync_api import (
    BrowserContext,
    Page,
    Playwright,
    sync_playwright,
)

from backend.app.config import (
    SABARIMALA_LOGIN_URL,
    SABARIMALA_DARSHAN_URL,
    get_data_dir,
)
from backend.services.portal_monitor import parse_retry_after


@dataclass
class BrowserSnapshot:
    http_status: Optional[int]
    page_title: str
    visible_text: str
    has_password_input: bool
    has_login_controls: bool
    final_url: str
    retry_after_seconds: Optional[int] = None


class PersistentBrowserManager:
    """Owns one persistent Chrome context and its portal tabs."""

    def __init__(self) -> None:
        self._playwright: Optional[Playwright] = None
        self._context: Optional[BrowserContext] = None
        self._login_page: Optional[Page] = None
        self._availability_page: Optional[Page] = None

        self._profile_dir = (
            Path(get_data_dir()) / "sabari_chrome_profile"
        )

    @property
    def is_running(self) -> bool:
        return (
            self._context is not None
            and self._login_page is not None
            and not self._login_page.is_closed()
        )

    def start(self) -> None:
        """Start the dedicated visible Chrome profile once."""

        if self._context is not None:
            try:
                if self._login_page and not self._login_page.is_closed():
                    return
            except Exception:
                pass

            self.close()

        self._profile_dir.mkdir(parents=True, exist_ok=True)

        self._playwright = sync_playwright().start()

        try:
            last_exc = None
            for channel in ("chrome", "msedge", None):
                try:
                    kwargs = {
                        "user_data_dir": str(self._profile_dir),
                        "headless": False,
                        "no_viewport": True,
                        "timeout": 30000,
                    }
                    if channel:
                        kwargs["channel"] = channel
                    self._context = self._playwright.chromium.launch_persistent_context(**kwargs)
                    break
                except Exception as exc:
                    last_exc = exc
                    continue

            if self._context is None:
                raise last_exc or RuntimeError("Chrome browser could not be started.")

            pages = self._context.pages

            self._login_page = pages[0] if pages else self._context.new_page()

            self._login_page.set_default_navigation_timeout(60000)
            self._login_page.set_default_timeout(15000)

        except Exception:
            self.close()
            raise

    def _require_context(self) -> BrowserContext:
        if self._context is None:
            self.start()

        if self._context is None:
            raise RuntimeError("Chrome browser could not be started.")

        return self._context

    def _snapshot(self, page: Page, response) -> BrowserSnapshot:
        """Read visible page diagnostics without saving sensitive content."""

        try:
            title = page.title()
        except Exception:
            title = ""

        try:
            visible_text = page.locator("body").inner_text(timeout=10000)
        except Exception:
            visible_text = ""

        try:
            password_visible = (
                page.locator("input[type='password']:visible").count() > 0
            )
        except Exception:
            password_visible = False

        try:
            input_count = page.locator(
                "input:visible"
            ).count()

            button_count = page.locator(
                "button:visible"
            ).count()

            form_count = page.locator(
                "form:visible"
            ).count()

            login_controls = (
                password_visible
                and input_count >= 1
                and (button_count > 0 or form_count > 0)
            )
        except Exception:
            login_controls = False

        retry_after_seconds = None
        if response is not None:
            try:
                headers = {k.lower(): v for k, v in response.headers.items()}
                retry_after_seconds = parse_retry_after(headers.get("retry-after"))
            except Exception:
                retry_after_seconds = None

        return BrowserSnapshot(
            http_status=response.status if response else None,
            page_title=title,
            visible_text=visible_text,
            has_password_input=password_visible,
            has_login_controls=login_controls,
            final_url=page.url,
            retry_after_seconds=retry_after_seconds,
        )

    def open_login_portal(self) -> BrowserSnapshot:
        """Open the official login page in the persistent login tab."""
        for attempt in range(2):
            try:
                context = self._require_context()
                if self._login_page is None or self._login_page.is_closed():
                    self._login_page = context.new_page()
                response = self._login_page.goto(
                    SABARIMALA_LOGIN_URL,
                    wait_until="domcontentloaded",
                    timeout=60000,
                )
                self._login_page.wait_for_timeout(3000)
                return self._snapshot(self._login_page, response)
            except Exception:
                if attempt == 0:
                    self.close()
                    continue
                raise

    def inspect_login_portal(self) -> BrowserSnapshot:
        """Inspect the existing login tab without navigating or refreshing it."""

        self._require_context()

        if self._login_page is None or self._login_page.is_closed():
            return self.open_login_portal()

        return self._snapshot(self._login_page, None)

    def check_availability_page(self) -> BrowserSnapshot:
        """Open the darshan page in a separate tab in the same session."""
        for attempt in range(2):
            try:
                context = self._require_context()
                if (
                    self._availability_page is None
                    or self._availability_page.is_closed()
                ):
                    self._availability_page = context.new_page()
                response = self._availability_page.goto(
                    SABARIMALA_DARSHAN_URL,
                    wait_until="domcontentloaded",
                    timeout=60000,
                )
                self._availability_page.wait_for_timeout(3000)
                return self._snapshot(self._availability_page, response)
            except Exception:
                if attempt == 0:
                    self.close()
                    continue
                raise

    def close(self) -> None:
        """Close the dedicated browser cleanly."""

        if self._context is not None:
            try:
                self._context.close()
            except Exception:
                pass

        self._context = None
        self._login_page = None
        self._availability_page = None

        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass

        self._playwright = None

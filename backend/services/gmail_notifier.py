"""Gmail notification and Desktop OAuth2 service for SABARI MITRA.

Supports:
1. Gmail API with Desktop App OAuth2 (InstalledAppFlow) reading
   backend/credentials/gmail-oauth-client.json and storing token in
   backend/credentials/token.json.
2. Gmail SMTP fallback using a Google App Password in environment variables:
   - SABARI_MITRA_GMAIL_SENDER
   - SABARI_MITRA_GMAIL_APP_PASSWORD

Never hardcodes credentials, never logs OAuth secrets/access tokens/passwords,
and never includes pilgrim personal information in notification emails.
"""

from __future__ import annotations

import base64
import logging
import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Optional

from backend.app.config import (
    SABARIMALA_LOGIN_URL,
    get_gmail_credentials_path,
    get_gmail_token_path,
)

logger = logging.getLogger("sabari_mitra.gmail")

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

LOGIN_AVAILABLE_SUBJECT = "SABARI MITRA - Sabarimala Login Page Available"
LOGIN_AVAILABLE_BODY = f"""SABARI MITRA has detected that the official Sabarimala login page is accessible.

You can now open the official portal and continue your Virtual-Q booking.

Portal:
{SABARIMALA_LOGIN_URL}

Monitoring has been paused after successful detection.

Please log in manually and complete OTP/CAPTCHA verification yourself.
"""

TEST_EMAIL_SUBJECT = "SABARI MITRA - Test Gmail Notification"
TEST_EMAIL_BODY = """This is a test notification from SABARI MITRA.

Your local Gmail API OAuth2 notification configuration is working.

No pilgrim personal information is ever included in monitoring alerts.
"""


@dataclass
class EmailDeliveryResult:
    sent: bool
    method: str
    message: str


@dataclass
class GmailConnectionStatus:
    client_configured: bool
    connected: bool
    token_exists: bool
    token_valid: bool
    expired: bool
    has_refresh_token: bool
    scope: str
    status_message: str


def resolve_recipient(recipient_email: Optional[str]) -> Optional[str]:
    """Return configured recipient email from argument or environment variable."""
    candidate = (recipient_email or os.environ.get("SABARI_MITRA_NOTIFY_EMAIL") or "").strip()
    return candidate or None


def _build_message(recipient: str, subject: str, body: str, sender: Optional[str] = None) -> EmailMessage:
    msg = EmailMessage()
    msg["To"] = recipient
    if sender:
        msg["From"] = sender
    msg["Subject"] = subject
    msg.set_content(body)
    return msg


def _load_and_refresh_credentials():
    """Load credentials from token.json and refresh if expired and refresh_token exists."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_path = get_gmail_token_path()
    if not token_path.exists():
        return None

    creds = Credentials.from_authorized_user_file(str(token_path), GMAIL_SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def get_gmail_connection_status() -> GmailConnectionStatus:
    """Return current Desktop OAuth2 Gmail connection status without exposing secrets."""
    creds_path = get_gmail_credentials_path()
    token_path = get_gmail_token_path()
    client_configured = creds_path.exists()
    token_exists = token_path.exists()

    if not token_exists:
        msg = (
            "Gmail not connected. Click 'Connect Gmail' to authorize."
            if client_configured
            else "Missing backend/credentials/gmail-oauth-client.json."
        )
        return GmailConnectionStatus(
            client_configured=client_configured,
            connected=False,
            token_exists=False,
            token_valid=False,
            expired=False,
            has_refresh_token=False,
            scope=GMAIL_SCOPES[0],
            status_message=msg,
        )

    try:
        creds = _load_and_refresh_credentials()
        valid = bool(creds and creds.valid)
        expired = bool(creds and creds.expired)
        has_refresh = bool(creds and creds.refresh_token)
        msg = (
            "Gmail connected via Desktop OAuth2."
            if valid
            else "Gmail token is expired or invalid. Please reconnect Gmail."
        )
        return GmailConnectionStatus(
            client_configured=client_configured,
            connected=valid,
            token_exists=True,
            token_valid=valid,
            expired=expired,
            has_refresh_token=has_refresh,
            scope=GMAIL_SCOPES[0],
            status_message=msg,
        )
    except Exception as exc:
        logger.warning("Gmail token check failed: %s", type(exc).__name__)
        return GmailConnectionStatus(
            client_configured=client_configured,
            connected=False,
            token_exists=True,
            token_valid=False,
            expired=True,
            has_refresh_token=False,
            scope=GMAIL_SCOPES[0],
            status_message=f"Token refresh failed ({type(exc).__name__}). Please reconnect Gmail.",
        )


def connect_gmail_oauth() -> GmailConnectionStatus:
    """Run Desktop App InstalledAppFlow to authorize Gmail send scope and save token."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds_path = get_gmail_credentials_path()
    token_path = get_gmail_token_path()

    if not creds_path.exists():
        raise FileNotFoundError(
            "OAuth client JSON not found at backend/credentials/gmail-oauth-client.json."
        )

    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), GMAIL_SCOPES)
        creds = flow.run_local_server(port=0, open_browser=True, timeout_seconds=120)
    except Exception as exc:
        err_name = type(exc).__name__
        err_text = str(exc).lower()
        logger.warning("Gmail OAuth2 flow did not complete: %s", err_name)
        if "access_denied" in err_text or "denied" in err_text:
            raise PermissionError("Google consent was denied by the user.") from exc
        if "connection" in err_text or "network" in err_text or "timeout" in err_text:
            raise ConnectionError("Network error during Google OAuth2 authorization.") from exc
        raise RuntimeError(f"Gmail OAuth2 authorization failed ({err_name}).") from exc

    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    logger.info("Gmail OAuth2 token saved locally.")
    return get_gmail_connection_status()


def disconnect_gmail_oauth() -> GmailConnectionStatus:
    """Delete locally stored Gmail OAuth2 token."""
    token_path = get_gmail_token_path()
    if token_path.exists():
        token_path.unlink()
        logger.info("Local Gmail OAuth2 token deleted.")
    return get_gmail_connection_status()


def _send_via_gmail_api(recipient: str, subject: str, body: str) -> EmailDeliveryResult:
    """Send email via Gmail API OAuth2 using locally stored token."""
    from googleapiclient.discovery import build

    token_path = get_gmail_token_path()
    creds_path = get_gmail_credentials_path()

    if not token_path.exists():
        if not creds_path.exists():
            raise FileNotFoundError(
                "Gmail OAuth2 token/credentials not found. Connect Gmail or configure SMTP env vars."
            )
        raise RuntimeError("Gmail is not connected. Click 'Connect Gmail' to authorize.")

    creds = _load_and_refresh_credentials()
    if not creds or not creds.valid:
        raise RuntimeError(
            "Gmail OAuth2 token is expired or invalid. Please reconnect Gmail."
        )

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    msg = _build_message(recipient, subject, body)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
    service.users().messages().send(userId="me", body={"raw": raw}).execute()

    return EmailDeliveryResult(
        sent=True,
        method="gmail_oauth2",
        message=f"Email sent via Gmail API (OAuth2) to {recipient}.",
    )


def _send_via_smtp(recipient: str, subject: str, body: str) -> EmailDeliveryResult:
    """Fallback: send email via Gmail SMTP using App Password from environment variables."""
    sender = (os.environ.get("SABARI_MITRA_GMAIL_SENDER") or "").strip()
    app_password = os.environ.get("SABARI_MITRA_GMAIL_APP_PASSWORD") or ""

    if not sender or not app_password:
        raise RuntimeError(
            "Gmail notification is not configured. Click 'Connect Gmail' to authorize "
            "Desktop OAuth2, or set SABARI_MITRA_GMAIL_SENDER and SABARI_MITRA_GMAIL_APP_PASSWORD."
        )

    msg = _build_message(recipient, subject, body, sender=sender)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
        server.login(sender, app_password)
        server.send_message(msg)

    return EmailDeliveryResult(
        sent=True,
        method="gmail_smtp",
        message=f"Email sent via Gmail SMTP to {recipient}.",
    )


def _classify_gmail_api_error(exc: Exception) -> str:
    """Return a safe, actionable error message without exposing tokens or secrets."""
    err_name = type(exc).__name__
    err_text = str(exc)
    if "accessNotConfigured" in err_text or "has not been used in project" in err_text:
        return (
            "Gmail API is not enabled in your Google Cloud project (accessNotConfigured). "
            "Enable the Gmail API in Google Cloud Console and retry."
        )
    if "RefreshError" in err_name or "invalid_grant" in err_text:
        return (
            "Gmail authorization expired or was revoked. "
            "Please click 'Reconnect Gmail' on the Portal Monitor page."
        )
    if "HttpError" in err_name:
        status = getattr(getattr(exc, "resp", None), "status", None)
        return f"Gmail API request failed (HTTP {status or 'error'})."
    return f"Gmail OAuth2 delivery failed ({err_name})."


def send_gmail_notification(
    recipient_email: Optional[str],
    *,
    subject: str = LOGIN_AVAILABLE_SUBJECT,
    body: str = LOGIN_AVAILABLE_BODY,
) -> EmailDeliveryResult:
    """Send notification using Gmail OAuth2 first, falling back to Gmail SMTP."""
    recipient = resolve_recipient(recipient_email)
    if not recipient:
        return EmailDeliveryResult(
            sent=False,
            method="none",
            message="No notification recipient email configured.",
        )

    token_path = get_gmail_token_path()
    if token_path.exists():
        try:
            return _send_via_gmail_api(recipient, subject, body)
        except Exception as exc:
            if os.environ.get("SABARI_MITRA_GMAIL_SENDER") and os.environ.get(
                "SABARI_MITRA_GMAIL_APP_PASSWORD"
            ):
                try:
                    return _send_via_smtp(recipient, subject, body)
                except Exception as smtp_exc:
                    return EmailDeliveryResult(
                        sent=False,
                        method="gmail_smtp",
                        message=f"Gmail delivery failed: {type(smtp_exc).__name__}",
                    )
            return EmailDeliveryResult(
                sent=False,
                method="gmail_oauth2",
                message=_classify_gmail_api_error(exc),
            )

    try:
        return _send_via_smtp(recipient, subject, body)
    except Exception as exc:
        return EmailDeliveryResult(
            sent=False,
            method="gmail_smtp",
            message=str(exc),
        )


def send_test_notification(recipient_email: Optional[str]) -> EmailDeliveryResult:
    """Send a test email to verify Gmail configuration."""
    return send_gmail_notification(
        recipient_email,
        subject=TEST_EMAIL_SUBJECT,
        body=TEST_EMAIL_BODY,
    )

"""Application configuration for SABARI MITRA (localhost-only)."""

import os
from pathlib import Path

SABARIMALA_LOGIN_URL = "https://sabarimalaonline.org/#/login"
SABARIMALA_DARSHAN_URL = "https://sabarimalaonline.org/#/darshan"
OFFICIAL_PORTAL_URL = SABARIMALA_LOGIN_URL
ALLOWED_PORTAL_URLS = {
    "login": SABARIMALA_LOGIN_URL,
    "darshan": SABARIMALA_DARSHAN_URL,
}
MAX_PDF_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
PILGRIM_COUNT = 10
MAX_BATCH_SIZE = 5

BASE_DIR = Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    """Return the local data directory, configurable for isolated testing."""
    override = os.environ.get("SABARI_MITRA_DATA_DIR")
    if override:
        path = Path(override)
    else:
        path = BASE_DIR / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_db_path() -> Path:
    """Return the SQLite database file path."""
    return get_data_dir() / "sabari_mitra.db"


def get_pdf_dir() -> Path:
    """Return the local PDF storage directory."""
    pdf_dir = get_data_dir() / "pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    return pdf_dir


def get_monitor_lock_path() -> Path:
    """Return the lock file path used to prevent duplicate monitor workers."""
    return get_data_dir() / "portal_monitor.lock"


def get_credentials_dir() -> Path:
    """Return the local credentials directory."""
    creds_dir = BASE_DIR / "credentials"
    creds_dir.mkdir(parents=True, exist_ok=True)
    return creds_dir


def get_gmail_credentials_path() -> Path:
    """Return path to local Gmail Desktop OAuth2 client JSON."""
    override = os.environ.get("SABARI_MITRA_GMAIL_CREDS")
    return Path(override) if override else get_credentials_dir() / "gmail-oauth-client.json"


def get_gmail_token_path() -> Path:
    """Return path to locally stored protected Gmail OAuth2 token JSON."""
    override = os.environ.get("SABARI_MITRA_GMAIL_TOKEN")
    return Path(override) if override else get_credentials_dir() / "token.json"

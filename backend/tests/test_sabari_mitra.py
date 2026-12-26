"""Automated tests for SABARI MITRA backend and workflow rules."""

import inspect
import io
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app import portal as portal_module
from backend.app.config import OFFICIAL_PORTAL_URL, get_db_path
from backend.app.database import init_db
from backend.app.portal import PortalLaunchResult
from backend.services.availability_checker import AvailabilityCheckResult, save_availability_result


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Provide an isolated TestClient backed by a temporary SQLite DB and PDF dir."""
    monkeypatch.setenv("SABARI_MITRA_DATA_DIR", str(tmp_path))
    init_db()
    save_availability_result(
        AvailabilityCheckResult(
            availability_state="AVAILABLE",
            http_status=200,
            source_url="https://sabarimalaonline.org/#/darshan",
            available_dates=[
                {"date": "2026-12-28", "slots": ["05:00 AM - 06:00 AM", "06:00 AM - 07:00 AM"]}
            ],
            message="Verified available in test fixture.",
        )
    )
    with TestClient(app_main.app) as c:
        yield c


def _sample_preparation():
    return {
        "darshan_date": "2026-12-28",
        "route_preference": "Pamba - Neelimala - Sannidhanam",
        "preferred_time_slot": "05:00 AM - 06:00 AM",
        "nominee_name": "Arun Menon",
        "nominee_age": 42,
        "nominee_relationship": "Self",
    }


def test_health_localhost_mode(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.json()["mode"] == "localhost-only"


def test_exactly_ten_pilgrims_managed_and_batch_limits(client):
    res = client.get("/api/pilgrims")
    assert res.status_code == 200
    pilgrims = res.json()
    assert len(pilgrims) == 10

    # Reject fewer than 10 pilgrims
    bad_nine = client.put("/api/pilgrims", json={"pilgrims": pilgrims[:9]})
    assert bad_nine.status_code == 422

    # Reject more than 5 in Batch 1
    too_many_b1 = [
        {**p, "batch_assignment": 1 if idx < 6 else 2}
        for idx, p in enumerate(pilgrims)
    ]
    res_b1_over = client.put("/api/pilgrims", json={"pilgrims": too_many_b1})
    assert res_b1_over.status_code == 422

    # Reject Aadhaar-like 12-digit ID numbers in display labels
    aadhaar_attempt = [{**p, "display_label": "1234 5678 9012" if idx == 0 else p["display_label"]} for idx, p in enumerate(pilgrims)]
    res_aadhaar = client.put("/api/pilgrims", json={"pilgrims": aadhaar_attempt})
    assert res_aadhaar.status_code == 422

    # Valid split: 5 in Batch 1, 5 in Batch 2 with custom order
    valid_split = [
        {
            **p,
            "display_label": f"Devotee {p['id']}",
            "batch_assignment": 2 if p["id"] <= 5 else 1,
            "selected": True,
        }
        for p in pilgrims
    ]
    res_ok = client.put("/api/pilgrims", json={"pilgrims": valid_split})
    assert res_ok.status_code == 200
    batches = client.get("/api/batches").json()
    assert batches[0]["selected_count"] == 5
    assert batches[1]["selected_count"] == 5
    # Verify no overlap between Batch 1 and Batch 2
    b1_ids = {p["id"] for p in batches[0]["pilgrims"]}
    b2_ids = {p["id"] for p in batches[1]["pilgrims"]}
    assert b1_ids.isdisjoint(b2_ids)


def test_batch2_blocked_while_batch1_pending_or_uncertain(client):
    client.post("/api/booking-preparations", json=_sample_preparation())

    batches = client.get("/api/batches").json()
    assert batches[0]["status"] == "In Progress"
    assert batches[1]["is_locked"] is True

    # Cannot update Batch 2 while Batch 1 is In Progress
    res_update = client.put(
        "/api/batches",
        json={"batch": {"batch_number": 2, "user_logged_in": True}},
    )
    assert res_update.status_code == 409

    # Cannot open portal for Batch 2 while Batch 1 is pending
    res_portal = client.post("/api/portal/open", json={"batch_number": 2})
    assert res_portal.status_code == 409

    # Cannot record Batch 2 while Batch 1 is pending
    res_hist = client.post(
        "/api/booking-history",
        json={"batch_number": 2, "user_confirmed_success": True},
    )
    assert res_hist.status_code == 409

    # Record Batch 1 as uncertain (Needs Attention)
    res_uncertain = client.post(
        "/api/booking-history",
        json={"batch_number": 1, "user_confirmed_success": False, "notes": "Portal timed out"},
    )
    assert res_uncertain.status_code == 200
    assert res_uncertain.json()["status"] == "Needs Attention"

    # Batch 2 must still be locked while Batch 1 is Needs Attention
    batches_after = client.get("/api/batches").json()
    assert batches_after[1]["is_locked"] is True


def test_confirmed_batch_requires_explicit_user_confirmation(client):
    client.post("/api/booking-preparations", json=_sample_preparation())

    # Trying to set status=Confirmed directly without user completion confirmation fails
    res_direct = client.put(
        "/api/batches",
        json={"batch": {"batch_number": 1, "status": "Confirmed"}},
    )
    assert res_direct.status_code == 400

    # Recording with user_confirmed_success=False marks Needs Attention, not Confirmed
    res_false = client.post(
        "/api/booking-history",
        json={"batch_number": 1, "user_confirmed_success": False},
    )
    assert res_false.status_code == 200
    assert res_false.json()["status"] == "Needs Attention"

    # Resolving with user_confirmed_success=False & status=Confirmed is rejected
    hist_id = res_false.json()["id"]
    res_bad_resolve = client.post(
        f"/api/booking-history/{hist_id}/resolve",
        json={"status": "Confirmed", "user_confirmed_success": False},
    )
    assert res_bad_resolve.status_code == 400

    # Explicit confirmation unlocks Batch 2
    res_good_resolve = client.post(
        f"/api/booking-history/{hist_id}/resolve",
        json={"status": "Confirmed", "user_confirmed_success": True},
    )
    assert res_good_resolve.status_code == 200
    assert res_good_resolve.json()["status"] == "Confirmed"

    batches = client.get("/api/batches").json()
    assert batches[0]["status"] == "Confirmed"
    assert batches[1]["is_locked"] is False


def test_pdf_attachment_validation_and_reopen(client):
    client.post("/api/booking-preparations", json=_sample_preparation())
    b1 = client.post(
        "/api/booking-history",
        json={
            "batch_number": 1,
            "user_confirmed_success": True,
            "booking_reference": "VQ-LOCAL-REF",
        },
    ).json()
    hist_id = b1["id"]

    # Reject non-PDF file
    bad_file = client.post(
        f"/api/booking-history/{hist_id}/confirmation",
        files={"file": ("ticket.txt", io.BytesIO(b"not a pdf"), "text/plain")},
    )
    assert bad_file.status_code == 400

    # Reject fake .pdf without %PDF- header
    fake_pdf = client.post(
        f"/api/booking-history/{hist_id}/confirmation",
        files={"file": ("fake.pdf", io.BytesIO(b"<html>not pdf</html>"), "application/pdf")},
    )
    assert fake_pdf.status_code == 400

    # Accept genuine PDF bytes
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    ok_pdf = client.post(
        f"/api/booking-history/{hist_id}/confirmation",
        files={"file": ("sabarimala_batch1.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        data={"confirmation_datetime": "2026-12-26T12:00"},
    )
    assert ok_pdf.status_code == 200
    assert ok_pdf.json()["pdf_filename"] == "sabarimala_batch1.pdf"

    # Reopen saved PDF
    fetched = client.get(f"/api/booking-history/{hist_id}/pdf")
    assert fetched.status_code == 200
    assert fetched.headers["content-type"] == "application/pdf"
    assert fetched.content == pdf_bytes


def test_duplicate_booking_protection(client):
    prep = _sample_preparation()
    client.post("/api/booking-preparations", json=prep)

    # Confirm Batch 1
    client.post(
        "/api/booking-history",
        json={"batch_number": 1, "user_confirmed_success": True},
    )

    # Re-checking preparation for same date warns about already-confirmed Batch 1 pilgrims
    prep_again = client.post("/api/booking-preparations", json=prep).json()
    codes = {w["code"] for w in prep_again["warnings"]}
    assert "DUPLICATE_DATE_PILGRIM" in codes

    # Attempting to confirm Batch 1 again for the same date is blocked
    dup = client.post(
        "/api/booking-history",
        json={"batch_number": 1, "user_confirmed_success": True},
    )
    assert dup.status_code == 409


def test_portal_open_launches_visible_browser_without_automation(client, monkeypatch):
    called = []
    app_main.portal_recovery.reset()

    def fake_launch(url):
        called.append(url)
        return PortalLaunchResult(
            launched=True,
            portal_state="LOGIN_READY",
            http_status=200,
            page_title="Sabarimala Virtual-Q Login",
            message=f"Opened {url}",
        )

    monkeypatch.setattr(app_main, "launch_official_portal", fake_launch)

    res_login = client.post("/api/portal/open", json={"batch_number": 1, "target": "login"})
    assert res_login.status_code == 200
    assert res_login.json()["launched"] is True
    assert res_login.json()["url"] == "https://sabarimalaonline.org/#/login"
    assert res_login.json()["portal_state"] == "LOGIN_READY"
    assert res_login.json()["dashboard_status"] == "Portal accessible"

    res_darshan = client.post("/api/portal/open", json={"batch_number": 1, "target": "darshan"})
    assert res_darshan.status_code == 200
    assert res_darshan.json()["launched"] is True
    assert res_darshan.json()["url"] == "https://sabarimalaonline.org/#/darshan"

    assert called == [
        "https://sabarimalaonline.org/#/login",
        "https://sabarimalaonline.org/#/darshan",
    ]

    # Verify portal.py source uses headless=False and contains no form-filling/credential automation
    src = inspect.getsource(portal_module)
    assert "headless=False" in src
    for forbidden in ("page.fill(", "page.type(", "page.click(", "cookies(", "localStorage", "add_init_script("):
        assert forbidden not in src


def test_no_passwords_or_otps_stored_in_sqlite_and_delete_local_data(client):
    client.post("/api/booking-preparations", json=_sample_preparation())
    client.post(
        "/api/booking-history",
        json={"batch_number": 1, "user_confirmed_success": True},
    )

    conn = sqlite3.connect(str(get_db_path()))
    tables = [
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    ]
    for table in tables:
        cols = [c[1].lower() for c in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        for col in cols:
            assert "password" not in col
            assert "otp" not in col
            assert "cookie" not in col
            assert "aadhaar" not in col
    conn.close()

    # Clear all local data
    res_del = client.delete("/api/local-data")
    assert res_del.status_code == 200
    assert client.get("/api/booking-history").json() == []
    assert client.get("/api/booking-preparations").json() is None
    assert len(client.get("/api/pilgrims").json()) == 10

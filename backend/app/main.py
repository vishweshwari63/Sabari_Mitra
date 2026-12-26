"""FastAPI backend for SABARI MITRA — Local Sabarimala Virtual-Q Booking Assistant."""

import json
import os
import re
import subprocess
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .config import (
    ALLOWED_PORTAL_URLS,
    MAX_BATCH_SIZE,
    MAX_PDF_SIZE_BYTES,
    get_data_dir,
    get_monitor_lock_path,
    get_pdf_dir,
)
from .database import (
    DEFAULT_PROGRESS,
    enqueue_browser_command,
    get_active_browser_command,
    get_active_cooldown,
    get_browser_command,
    get_connection,
    init_db,
    reset_all_local_data,
    utc_now_iso,
)
from .portal import PortalLaunchResult
from .portal_recovery import PortalRecoveryManager, classify_portal_response
from backend.services.availability_checker import (
    AvailabilityCheckResult,
    get_persisted_availability,
    save_availability_result,
)
from backend.services.gmail_notifier import (
    connect_gmail_oauth,
    disconnect_gmail_oauth,
    get_gmail_connection_status,
    send_test_notification,
)

from backend.services.portal_monitor import (
    RATE_LIMIT_STATUS_MESSAGE,
    PortalMonitorService,
    get_monitor_state_dict,
)

from .schemas import (
    BatchesUpdateRequest,
    BatchView,
    BookingHistoryCreate,
    BookingHistoryRecord,
    BookingHistoryResolveRequest,
    BookingPreparationCreate,
    BookingPreparationResponse,
    DuplicateWarning,
    GmailStatusResponse,
    MonitorStartRequest,
    MonitorStatusResponse,
    MonitorTestEmailRequest,
    MonitorTestEmailResponse,
    PilgrimItem,
    PilgrimsUpdateRequest,
    PortalAvailabilityResponse,
    PortalOpenRequest,
    PortalOpenResponse,
    PortalRecoveryStatus,
    PortalRetryRequest,
    ProgressSteps,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite schema on startup."""
    init_db()
    yield


app = FastAPI(
    title="SABARI MITRA API",
    description="Local-only Sabarimala Virtual-Q booking preparation companion.",
    version="1.0.0",
    lifespan=lifespan,
)

_DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
]
_extra_origins = [
    o.strip()
    for o in os.environ.get("SABARI_MITRA_CORS_ORIGINS", "").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_DEFAULT_CORS_ORIGINS + _extra_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)


def _row_to_pilgrim(row) -> PilgrimItem:
    return PilgrimItem(
        id=row["id"],
        display_label=row["display_label"],
        batch_assignment=row["batch_assignment"],
        selected=bool(row["selected"]),
    )


def _row_to_history(row) -> BookingHistoryRecord:
    return BookingHistoryRecord(
        id=row["id"],
        batch_number=row["batch_number"],
        darshan_date=row["darshan_date"],
        route_preference=row["route_preference"],
        preferred_time_slot=row["preferred_time_slot"],
        nominee_name=row["nominee_name"],
        nominee_age=row["nominee_age"],
        nominee_relationship=row["nominee_relationship"],
        pilgrim_labels=json.loads(row["pilgrim_labels_json"]),
        status=row["status"],
        user_confirmed_success=bool(row["user_confirmed_success"]),
        confirmation_datetime=row["confirmation_datetime"],
        booking_reference=row["booking_reference"],
        pdf_filename=row["pdf_filename"],
        pdf_size_bytes=row["pdf_size_bytes"],
        notes=row["notes"],
        created_at=row["created_at"],
    )


def _check_duplicate_warnings(conn, darshan_date: str) -> list[DuplicateWarning]:
    """Check local booking history for duplicate or uncertain bookings."""
    warnings: list[DuplicateWarning] = []
    pilgrims = conn.execute("SELECT * FROM pilgrims ORDER BY id").fetchall()
    assigned_labels = {
        row["display_label"]
        for row in pilgrims
        if row["batch_assignment"] in (1, 2) and bool(row["selected"])
    }

    history_rows = conn.execute(
        "SELECT * FROM booking_history WHERE darshan_date = ? ORDER BY id DESC",
        (darshan_date,),
    ).fetchall()

    confirmed_overlap: set[str] = set()
    has_uncertain = False

    for h in history_rows:
        if h["status"] == "Confirmed":
            labels = set(json.loads(h["pilgrim_labels_json"]))
            confirmed_overlap |= labels & assigned_labels
        elif h["status"] == "Needs Attention":
            has_uncertain = True

    if confirmed_overlap:
        warnings.append(
            DuplicateWarning(
                code="DUPLICATE_DATE_PILGRIM",
                message=(
                    f"One or more selected pilgrims are already recorded as Confirmed "
                    f"for darshan date {darshan_date}."
                ),
                affected_pilgrims=sorted(confirmed_overlap),
            )
        )

    # Also check any unresolved Needs Attention across all dates
    any_uncertain = conn.execute(
        "SELECT COUNT(*) AS cnt FROM booking_history WHERE status = 'Needs Attention'"
    ).fetchone()["cnt"]
    if has_uncertain or any_uncertain > 0:
        warnings.append(
            DuplicateWarning(
                code="UNCERTAIN_STATUS_EXISTS",
                message=(
                    "There is an unresolved 'Needs Attention' booking in history. "
                    "Please resolve it before retrying or starting a new batch."
                ),
                affected_pilgrims=[],
            )
        )

    return warnings


def _build_batch_views(conn) -> list[BatchView]:
    pilgrims = [
        _row_to_pilgrim(r)
        for r in conn.execute("SELECT * FROM pilgrims ORDER BY id").fetchall()
    ]
    batch_rows = conn.execute("SELECT * FROM batches ORDER BY batch_number").fetchall()
    batch_map = {r["batch_number"]: r for r in batch_rows}
    batch1_confirmed = batch_map[1]["status"] == "Confirmed"

    views: list[BatchView] = []
    for batch_num in (1, 2):
        row = batch_map[batch_num]
        assigned = [p for p in pilgrims if p.batch_assignment == batch_num]
        selected_count = sum(1 for p in assigned if p.selected)
        remaining_count = max(0, MAX_BATCH_SIZE - selected_count)
        progress_dict = {**DEFAULT_PROGRESS, **json.loads(row["progress_json"])}

        is_locked = batch_num == 2 and not batch1_confirmed
        lock_reason = (
            "Batch 2 is locked until Batch 1 is recorded as Confirmed by you."
            if is_locked
            else None
        )

        views.append(
            BatchView(
                batch_number=batch_num,
                label=row["label"],
                status=row["status"],
                progress=ProgressSteps(**progress_dict),
                pilgrims=assigned,
                selected_count=selected_count,
                remaining_count=remaining_count,
                is_locked=is_locked,
                lock_reason=lock_reason,
                booking_preparation_id=row["booking_preparation_id"],
                confirmed_at=row["confirmed_at"],
                booking_reference=row["booking_reference"],
                notes=row["notes"],
                updated_at=row["updated_at"],
            )
        )
    return views


@app.get("/api/health")
def health_check():
    """Production health check verifying SQLite, worker lock, cooldown, and browser state.

    Note: A healthy API response does NOT imply the official portal is accessible.
    """
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1").fetchone()
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Database unavailable ({type(exc).__name__})."
        ) from exc

    mon = get_monitor_state_dict()
    cooldown = get_active_cooldown()
    lock_path = get_monitor_lock_path()
    profile_lock = get_data_dir() / "sabari_chrome_profile" / "Default" / "LOCK"

    return {
        "status": "ok",
        "app": "SABARI MITRA",
        "mode": "localhost-only",
        "database": "ok",
        "monitor_status": mon["status"],
        "worker_running": mon["worker_running"],
        "worker_pid": mon.get("worker_pid"),
        "worker_lock_held": lock_path.exists() and mon["worker_running"],
        "worker_heartbeat_at": mon.get("worker_heartbeat_at"),
        "cooldown_until": mon.get("cooldown_until"),
        "cooldown_active": cooldown is not None,
        "browser_active": bool(mon["worker_running"] and profile_lock.exists()),
        "last_checked_at": mon.get("last_checked_at"),
        "last_state": mon.get("last_state"),
        "detected_at": mon.get("detected_at"),
        "portal_accessible": mon.get("last_state") == "LOGIN_READY",
    }


@app.get("/api/pilgrims", response_model=list[PilgrimItem])
def get_pilgrims():
    """Return all 10 local pilgrim profiles."""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM pilgrims ORDER BY id").fetchall()
        return [_row_to_pilgrim(r) for r in rows]


@app.put("/api/pilgrims", response_model=list[PilgrimItem])
def update_pilgrims(payload: PilgrimsUpdateRequest):
    """Update the 10 local pilgrim labels, batch assignments, and selection flags."""
    with get_connection() as conn:
        # Prevent reassigning a batch that is already Confirmed
        batch_rows = {
            r["batch_number"]: r["status"]
            for r in conn.execute("SELECT batch_number, status FROM batches").fetchall()
        }
        existing_rows = {
            r["id"]: r
            for r in conn.execute("SELECT * FROM pilgrims ORDER BY id").fetchall()
        }

        for item in payload.pilgrims:
            old = existing_rows[item.id]
            if old["batch_assignment"] != item.batch_assignment:
                if old["batch_assignment"] in (1, 2) and batch_rows[old["batch_assignment"]] == "Confirmed":
                    raise HTTPException(
                        status_code=409,
                        detail=f"Cannot move {old['display_label']} because Batch {old['batch_assignment']} is already Confirmed.",
                    )
                if item.batch_assignment in (1, 2) and batch_rows[item.batch_assignment] == "Confirmed":
                    raise HTTPException(
                        status_code=409,
                        detail=f"Cannot assign pilgrims to Batch {item.batch_assignment} because it is already Confirmed.",
                    )

        for item in payload.pilgrims:
            conn.execute(
                """
                UPDATE pilgrims
                SET display_label = ?, batch_assignment = ?, selected = ?
                WHERE id = ?
                """,
                (
                    item.display_label,
                    item.batch_assignment,
                    1 if item.selected else 0,
                    item.id,
                ),
            )

        rows = conn.execute("SELECT * FROM pilgrims ORDER BY id").fetchall()
        return [_row_to_pilgrim(r) for r in rows]


@app.get("/api/batches", response_model=list[BatchView])
def get_batches():
    """Return both Batch 1 and Batch 2 states with assigned pilgrims and progress."""
    with get_connection() as conn:
        return _build_batch_views(conn)


@app.put("/api/batches", response_model=list[BatchView])
def update_batch(payload: BatchesUpdateRequest):
    """Update user-verified checklist steps or resolve batch status."""
    req = payload.batch
    with get_connection() as conn:
        batch_rows = {
            r["batch_number"]: r
            for r in conn.execute("SELECT * FROM batches").fetchall()
        }
        if req.batch_number == 2 and batch_rows[1]["status"] != "Confirmed":
            raise HTTPException(
                status_code=409,
                detail="Batch 2 cannot be modified while Batch 1 is pending or uncertain.",
            )

        target = batch_rows[req.batch_number]
        progress = {**DEFAULT_PROGRESS, **json.loads(target["progress_json"])}

        if req.user_logged_in is not None:
            progress["user_logged_in"] = req.user_logged_in
        if req.details_checked is not None:
            progress["details_checked"] = req.details_checked

        new_status = target["status"]
        if req.status is not None:
            if req.status == "Confirmed" and not progress.get("booking_completed_by_user"):
                raise HTTPException(
                    status_code=400,
                    detail="A batch cannot be marked Confirmed without explicit booking completion confirmation.",
                )
            new_status = req.status
        elif new_status == "Not Started" and (
            progress["user_logged_in"] or progress["details_checked"]
        ):
            new_status = "In Progress"

        notes = req.notes if req.notes is not None else target["notes"]
        conn.execute(
            """
            UPDATE batches
            SET status = ?, progress_json = ?, notes = ?, updated_at = ?
            WHERE batch_number = ?
            """,
            (new_status, json.dumps(progress), notes, utc_now_iso(), req.batch_number),
        )

        return _build_batch_views(conn)


@app.get("/api/booking-preparations", response_model=Optional[BookingPreparationResponse])
def get_latest_booking_preparation():
    """Return the latest saved booking preparation details, if any."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM booking_preparations ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        warnings = _check_duplicate_warnings(conn, row["darshan_date"])
        return BookingPreparationResponse(
            id=row["id"],
            darshan_date=row["darshan_date"],
            route_preference=row["route_preference"],
            preferred_time_slot=row["preferred_time_slot"],
            nominee_name=row["nominee_name"],
            nominee_age=row["nominee_age"],
            nominee_relationship=row["nominee_relationship"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            warnings=warnings,
        )


@app.post("/api/booking-preparations", response_model=BookingPreparationResponse)
def create_booking_preparation(payload: BookingPreparationCreate):
    """Validate and save booking preparation details, enforcing availability-first."""
    now = utc_now_iso()
    with get_connection() as conn:
        avail_row = conn.execute(
            "SELECT * FROM portal_availability WHERE id = 1"
        ).fetchone()
        if avail_row is None or avail_row["availability_state"] != "AVAILABLE":
            raise HTTPException(
                status_code=409,
                detail="Check official portal availability first. Darshan dates can only be selected after availability is confirmed as AVAILABLE.",
            )

        available_dates = json.loads(avail_row["available_dates_json"])
        matching_date = next(
            (d for d in available_dates if d.get("date") == payload.darshan_date),
            None,
        )
        if matching_date is None:
            raise HTTPException(
                status_code=400,
                detail=f"Darshan date {payload.darshan_date} is not among the confirmed available dates on the official portal.",
            )

        date_slots = matching_date.get("slots", [])
        if date_slots:
            if not payload.preferred_time_slot or payload.preferred_time_slot not in date_slots:
                raise HTTPException(
                    status_code=400,
                    detail="Please select one of the verified available time slots for this darshan date.",
                )

        cursor = conn.execute(
            """
            INSERT INTO booking_preparations (
                darshan_date, route_preference, preferred_time_slot,
                nominee_name, nominee_age, nominee_relationship,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.darshan_date,
                payload.route_preference,
                payload.preferred_time_slot,
                payload.nominee_name,
                payload.nominee_age,
                payload.nominee_relationship,
                now,
                now,
            ),
        )
        prep_id = cursor.lastrowid

        # Mark details_prepared = True on non-confirmed batches and link preparation
        for batch_num in (1, 2):
            row = conn.execute(
                "SELECT * FROM batches WHERE batch_number = ?", (batch_num,)
            ).fetchone()
            progress = {**DEFAULT_PROGRESS, **json.loads(row["progress_json"])}
            progress["details_prepared"] = True
            new_status = row["status"]
            if batch_num == 1 and new_status == "Not Started":
                new_status = "In Progress"
            if row["status"] != "Confirmed":
                conn.execute(
                    """
                    UPDATE batches
                    SET status = ?, progress_json = ?, booking_preparation_id = ?, updated_at = ?
                    WHERE batch_number = ?
                    """,
                    (new_status, json.dumps(progress), prep_id, now, batch_num),
                )

        warnings = _check_duplicate_warnings(conn, payload.darshan_date)
        return BookingPreparationResponse(
            id=prep_id,
            darshan_date=payload.darshan_date,
            route_preference=payload.route_preference,
            preferred_time_slot=payload.preferred_time_slot,
            nominee_name=payload.nominee_name,
            nominee_age=payload.nominee_age,
            nominee_relationship=payload.nominee_relationship,
            created_at=now,
            updated_at=now,
            warnings=warnings,
        )


@app.get("/api/booking-history", response_model=list[BookingHistoryRecord])
def get_booking_history():
    """Return local booking history ordered newest first."""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM booking_history ORDER BY id DESC").fetchall()
        return [_row_to_history(r) for r in rows]


@app.post("/api/booking-history", response_model=BookingHistoryRecord)
def record_booking_attempt(payload: BookingHistoryCreate):
    """Record the user's manual booking outcome for Batch 1 or Batch 2."""
    now = utc_now_iso()
    with get_connection() as conn:
        batch_rows = {
            r["batch_number"]: r
            for r in conn.execute("SELECT * FROM batches").fetchall()
        }
        if payload.batch_number == 2 and batch_rows[1]["status"] != "Confirmed":
            raise HTTPException(
                status_code=409,
                detail="Batch 2 cannot be recorded while Batch 1 is pending or uncertain.",
            )

        target_batch = batch_rows[payload.batch_number]
        if target_batch["status"] == "Needs Attention":
            raise HTTPException(
                status_code=409,
                detail="Please resolve the current 'Needs Attention' status in Booking History before recording another attempt.",
            )

        prep = conn.execute(
            "SELECT * FROM booking_preparations ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if prep is None:
            raise HTTPException(
                status_code=400,
                detail="Please complete Step 1 (Booking details) before recording a booking.",
            )

        selected_pilgrims = conn.execute(
            """
            SELECT * FROM pilgrims
            WHERE batch_assignment = ? AND selected = 1
            ORDER BY id
            """,
            (payload.batch_number,),
        ).fetchall()
        if not selected_pilgrims:
            raise HTTPException(
                status_code=400,
                detail=f"No pilgrims are selected in Batch {payload.batch_number}.",
            )

        pilgrim_labels = [p["display_label"] for p in selected_pilgrims]

        # Duplicate booking protection: prevent confirming same pilgrim on same darshan date
        existing_confirmed = conn.execute(
            """
            SELECT pilgrim_labels_json FROM booking_history
            WHERE darshan_date = ? AND status = 'Confirmed'
            """,
            (prep["darshan_date"],),
        ).fetchall()
        already_booked = set()
        for row in existing_confirmed:
            already_booked.update(json.loads(row["pilgrim_labels_json"]))

        overlap = sorted(set(pilgrim_labels) & already_booked)
        if overlap and payload.user_confirmed_success:
            raise HTTPException(
                status_code=409,
                detail=f"Duplicate booking protection: {', '.join(overlap)} already recorded as Confirmed for {prep['darshan_date']}.",
            )

        status = "Confirmed" if payload.user_confirmed_success else "Needs Attention"
        confirmation_dt = (
            (payload.confirmation_datetime or now) if payload.user_confirmed_success else None
        )

        cursor = conn.execute(
            """
            INSERT INTO booking_history (
                batch_number, darshan_date, route_preference, preferred_time_slot,
                nominee_name, nominee_age, nominee_relationship,
                pilgrim_labels_json, status, user_confirmed_success,
                confirmation_datetime, booking_reference, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.batch_number,
                prep["darshan_date"],
                prep["route_preference"],
                prep["preferred_time_slot"],
                prep["nominee_name"],
                prep["nominee_age"],
                prep["nominee_relationship"],
                json.dumps(pilgrim_labels),
                status,
                1 if payload.user_confirmed_success else 0,
                confirmation_dt,
                payload.booking_reference.strip() if payload.booking_reference else None,
                payload.notes.strip() if payload.notes else None,
                now,
            ),
        )
        history_id = cursor.lastrowid

        progress = {**DEFAULT_PROGRESS, **json.loads(target_batch["progress_json"])}
        if payload.user_confirmed_success:
            progress["booking_completed_by_user"] = True
        else:
            progress["booking_completed_by_user"] = False

        conn.execute(
            """
            UPDATE batches
            SET status = ?, progress_json = ?, confirmed_at = ?, booking_reference = ?, notes = ?, updated_at = ?
            WHERE batch_number = ?
            """,
            (
                status,
                json.dumps(progress),
                confirmation_dt,
                payload.booking_reference.strip() if payload.booking_reference else None,
                payload.notes.strip() if payload.notes else None,
                now,
                payload.batch_number,
            ),
        )

        created = conn.execute(
            "SELECT * FROM booking_history WHERE id = ?", (history_id,)
        ).fetchone()
        return _row_to_history(created)


@app.post("/api/booking-history/{history_id}/resolve", response_model=BookingHistoryRecord)
def resolve_booking_history(history_id: int, payload: BookingHistoryResolveRequest):
    """Resolve an uncertain ('Needs Attention') booking history entry."""
    now = utc_now_iso()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM booking_history WHERE id = ?", (history_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Booking history record not found.")

        if payload.status == "Confirmed" and not payload.user_confirmed_success:
            raise HTTPException(
                status_code=400,
                detail="Explicit user confirmation is required to mark a booking as Confirmed.",
            )

        confirmation_dt = (
            payload.confirmation_datetime or now if payload.status == "Confirmed" else None
        )
        conn.execute(
            """
            UPDATE booking_history
            SET status = ?, user_confirmed_success = ?, confirmation_datetime = ?,
                booking_reference = COALESCE(?, booking_reference),
                notes = COALESCE(?, notes)
            WHERE id = ?
            """,
            (
                payload.status,
                1 if payload.user_confirmed_success else 0,
                confirmation_dt,
                payload.booking_reference.strip() if payload.booking_reference else None,
                payload.notes.strip() if payload.notes else None,
                history_id,
            ),
        )

        batch_row = conn.execute(
            "SELECT * FROM batches WHERE batch_number = ?", (row["batch_number"],)
        ).fetchone()
        progress = {**DEFAULT_PROGRESS, **json.loads(batch_row["progress_json"])}
        progress["booking_completed_by_user"] = payload.status == "Confirmed"

        conn.execute(
            """
            UPDATE batches
            SET status = ?, progress_json = ?, confirmed_at = ?, updated_at = ?
            WHERE batch_number = ?
            """,
            (
                payload.status,
                json.dumps(progress),
                confirmation_dt,
                now,
                row["batch_number"],
            ),
        )

        updated = conn.execute(
            "SELECT * FROM booking_history WHERE id = ?", (history_id,)
        ).fetchone()
        return _row_to_history(updated)


@app.post(
    "/api/booking-history/{history_id}/confirmation",
    response_model=BookingHistoryRecord,
)
async def upload_confirmation_pdf(
    history_id: int,
    file: Optional[UploadFile] = File(default=None),
    confirmation_datetime: Optional[str] = Form(default=None),
    booking_reference: Optional[str] = Form(default=None),
):
    """Attach a genuine confirmation PDF and/or update confirmation metadata."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM booking_history WHERE id = ?", (history_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Booking history record not found.")

        if row["status"] != "Confirmed":
            raise HTTPException(
                status_code=400,
                detail="Confirmation PDF can only be attached to a user-confirmed booking.",
            )

        pdf_filename = row["pdf_filename"]
        pdf_stored_name = row["pdf_stored_name"]
        pdf_size_bytes = row["pdf_size_bytes"]

        if file is not None:
            raw_name = Path(file.filename or "confirmation.pdf").name
            if not raw_name.lower().endswith(".pdf"):
                raise HTTPException(status_code=400, detail="Only .pdf files are allowed.")

            content = await file.read()
            if len(content) == 0:
                raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")
            if len(content) > MAX_PDF_SIZE_BYTES:
                raise HTTPException(
                    status_code=400,
                    detail="PDF file exceeds the 10 MB size limit.",
                )
            if not content.startswith(b"%PDF-"):
                raise HTTPException(
                    status_code=400,
                    detail="Invalid PDF file header. Please upload the genuine PDF downloaded from the official portal.",
                )

            safe_display_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name)
            stored_name = f"batch{row['batch_number']}_rec{history_id}_{uuid.uuid4().hex[:8]}.pdf"
            dest_path = get_pdf_dir() / stored_name
            dest_path.write_bytes(content)

            # Remove previous PDF if replaced
            if pdf_stored_name:
                old_path = get_pdf_dir() / pdf_stored_name
                if old_path.exists():
                    old_path.unlink()

            pdf_filename = safe_display_name
            pdf_stored_name = stored_name
            pdf_size_bytes = len(content)

        new_conf_dt = (
            confirmation_datetime.strip()
            if confirmation_datetime and confirmation_datetime.strip()
            else row["confirmation_datetime"]
        )
        new_ref = (
            booking_reference.strip()
            if booking_reference and booking_reference.strip()
            else row["booking_reference"]
        )

        conn.execute(
            """
            UPDATE booking_history
            SET pdf_filename = ?, pdf_stored_name = ?, pdf_size_bytes = ?,
                confirmation_datetime = ?, booking_reference = ?
            WHERE id = ?
            """,
            (
                pdf_filename,
                pdf_stored_name,
                pdf_size_bytes,
                new_conf_dt,
                new_ref,
                history_id,
            ),
        )

        if pdf_stored_name:
            batch_row = conn.execute(
                "SELECT * FROM batches WHERE batch_number = ?", (row["batch_number"],)
            ).fetchone()
            progress = {**DEFAULT_PROGRESS, **json.loads(batch_row["progress_json"])}
            progress["confirmation_pdf_saved"] = True
            conn.execute(
                """
                UPDATE batches
                SET progress_json = ?, booking_reference = COALESCE(?, booking_reference), updated_at = ?
                WHERE batch_number = ?
                """,
                (json.dumps(progress), new_ref, utc_now_iso(), row["batch_number"]),
            )

        updated = conn.execute(
            "SELECT * FROM booking_history WHERE id = ?", (history_id,)
        ).fetchone()
        return _row_to_history(updated)


@app.get("/api/booking-history/{history_id}/pdf")
def get_confirmation_pdf(history_id: int):
    """Serve the locally stored confirmation PDF for viewing or printing."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT pdf_filename, pdf_stored_name FROM booking_history WHERE id = ?",
            (history_id,),
        ).fetchone()
        if row is None or not row["pdf_stored_name"]:
            raise HTTPException(status_code=404, detail="Confirmation PDF not found.")

        pdf_path = (get_pdf_dir() / row["pdf_stored_name"]).resolve()
        pdf_root = get_pdf_dir().resolve()
        if pdf_root not in pdf_path.parents or not pdf_path.exists():
            raise HTTPException(status_code=404, detail="Stored PDF file is missing.")

        return FileResponse(
            path=str(pdf_path),
            media_type="application/pdf",
            filename=row["pdf_filename"] or "confirmation.pdf",
            content_disposition_type="inline",
        )


portal_recovery = PortalRecoveryManager()


def _execute_portal_check(
    batch_num: Optional[int],
    target: str,
    *,
    is_retry: bool,
    user_confirmed_retry: bool,
) -> PortalOpenResponse:
    target_url = ALLOWED_PORTAL_URLS[target]

    if batch_num == 2:
        with get_connection() as conn:
            b1 = conn.execute(
                "SELECT status FROM batches WHERE batch_number = 1"
            ).fetchone()
            if b1["status"] != "Confirmed":
                raise HTTPException(
                    status_code=409,
                    detail="Batch 2 is locked until Batch 1 is recorded as Confirmed.",
                )

    cooldown = get_active_cooldown()
    if cooldown is not None:
        return PortalOpenResponse(
            launched=False,
            url=target_url,
            message=f"{RATE_LIMIT_STATUS_MESSAGE} Next permitted check at {cooldown}.",
            portal_state="RATE_LIMITED_429",
            dashboard_status="Temporary access denied",
            http_status=429,
            page_title=None,
            retries_used=0,
            max_retries=3,
            next_retry_delay_seconds=None,
            next_retry_available_at=None,
            retry_limit_reached=False,
            can_retry=False,
        )

    guard_error = portal_recovery.begin_check(
        is_retry=is_retry,
        user_confirmed_retry=user_confirmed_retry,
    )
    if guard_error:
        raise HTTPException(status_code=409, detail=guard_error)

    try:
        result = launch_official_portal(target_url)
    except Exception as exc:
        snap = portal_recovery.finish_check(
            portal_state="UNKNOWN_ERROR",
            http_status=None,
            page_title=None,
            message=f"Could not check portal: {exc}",
            is_retry=is_retry,
        )
        return PortalOpenResponse(
            launched=False,
            url=target_url,
            message=snap.message,
            portal_state="UNKNOWN_ERROR",
            dashboard_status=snap.dashboard_status,
            http_status=snap.http_status,
            page_title=snap.page_title,
            retries_used=snap.retries_used,
            max_retries=snap.max_retries,
            next_retry_delay_seconds=snap.next_retry_delay_seconds,
            next_retry_available_at=snap.next_retry_available_at,
            retry_limit_reached=snap.retry_limit_reached,
            can_retry=snap.can_retry,
        )

    snap = portal_recovery.finish_check(
        portal_state=result.portal_state,
        http_status=result.http_status,
        page_title=result.page_title,
        message=result.message,
        is_retry=is_retry,
    )

    # Only mark portal_opened = True when LOGIN_READY (stop all booking interactions on 403/error)
    if result.portal_state == "LOGIN_READY" and batch_num in (1, 2):
        with get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM batches WHERE batch_number = ?", (batch_num,)
            ).fetchone()
            progress = {**DEFAULT_PROGRESS, **json.loads(row["progress_json"])}
            progress["portal_opened"] = True
            new_status = "In Progress" if row["status"] == "Not Started" else row["status"]
            conn.execute(
                """
                UPDATE batches
                SET status = ?, progress_json = ?, updated_at = ?
                WHERE batch_number = ?
                """,
                (new_status, json.dumps(progress), utc_now_iso(), batch_num),
            )

    return PortalOpenResponse(
        launched=result.launched,
        url=target_url,
        message=snap.message,
        portal_state=result.portal_state,
        dashboard_status=snap.dashboard_status,
        http_status=snap.http_status,
        page_title=snap.page_title,
        retries_used=snap.retries_used,
        max_retries=snap.max_retries,
        next_retry_delay_seconds=snap.next_retry_delay_seconds,
        next_retry_available_at=snap.next_retry_available_at,
        retry_limit_reached=snap.retry_limit_reached,
        can_retry=snap.can_retry,
    )


@app.get("/api/portal/status", response_model=PortalRecoveryStatus)
def get_portal_status():
    """Return the current Smart Portal Recovery status."""
    snap = portal_recovery.get_snapshot()
    return PortalRecoveryStatus(**snap.__dict__)


@app.post("/api/portal/open", response_model=PortalOpenResponse)
def open_official_portal(payload: Optional[PortalOpenRequest] = None):
    """Open an allowlisted official Sabarimala portal route in a visible Chromium browser."""
    batch_num = payload.batch_number if payload else None
    target = payload.target if payload else "login"
    return _execute_portal_check(
        batch_num,
        target,
        is_retry=False,
        user_confirmed_retry=False,
    )


@app.post("/api/portal/retry", response_model=PortalOpenResponse)
def retry_official_portal(payload: PortalRetryRequest):
    """User-controlled bounded retry (30s -> 60s -> 120s, max 3 retries)."""
    return _execute_portal_check(
        payload.batch_number,
        payload.target,
        is_retry=True,
        user_confirmed_retry=payload.user_confirmed_retry,
    )


@app.post("/api/portal/reset-recovery", response_model=PortalRecoveryStatus)
def reset_portal_recovery():
    """Reset the in-memory Smart Portal Recovery state."""
    snap = portal_recovery.reset()
    return PortalRecoveryStatus(**snap.__dict__)


@app.delete("/api/local-data")
def delete_all_local_data():
    """Delete all local booking data and stored PDFs."""
    pdf_dir = get_pdf_dir()
    for pdf_file in pdf_dir.glob("*.pdf"):
        pdf_file.unlink()
    reset_all_local_data()
    return {"deleted": True, "message": "All local data and confirmation PDFs have been cleared."}


monitor_service = PortalMonitorService()


def _ensure_worker_running() -> None:
    """Spawn the standalone background monitor worker if not already alive."""
    state = get_monitor_state_dict()
    if state.get("worker_running"):
        return
    creation_flags = 0
    if sys.platform == "win32":
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        [sys.executable, "-m", "backend.services.monitor_worker"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation_flags,
    )


def _dispatch_browser_command(
    command: str,
    arguments: Optional[dict] = None,
    timeout_seconds: float = 70.0,
) -> dict:
    """Enqueue a browser command for the persistent worker and wait for completion."""
    _ensure_worker_running()
    cmd_id = get_active_browser_command(command) or enqueue_browser_command(
        command, arguments or {}
    )
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        cmd = get_browser_command(cmd_id)
        if cmd is not None:
            if cmd["status"] == "COMPLETED":
                return cmd["result"] or {}
            if cmd["status"] == "FAILED":
                raise RuntimeError(cmd.get("error_message") or "Browser command failed.")
        time.sleep(0.25)
    raise TimeoutError(f"Timed out waiting for browser command {command}.")


def launch_official_portal(url: str) -> PortalLaunchResult:
    """Open the official portal via the single persistent Chrome worker."""
    target = "darshan" if "darshan" in url else "login"
    try:
        res = _dispatch_browser_command("OPEN_PORTAL", {"target": target})
        snap = res.get("snapshot", {})
        portal_state = res.get("portal_state") or classify_portal_response(
            snap.get("http_status"),
            snap.get("page_title"),
            "",
            has_login_controls=bool(snap.get("has_login_controls")),
        )
        launched = portal_state == "LOGIN_READY"
        return PortalLaunchResult(
            launched=launched,
            portal_state=portal_state,
            http_status=snap.get("http_status"),
            page_title=snap.get("page_title"),
            message=res.get("message") or f"Opened {url} in dedicated Chrome.",
        )
    except Exception as exc:
        return PortalLaunchResult(
            launched=False,
            portal_state="UNKNOWN_ERROR",
            http_status=None,
            page_title=None,
            message=f"Could not open dedicated Chrome: {exc}",
        )


def check_official_availability() -> AvailabilityCheckResult:
    """Check darshan availability via the single persistent Chrome worker."""
    try:
        res = _dispatch_browser_command("CHECK_AVAILABILITY", {})
        snap = res.get("snapshot", {})
        return AvailabilityCheckResult(
            availability_state=res.get("availability_state", "UNKNOWN"),
            http_status=snap.get("http_status"),
            source_url=snap.get("final_url") or ALLOWED_PORTAL_URLS["darshan"],
            available_dates=res.get("available_dates", []),
            message=res.get("message") or "Availability checked.",
        )
    except Exception as exc:
        return AvailabilityCheckResult(
            availability_state="TEMPORARILY UNAVAILABLE",
            http_status=None,
            source_url=ALLOWED_PORTAL_URLS["darshan"],
            available_dates=[],
            message=f"Official portal is temporarily unavailable ({type(exc).__name__}).",
        )


@app.get("/api/monitor/status", response_model=MonitorStatusResponse)
def get_monitor_status():
    """Return persisted 24/7 portal monitor status."""
    return MonitorStatusResponse(**get_monitor_state_dict())


@app.post("/api/monitor/start", response_model=MonitorStatusResponse)
def start_monitor(payload: Optional[MonitorStartRequest] = None):
    """Start 24/7 portal monitoring and ensure background worker is running."""
    recipient = payload.recipient_email if payload else None
    state = monitor_service.start(recipient_email=recipient)
    _ensure_worker_running()
    return MonitorStatusResponse(**get_monitor_state_dict())


@app.post("/api/monitor/pause", response_model=MonitorStatusResponse)
def pause_monitor():
    """Pause 24/7 portal monitoring."""
    state = monitor_service.pause()
    return MonitorStatusResponse(**state)


@app.post("/api/monitor/resume", response_model=MonitorStatusResponse)
def resume_monitor():
    """Resume 24/7 portal monitoring and ensure background worker is running."""
    state = monitor_service.resume()
    if state["status"] == "RUNNING":
        _ensure_worker_running()
    return MonitorStatusResponse(**get_monitor_state_dict())


@app.post("/api/monitor/stop", response_model=MonitorStatusResponse)
def stop_monitor():
    """Stop 24/7 portal monitoring."""
    state = monitor_service.stop()
    return MonitorStatusResponse(**state)


@app.post("/api/monitor/test-email", response_model=MonitorTestEmailResponse)
def test_monitor_email(payload: Optional[MonitorTestEmailRequest] = None):
    """Send a test email to verify Gmail notification configuration."""
    state = get_monitor_state_dict()
    recipient = (payload.recipient_email if payload else None) or state.get("recipient_email")
    result = send_test_notification(recipient)
    return MonitorTestEmailResponse(
        sent=result.sent,
        method=result.method,
        message=result.message,
    )


@app.post("/api/monitor/open-portal", response_model=PortalOpenResponse)
def open_portal_from_monitor():
    """Open https://sabarimalaonline.org/#/login in visible Chromium for manual login."""
    return _execute_portal_check(
        None,
        "login",
        is_retry=False,
        user_confirmed_retry=False,
    )


@app.get("/api/monitor/google/status", response_model=GmailStatusResponse)
def google_gmail_status():
    """Return local Gmail Desktop OAuth2 connection status."""
    status = get_gmail_connection_status()
    return GmailStatusResponse(**status.__dict__)


@app.post("/api/monitor/google/connect", response_model=GmailStatusResponse)
def google_gmail_connect():
    """Launch Desktop App OAuth2 consent screen and store local token.json."""
    try:
        status = connect_gmail_oauth()
        return GmailStatusResponse(**status.__dict__)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/monitor/google/test-email", response_model=MonitorTestEmailResponse)
def google_gmail_test_email(payload: Optional[MonitorTestEmailRequest] = None):
    """Send a test email using the connected Gmail OAuth2 token."""
    state = get_monitor_state_dict()
    recipient = (payload.recipient_email if payload else None) or state.get("recipient_email")
    result = send_test_notification(recipient)
    return MonitorTestEmailResponse(
        sent=result.sent,
        method=result.method,
        message=result.message,
    )


@app.post("/api/monitor/google/disconnect", response_model=GmailStatusResponse)
def google_gmail_disconnect():
    """Disconnect Gmail by deleting the local OAuth2 token.json."""
    status = disconnect_gmail_oauth()
    return GmailStatusResponse(**status.__dict__)


@app.get("/api/availability", response_model=PortalAvailabilityResponse)
def get_portal_availability():
    """Return the latest persisted official portal availability state."""
    return PortalAvailabilityResponse(**get_persisted_availability())


@app.post("/api/availability/check", response_model=PortalAvailabilityResponse)
def check_portal_availability():
    """Launch visible Chromium to check real darshan dates & slots on the official portal."""
    cooldown = get_active_cooldown()
    if cooldown is not None:
        result = AvailabilityCheckResult(
            availability_state="TEMPORARILY UNAVAILABLE",
            http_status=429,
            source_url=ALLOWED_PORTAL_URLS["darshan"],
            available_dates=[],
            message=f"{RATE_LIMIT_STATUS_MESSAGE} Next permitted check at {cooldown}.",
        )
        saved = save_availability_result(result)
        return PortalAvailabilityResponse(**saved)

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE portal_availability
            SET availability_state = 'CHECKING',
                message = 'Checking official Sabarimala Virtual-Q availability...',
                updated_at = ?
            WHERE id = 1
            """,
            (utc_now_iso(),),
        )
    result = check_official_availability()
    saved = save_availability_result(result)
    return PortalAvailabilityResponse(**saved)


@app.post("/api/browser/close")
def close_dedicated_browser():
    """Close the dedicated persistent Chrome browser via worker command."""
    res = _dispatch_browser_command("CLOSE_BROWSER", {}, timeout_seconds=15.0)
    return {"closed": True, "message": res.get("message", "Dedicated Chrome browser closed.")}

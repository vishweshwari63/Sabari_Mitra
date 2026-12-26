"""Pydantic models and validation rules for SABARI MITRA."""

import re
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import MAX_BATCH_SIZE, PILGRIM_COUNT
from .portal_recovery import DashboardPortalStatus, PortalState

BatchStatus = Literal["Not Started", "In Progress", "Confirmed", "Needs Attention"]
HistoryStatus = Literal["Confirmed", "Needs Attention", "Pending"]

# Heuristic guard to prevent accidental entry of Aadhaar (12 digits) or similar ID numbers
SENSITIVE_ID_PATTERN = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")


class PilgrimItem(BaseModel):
    id: int = Field(..., ge=1, le=PILGRIM_COUNT)
    display_label: str = Field(..., min_length=1, max_length=80)
    batch_assignment: Optional[Literal[1, 2]] = None
    selected: bool = True

    @field_validator("display_label")
    @classmethod
    def validate_label(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Display label cannot be empty.")
        if SENSITIVE_ID_PATTERN.search(cleaned):
            raise ValueError(
                "Do not enter Aadhaar or 12-digit identity numbers in local pilgrim labels."
            )
        return cleaned


class PilgrimsUpdateRequest(BaseModel):
    pilgrims: list[PilgrimItem]

    @model_validator(mode="after")
    def validate_pilgrim_collection(self) -> "PilgrimsUpdateRequest":
        if len(self.pilgrims) != PILGRIM_COUNT:
            raise ValueError(f"Exactly {PILGRIM_COUNT} pilgrim profiles must be provided.")

        ids = [p.id for p in self.pilgrims]
        if sorted(ids) != list(range(1, PILGRIM_COUNT + 1)):
            raise ValueError("Pilgrim IDs must be unique integers from 1 to 10.")

        batch1_assigned = [p for p in self.pilgrims if p.batch_assignment == 1]
        batch2_assigned = [p for p in self.pilgrims if p.batch_assignment == 2]

        if len(batch1_assigned) > MAX_BATCH_SIZE:
            raise ValueError(f"Batch 1 cannot contain more than {MAX_BATCH_SIZE} pilgrims.")
        if len(batch2_assigned) > MAX_BATCH_SIZE:
            raise ValueError(f"Batch 2 cannot contain more than {MAX_BATCH_SIZE} pilgrims.")

        batch1_ids = {p.id for p in batch1_assigned}
        batch2_ids = {p.id for p in batch2_assigned}
        if batch1_ids & batch2_ids:
            raise ValueError("A pilgrim cannot be assigned to both batches simultaneously.")

        return self


class ProgressSteps(BaseModel):
    details_prepared: bool = False
    portal_opened: bool = False
    user_logged_in: bool = False
    details_checked: bool = False
    booking_completed_by_user: bool = False
    confirmation_pdf_saved: bool = False


class BatchView(BaseModel):
    batch_number: Literal[1, 2]
    label: str
    status: BatchStatus
    progress: ProgressSteps
    pilgrims: list[PilgrimItem]
    selected_count: int
    remaining_count: int
    is_locked: bool
    lock_reason: Optional[str] = None
    booking_preparation_id: Optional[int] = None
    confirmed_at: Optional[str] = None
    booking_reference: Optional[str] = None
    notes: Optional[str] = None
    updated_at: str


class BatchUpdateItem(BaseModel):
    batch_number: Literal[1, 2]
    status: Optional[BatchStatus] = None
    user_logged_in: Optional[bool] = None
    details_checked: Optional[bool] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class BatchesUpdateRequest(BaseModel):
    batch: BatchUpdateItem


class BookingPreparationCreate(BaseModel):
    darshan_date: str = Field(..., min_length=10, max_length=10)
    route_preference: str = Field(..., min_length=2, max_length=120)
    preferred_time_slot: Optional[str] = Field(default=None, max_length=80)
    nominee_name: str = Field(..., min_length=2, max_length=80)
    nominee_age: int = Field(..., ge=1, le=120)
    nominee_relationship: str = Field(..., min_length=2, max_length=60)

    @field_validator("darshan_date")
    @classmethod
    def validate_date(cls, v: str) -> str:
        try:
            date.fromisoformat(v)
        except ValueError as exc:
            raise ValueError("Darshan date must be a valid YYYY-MM-DD date.") from exc
        return v

    @field_validator("route_preference", "nominee_name", "nominee_relationship")
    @classmethod
    def strip_required_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("preferred_time_slot")
    @classmethod
    def strip_optional_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class DuplicateWarning(BaseModel):
    code: str
    message: str
    affected_pilgrims: list[str] = Field(default_factory=list)


class BookingPreparationResponse(BaseModel):
    id: int
    darshan_date: str
    route_preference: str
    preferred_time_slot: Optional[str] = None
    nominee_name: str
    nominee_age: int
    nominee_relationship: str
    created_at: str
    updated_at: str
    warnings: list[DuplicateWarning] = Field(default_factory=list)


class BookingHistoryCreate(BaseModel):
    batch_number: Literal[1, 2]
    user_confirmed_success: bool
    confirmation_datetime: Optional[str] = Field(default=None, max_length=64)
    booking_reference: Optional[str] = Field(default=None, max_length=80)
    notes: Optional[str] = Field(default=None, max_length=500)


class BookingHistoryResolveRequest(BaseModel):
    status: Literal["Confirmed", "Needs Attention"]
    user_confirmed_success: bool
    confirmation_datetime: Optional[str] = Field(default=None, max_length=64)
    booking_reference: Optional[str] = Field(default=None, max_length=80)
    notes: Optional[str] = Field(default=None, max_length=500)


class BookingHistoryRecord(BaseModel):
    id: int
    batch_number: Literal[1, 2]
    darshan_date: str
    route_preference: str
    preferred_time_slot: Optional[str] = None
    nominee_name: str
    nominee_age: int
    nominee_relationship: str
    pilgrim_labels: list[str]
    status: HistoryStatus
    user_confirmed_success: bool
    confirmation_datetime: Optional[str] = None
    booking_reference: Optional[str] = None
    pdf_filename: Optional[str] = None
    pdf_size_bytes: Optional[int] = None
    notes: Optional[str] = None
    created_at: str


class PortalOpenRequest(BaseModel):
    batch_number: Optional[Literal[1, 2]] = None
    target: Literal["login", "darshan"] = "login"


class PortalRetryRequest(BaseModel):
    batch_number: Optional[Literal[1, 2]] = None
    target: Literal["login", "darshan"] = "login"
    user_confirmed_retry: bool = False


class PortalRecoveryStatus(BaseModel):
    portal_state: Optional[PortalState] = None
    dashboard_status: DashboardPortalStatus
    http_status: Optional[int] = None
    page_title: Optional[str] = None
    message: str
    retries_used: int
    max_retries: int
    next_retry_delay_seconds: Optional[int] = None
    next_retry_available_at: Optional[float] = None
    retry_limit_reached: bool
    can_retry: bool


class MonitorStartRequest(BaseModel):
    recipient_email: Optional[str] = Field(default=None, max_length=120)


class MonitorTestEmailRequest(BaseModel):
    recipient_email: Optional[str] = Field(default=None, max_length=120)


class MonitorStatusResponse(BaseModel):
    status: Literal["STOPPED", "RUNNING", "PAUSED", "LOGIN_PAGE_AVAILABLE"]
    last_state: Optional[str] = None
    last_checked_at: Optional[str] = None
    next_check_at: Optional[str] = None
    last_http_status: Optional[int] = None
    last_error_category: Optional[str] = None
    total_checks: int
    consecutive_failures: int
    started_at: Optional[str] = None
    detected_at: Optional[str] = None
    notification_sent: bool
    notification_status: str
    notification_error: Optional[str] = None
    notification_attempts: int
    notification_next_retry_at: Optional[str] = None
    recipient_email: Optional[str] = None
    worker_pid: Optional[int] = None
    worker_running: bool
    worker_heartbeat_at: Optional[str] = None
    cooldown_until: Optional[str] = None
    updated_at: str


class MonitorTestEmailResponse(BaseModel):
    sent: bool
    method: str
    message: str


class GmailStatusResponse(BaseModel):
    client_configured: bool
    connected: bool
    token_exists: bool
    token_valid: bool
    expired: bool
    has_refresh_token: bool
    scope: str
    status_message: str


class AvailabilityDateSlots(BaseModel):
    date: str
    slots: list[str]


class PortalAvailabilityResponse(BaseModel):
    availability_state: Literal[
        "AVAILABLE",
        "FULLY BOOKED",
        "CHECKING",
        "TEMPORARILY UNAVAILABLE",
        "UNKNOWN",
    ]
    http_status: Optional[int] = None
    source_url: Optional[str] = None
    available_dates: list[AvailabilityDateSlots] = Field(default_factory=list)
    message: str
    checked_at: Optional[str] = None
    updated_at: str
    is_checking: bool


class PortalOpenResponse(BaseModel):
    launched: bool
    url: str
    message: str
    portal_state: PortalState
    dashboard_status: DashboardPortalStatus
    http_status: Optional[int] = None
    page_title: Optional[str] = None
    retries_used: int
    max_retries: int
    next_retry_delay_seconds: Optional[int] = None
    next_retry_available_at: Optional[float] = None
    retry_limit_reached: bool
    can_retry: bool


class MonitorStartRequest(BaseModel):
    recipient_email: Optional[str] = Field(default=None, max_length=120)


class MonitorTestEmailRequest(BaseModel):
    recipient_email: Optional[str] = Field(default=None, max_length=120)


class MonitorStatusResponse(BaseModel):
    status: Literal["STOPPED", "RUNNING", "PAUSED", "LOGIN_PAGE_AVAILABLE"]
    last_state: Optional[str] = None
    last_checked_at: Optional[str] = None
    next_check_at: Optional[str] = None
    last_http_status: Optional[int] = None
    last_error_category: Optional[str] = None
    total_checks: int
    consecutive_failures: int
    started_at: Optional[str] = None
    detected_at: Optional[str] = None
    notification_sent: bool
    notification_status: str
    notification_error: Optional[str] = None
    notification_attempts: int
    notification_next_retry_at: Optional[str] = None
    recipient_email: Optional[str] = None
    worker_pid: Optional[int] = None
    worker_running: bool
    worker_heartbeat_at: Optional[str] = None
    cooldown_until: Optional[str] = None
    updated_at: str


class MonitorTestEmailResponse(BaseModel):
    sent: bool
    method: str
    message: str


class GmailStatusResponse(BaseModel):
    client_configured: bool
    connected: bool
    token_exists: bool
    token_valid: bool
    expired: bool
    has_refresh_token: bool
    scope: str
    status_message: str


class AvailabilityDateSlots(BaseModel):
    date: str
    slots: list[str]


class PortalAvailabilityResponse(BaseModel):
    availability_state: Literal[
        "AVAILABLE",
        "FULLY BOOKED",
        "CHECKING",
        "TEMPORARILY UNAVAILABLE",
        "UNKNOWN",
    ]
    http_status: Optional[int] = None
    source_url: Optional[str] = None
    available_dates: list[AvailabilityDateSlots] = Field(default_factory=list)
    message: str
    checked_at: Optional[str] = None
    updated_at: str

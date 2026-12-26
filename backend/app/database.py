"""SQLite persistence layer for SABARI MITRA."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from .config import PILGRIM_COUNT, get_db_path


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


DEFAULT_PROGRESS = {
    "details_prepared": False,
    "portal_opened": False,
    "user_logged_in": False,
    "details_checked": False,
    "booking_completed_by_user": False,
    "confirmation_pdf_saved": False,
}


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with WAL mode, busy timeout, and foreign keys."""
    conn = sqlite3.connect(str(get_db_path()), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Initialize SQLite schema and seed default 10 pilgrim slots & 2 batches."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS pilgrims (
                id INTEGER PRIMARY KEY CHECK (id >= 1 AND id <= 10),
                display_label TEXT NOT NULL,
                batch_assignment INTEGER NULL CHECK (batch_assignment IN (1, 2)),
                selected INTEGER NOT NULL DEFAULT 1 CHECK (selected IN (0, 1))
            );

            CREATE TABLE IF NOT EXISTS booking_preparations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                darshan_date TEXT NOT NULL,
                route_preference TEXT NOT NULL,
                preferred_time_slot TEXT NULL,
                nominee_name TEXT NOT NULL,
                nominee_age INTEGER NOT NULL,
                nominee_relationship TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS batches (
                batch_number INTEGER PRIMARY KEY CHECK (batch_number IN (1, 2)),
                label TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('Not Started', 'In Progress', 'Confirmed', 'Needs Attention')
                ),
                progress_json TEXT NOT NULL,
                booking_preparation_id INTEGER NULL,
                confirmed_at TEXT NULL,
                booking_reference TEXT NULL,
                notes TEXT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (booking_preparation_id) REFERENCES booking_preparations(id)
                    ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS booking_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_number INTEGER NOT NULL CHECK (batch_number IN (1, 2)),
                darshan_date TEXT NOT NULL,
                route_preference TEXT NOT NULL,
                preferred_time_slot TEXT NULL,
                nominee_name TEXT NOT NULL,
                nominee_age INTEGER NOT NULL,
                nominee_relationship TEXT NOT NULL,
                pilgrim_labels_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('Confirmed', 'Needs Attention', 'Pending')
                ),
                user_confirmed_success INTEGER NOT NULL DEFAULT 0 CHECK (user_confirmed_success IN (0, 1)),
                confirmation_datetime TEXT NULL,
                booking_reference TEXT NULL,
                pdf_filename TEXT NULL,
                pdf_stored_name TEXT NULL,
                pdf_size_bytes INTEGER NULL,
                notes TEXT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS monitor_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                status TEXT NOT NULL CHECK (
                    status IN ('STOPPED', 'RUNNING', 'PAUSED', 'LOGIN_PAGE_AVAILABLE')
                ),
                last_state TEXT NULL,
                last_checked_at TEXT NULL,
                next_check_at TEXT NULL,
                last_http_status INTEGER NULL,
                last_error_category TEXT NULL,
                total_checks INTEGER NOT NULL DEFAULT 0,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                started_at TEXT NULL,
                detected_at TEXT NULL,
                notification_sent INTEGER NOT NULL DEFAULT 0 CHECK (notification_sent IN (0, 1)),
                notification_status TEXT NOT NULL DEFAULT 'Not Sent',
                notification_error TEXT NULL,
                notification_attempts INTEGER NOT NULL DEFAULT 0,
                notification_next_retry_at TEXT NULL,
                recipient_email TEXT NULL,
                worker_pid INTEGER NULL,
                worker_heartbeat_at TEXT NULL,
                cooldown_until TEXT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS portal_availability (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                availability_state TEXT NOT NULL CHECK (
                    availability_state IN (
                        'CHECKING',
                        'AVAILABLE',
                        'FULLY BOOKED',
                        'TEMPORARILY UNAVAILABLE',
                        'UNKNOWN'
                    )
                ),
                http_status INTEGER NULL,
                source_url TEXT NULL,
                available_dates_json TEXT NOT NULL DEFAULT '[]',
                message TEXT NOT NULL,
                checked_at TEXT NULL,
                updated_at TEXT NOT NULL
            );
                        CREATE TABLE IF NOT EXISTS browser_commands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                command TEXT NOT NULL CHECK (
                    command IN (
                        'OPEN_PORTAL',
                        'CHECK_AVAILABILITY',
                        'CLOSE_BROWSER'
                    )
                ),
                status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
                    status IN (
                        'PENDING',
                        'PROCESSING',
                        'COMPLETED',
                        'FAILED'
                    )
                ),
                arguments_json TEXT NOT NULL DEFAULT '{}',
                result_json TEXT NULL,
                error_message TEXT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_browser_commands_status
            ON browser_commands(status, id);
            """
        )

        # Safe migration for existing SQLite databases missing cooldown_until
        cols = {
            r[1]
            for r in conn.execute("PRAGMA table_info(monitor_state)").fetchall()
        }
        if "cooldown_until" not in cols:
            conn.execute("ALTER TABLE monitor_state ADD COLUMN cooldown_until TEXT NULL")

        seed_defaults(conn)


def seed_defaults(conn: sqlite3.Connection) -> None:
    """Ensure exactly 10 pilgrim slots and 2 batch records exist."""
    existing_pilgrims = conn.execute("SELECT COUNT(*) AS cnt FROM pilgrims").fetchone()["cnt"]
    if existing_pilgrims == 0:
        for i in range(1, PILGRIM_COUNT + 1):
            batch = 1 if i <= 5 else 2
            conn.execute(
                """
                INSERT INTO pilgrims (id, display_label, batch_assignment, selected)
                VALUES (?, ?, ?, 1)
                """,
                (i, f"Pilgrim {i}", batch),
            )

    now = utc_now_iso()
    progress_str = json.dumps(DEFAULT_PROGRESS)

    batch_defs = [
        (1, "First five pilgrims"),
        (2, "Next five pilgrims"),
    ]
    for batch_num, label in batch_defs:
        row = conn.execute(
            "SELECT batch_number FROM batches WHERE batch_number = ?", (batch_num,)
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO batches (
                    batch_number, label, status, progress_json,
                    booking_preparation_id, confirmed_at, booking_reference, notes, updated_at
                ) VALUES (?, ?, 'Not Started', ?, NULL, NULL, NULL, NULL, ?)
                """,
                (batch_num, label, progress_str, now),
            )

    monitor_row = conn.execute("SELECT id FROM monitor_state WHERE id = 1").fetchone()
    if monitor_row is None:
        conn.execute(
            """
            INSERT INTO monitor_state (
                id, status, last_state, last_checked_at, next_check_at,
                last_http_status, last_error_category, total_checks,
                consecutive_failures, started_at, detected_at,
                notification_sent, notification_status, notification_error,
                notification_attempts, notification_next_retry_at,
                recipient_email, worker_pid, worker_heartbeat_at, updated_at
            ) VALUES (
                1, 'STOPPED', NULL, NULL, NULL,
                NULL, NULL, 0,
                0, NULL, NULL,
                0, 'Not Sent', NULL,
                0, NULL,
                NULL, NULL, NULL, ?
            )
            """,
            (now,),
        )

    avail_row = conn.execute("SELECT id FROM portal_availability WHERE id = 1").fetchone()
    if avail_row is None:
        conn.execute(
            """
            INSERT INTO portal_availability (
                id, availability_state, http_status, source_url,
                available_dates_json, message, checked_at, updated_at
            ) VALUES (
                1, 'UNKNOWN', NULL, NULL,
                '[]', 'Official portal availability has not been checked yet.', NULL, ?
            )
            """,
            (now,),
        )


def reset_all_local_data() -> None:
    """Clear all local data and re-seed default 10 pilgrims and 2 batches."""
    with get_connection() as conn:
        conn.execute("DELETE FROM booking_history")
        conn.execute("DELETE FROM batches")
        conn.execute("DELETE FROM booking_preparations")
        conn.execute("DELETE FROM pilgrims")
        conn.execute("DELETE FROM monitor_state")
        conn.execute("DELETE FROM portal_availability")
        conn.execute("DELETE FROM browser_commands")
        seed_defaults(conn)


def enqueue_browser_command(
    command: str,
    arguments: dict | None = None,
) -> int:
    """Insert a browser command and return its ID."""

    allowed_commands = {
        "OPEN_PORTAL",
        "CHECK_AVAILABILITY",
        "CLOSE_BROWSER",
    }

    if command not in allowed_commands:
        raise ValueError(f"Unsupported browser command: {command}")

    now = utc_now_iso()

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO browser_commands (
                command,
                status,
                arguments_json,
                created_at,
                updated_at
            )
            VALUES (?, 'PENDING', ?, ?, ?)
            """,
            (
                command,
                json.dumps(arguments or {}),
                now,
                now,
            ),
        )

        return cursor.lastrowid


def claim_browser_command() -> dict | None:
    """Atomically claim the oldest pending browser command."""

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM browser_commands
            WHERE status = 'PENDING'
            ORDER BY id ASC
            LIMIT 1
            """
        ).fetchone()

        if row is None:
            return None

        now = utc_now_iso()

        cursor = conn.execute(
            """
            UPDATE browser_commands
            SET status = 'PROCESSING',
                updated_at = ?
            WHERE id = ?
              AND status = 'PENDING'
            """,
            (now, row["id"]),
        )

        if cursor.rowcount != 1:
            return None

        return dict(row)


def complete_browser_command(
    command_id: int,
    result: dict,
) -> None:
    """Save a successful browser command result."""

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE browser_commands
            SET status = 'COMPLETED',
                result_json = ?,
                error_message = NULL,
                updated_at = ?
            WHERE id = ?
            """,
            (
                json.dumps(result),
                utc_now_iso(),
                command_id,
            ),
        )


def fail_browser_command(
    command_id: int,
    error_message: str,
) -> None:
    """Save a failed browser command without exposing credentials."""

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE browser_commands
            SET status = 'FAILED',
                error_message = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                error_message[:1000],
                utc_now_iso(),
                command_id,
            ),
        )


def get_browser_command(command_id: int) -> dict | None:
    """Retrieve a browser command and decode its JSON fields."""

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM browser_commands
            WHERE id = ?
            """,
            (command_id,),
        ).fetchone()

        if row is None:
            return None

        result = dict(row)
        result["arguments"] = json.loads(
            result.pop("arguments_json")
        )

        raw_result = result.pop("result_json")
        result["result"] = (
            json.loads(raw_result) if raw_result else None
        )

        return result


def recover_processing_browser_commands() -> int:
    """Requeue unfinished commands after a worker restart."""

    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE browser_commands
            SET status = 'PENDING',
                updated_at = ?
            WHERE status = 'PROCESSING'
            """,
            (utc_now_iso(),),
        )

        return cursor.rowcount


def get_active_cooldown(now: datetime | None = None) -> str | None:
    """Return ISO timestamp if a shared portal cooldown is currently active, else None."""
    ref = now or datetime.now(timezone.utc)
    with get_connection() as conn:
        row = conn.execute(
            "SELECT cooldown_until FROM monitor_state WHERE id = 1"
        ).fetchone()
        if not row or not row["cooldown_until"]:
            return None
        try:
            dt = datetime.fromisoformat(row["cooldown_until"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if ref < dt:
                return row["cooldown_until"]
        except Exception:
            return None
    return None


def set_portal_cooldown(cooldown_until_iso: str | None) -> None:
    """Persist shared portal cooldown timestamp in SQLite."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE monitor_state SET cooldown_until = ?, updated_at = ? WHERE id = 1",
            (cooldown_until_iso, utc_now_iso()),
        )


def get_active_browser_command(command: str) -> int | None:
    """Return ID of an existing PENDING or PROCESSING command of the same type, if any."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id FROM browser_commands
            WHERE command = ? AND status IN ('PENDING', 'PROCESSING')
            ORDER BY id ASC
            LIMIT 1
            """,
            (command,),
        ).fetchone()
        return int(row["id"]) if row else None


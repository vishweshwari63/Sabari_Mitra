"""Phase 6 operational tests: /api/health, backup/restore, and isolated recovery."""

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.config import get_db_path
from backend.app.database import (
    enqueue_browser_command,
    get_browser_command,
    init_db,
    recover_processing_browser_commands,
    set_portal_cooldown,
)
from backend.services.portal_monitor import (
    acquire_worker_lock,
    get_monitor_state_dict,
    release_worker_lock,
)


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("SABARI_MITRA_DATA_DIR", str(data_dir))
    init_db()
    with TestClient(app_main.app) as c:
        yield c, tmp_path


def test_health_endpoint_reports_all_operational_fields_without_claiming_portal_ok(isolated_env):
    c, _ = isolated_env
    future_iso = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
    set_portal_cooldown(future_iso)

    res = c.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["cooldown_active"] is True
    assert body["cooldown_until"] == future_iso
    assert body["portal_accessible"] is False
    for key in (
        "worker_running",
        "worker_pid",
        "worker_lock_held",
        "worker_heartbeat_at",
        "browser_active",
        "last_checked_at",
        "last_state",
        "detected_at",
    ):
        assert key in body


def test_sqlite_online_backup_and_restore_integrity(isolated_env):
    c, tmp_path = isolated_env
    pilgrims = c.get("/api/pilgrims").json()
    c.put(
        "/api/pilgrims",
        json={"pilgrims": [{**p, "display_label": f"BackupTest {p['id']}"} for p in pilgrims]},
    )

    backup_path = tmp_path / "backup_test.db"
    src = sqlite3.connect(str(get_db_path()))
    dst = sqlite3.connect(str(backup_path))
    src.backup(dst)
    dst.close()
    src.close()

    # Verify restored DB integrity and preserved rows
    restored = sqlite3.connect(str(backup_path))
    assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert restored.execute("SELECT COUNT(*) FROM pilgrims").fetchone()[0] == 10
    first_label = restored.execute("SELECT display_label FROM pilgrims WHERE id = 1").fetchone()[0]
    assert first_label == "BackupTest 1"
    restored.close()


def test_isolated_worker_crash_command_recovery_and_lock(isolated_env):
    import os

    pid = os.getpid()
    assert acquire_worker_lock(pid) is True
    assert acquire_worker_lock(pid + 12345) is False

    # Enqueue command and simulate crash mid-PROCESSING
    cmd_id = enqueue_browser_command("OPEN_PORTAL", {"target": "login"})
    from backend.app.database import claim_browser_command

    claimed = claim_browser_command()
    assert claimed["id"] == cmd_id
    assert get_browser_command(cmd_id)["status"] == "PROCESSING"

    # Simulate restart recovery
    recovered = recover_processing_browser_commands()
    assert recovered == 1
    assert get_browser_command(cmd_id)["status"] == "PENDING"

    state = get_monitor_state_dict()
    assert state["worker_running"] is True
    release_worker_lock(pid)

# SABARI MITRA — 24/7 Production Deployment Architecture

## 1. Hosting Evaluation

| Option | Persistent Chrome Profile | Independent 24/7 Worker | Persistent SQLite/PDFs | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **Vercel / Netlify Serverless** | No | No | No (ephemeral) | **Not Suitable** |
| **Always-On Linux VPS (Hetzner / DigitalOcean / Lightsail)** | Yes (`sabari_chrome_profile/`) | Yes (`systemd` service) | Yes (local SSD volume) | **Recommended** |
| **Persistent Container Host (Fly.io / Railway with Volume)** | Yes (with Xvfb) | Yes (2nd process) | Yes (mounted volume) | Viable (more complex) |
| **Local Windows PC + Task Scheduler** | Yes | Yes | Yes | **Free / Simplest for single owner** |

### Recommended Cloud Architecture (Always-On VPS)
- **Single-user Always-On Ubuntu 24.04 VPS** (2 vCPU, 4 GB RAM, 40 GB SSD): **~\$6–\$12/month**.
- **Process Supervision (`systemd`)**:
  - `sabari-mitra-api.service`: Runs `uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`
  - `sabari-mitra-worker.service`: Runs `python -m backend.services.monitor_worker` under `Xvfb :99` (virtual display for visible Playwright Chromium)
- **Reverse Proxy & HTTPS**: Caddy or Nginx terminating TLS (`443 -> 127.0.0.1:8000` + serving `frontend/dist/`) with Basic Auth / Tailscale / WireGuard VPN so **only the owner** can access the dashboard.
- **Secure Manual Browser Interaction (OTP / CAPTCHA / Login)**:
  - Never expose Chrome DevTools (`--remote-debugging-port`) or unauthenticated VNC to the public internet.
  - Bind VNC/noVNC strictly to `127.0.0.1` and connect over an **SSH tunnel** (`ssh -L 5900:127.0.0.1:5900 user@vps`) or Tailscale.

---

## 2. Database & Backup Strategy

- **SQLite with WAL Mode**: Configured with `PRAGMA journal_mode = WAL`, `PRAGMA busy_timeout = 5000`, and `PRAGMA foreign_keys = ON`. Suitable for single-owner 24/7 VPS or local Windows deployment with persistent disk.
- **Never deploy SQLite on ephemeral storage.**
- **Automated Daily Backup**: Run `sqlite3 backend/data/sabari_mitra.db ".backup 'backups/sabari_mitra_$(date +%F).db'"` via cron/Task Scheduler.
- **PostgreSQL Migration Path (if multi-user scaling is ever needed)**: Replace `get_connection()` in `backend/app/database.py` with `psycopg` connection pool, convert `INTEGER PRIMARY KEY AUTOINCREMENT` to `SERIAL PRIMARY KEY`, and migrate rows via a one-off Python script after backing up `sabari_mitra.db`.

---

## 3. Log Rotation & Health Monitoring

- `backend/data/portal_monitor.log` uses `RotatingFileHandler` (5 MB max × 5 backups).
- Monitor `GET /api/health` (verifies SQLite `SELECT 1`, `monitor_status`, `worker_running`, and `cooldown_until`).

# SABARI MITRA — Local Sabarimala Virtual-Q Booking Assistant

**SABARI MITRA** is a local-only desktop booking companion designed to help a devotee prepare and manage Sabarimala Virtual-Q bookings for 10 pilgrims in two separate batches of five using the official portal (`https://sabarimalaonline.org/`).

> **Important:** SABARI MITRA is a booking preparation assistant, **not** an unofficial booking service or portal bot. It never stores passwords, OTPs, cookies, Aadhaar numbers, or identity documents, and it never automates login, form filling, profile selection, or booking submission.

---

## Features

- **7-Page Responsive Interface**
  1. **Dashboard** — Darshan date, route, time slot, overall progress, and Batch 1 / Batch 2 cards.
  2. **Pilgrim Batch Selection** — Manage 10 local display labels, assign into Batch 1 (first 5) and Batch 2 (next 5), and toggle selection before booking.
  3. **Booking Preparation** — Step 1 booking & nominee details with local validation and duplicate protection warnings, plus Step 2 official portal launcher.
  4. **Batch 1 Status** — 6-step progress checklist, preparation summary, manual portal checklist, and explicit user confirmation modal.
  5. **Batch 2 Status** — Locked until Batch 1 is confirmed by the user; provides "Open Portal Again" and Batch 2 confirmation flow.
  6. **Booking History** — Attach genuine confirmation PDFs from the official portal, view filename, open/print PDFs, record confirmation date/time & booking reference, and resolve uncertain (`Needs Attention`) outcomes.
  7. **Settings** — Privacy guarantees and one-click local data deletion.
- **Visible Browser Launch Only** — Uses Playwright (`headless=False`) to open `https://sabarimalaonline.org/` in a normal Chromium window for manual login and booking.
- **Duplicate Booking Protection** — Warns if a pilgrim is already confirmed for the same darshan date, prevents assigning a pilgrim to both batches, and blocks Batch 2 while Batch 1 is pending or uncertain.
- **Local-Only Persistence** — Runs on `127.0.0.1` with local SQLite (`backend/data/sabari_mitra.db`) and local PDF storage (`backend/data/pdfs/`).

---

## Tech Stack

- **Frontend:** React, Vite, React Router, Lucide Icons
- **Backend:** Python, FastAPI, Pydantic, SQLite
- **Browser Launch:** Playwright (visible Chromium)

---

## Windows Setup Instructions (PowerShell)

### 1. Create Python virtual environment & install backend dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\playwright.exe install chromium
```

### 2. Install frontend dependencies

```powershell
cd frontend
npm install
cd ..
```

---

## Exact PowerShell Commands to Run the Application

### Terminal 1 — Start the FastAPI backend (`127.0.0.1:8000`)

Run from the project root using the virtual environment:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

*(Alternatively, if you `cd backend` first, run `..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.)*

### Terminal 2 — Start the React + Vite frontend (`127.0.0.1:5173`)

```powershell
cd frontend
npm run dev
```

Then open **http://127.0.0.1:5173** in your browser.

---

## Running Automated Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

To verify the production frontend build:

```powershell
cd frontend
npm run build
```

---

## 24/7 Portal Monitor Worker (Independent Background Service)

Run the standalone monitoring worker in its own PowerShell terminal (independent of FastAPI reload and browser tabs):

```powershell
.\.venv\Scripts\python.exe -m backend.services.monitor_worker
```

---

## Gmail Notification Configuration

SABARI MITRA supports **Gmail API (OAuth2)** first, with a **Gmail SMTP App Password** fallback. Never paste your regular Gmail password into the app.

### Option A: Gmail API with OAuth2 (Recommended)
1. Create an OAuth 2.0 Desktop App client in Google Cloud Console with the Gmail API enabled and download the JSON to `backend/data/gmail_credentials.json`.
2. Generate and store your local protected token at `backend/data/gmail_token.json` with scope `https://www.googleapis.com/auth/gmail.send`.
3. Optionally set `SABARI_MITRA_NOTIFY_EMAIL=you@gmail.com` (or enter the recipient on the **Portal Monitor** page) and click **Test Gmail Notification**.

### Option B: Gmail SMTP with Google App Password
Set environment variables in PowerShell before starting the backend and monitor worker:

```powershell
$env:SABARI_MITRA_GMAIL_SENDER = "you@gmail.com"
$env:SABARI_MITRA_GMAIL_APP_PASSWORD = "your-16-char-app-password"
$env:SABARI_MITRA_NOTIFY_EMAIL = "you@gmail.com"
```

---

## Windows Task Scheduler Setup (Automatic Startup & Recovery)

> Note: Windows Task Scheduler can automatically restart the monitor after a Windows reboot or logon, but it cannot run while the PC is powered off or sleeping.

1. Open **Task Scheduler** → **Create Task...**
2. **General** tab:
   - Name: `SABARI MITRA Portal Monitor`
   - Select **Run whether user is logged on or not** (or **Run only when user is logged on** if you want the visible Chromium window on your desktop).
3. **Triggers** tab → **New...** → Begin the task: **At log on** (or **At startup**).
4. **Actions** tab → **New...**:
   - Action: **Start a program**
   - Program/script: `E:\PROJECTS\Sabarimala Virtual-Q Booking Assistant\.venv\Scripts\python.exe`
   - Add arguments: `-m backend.services.monitor_worker`
   - Start in: `E:\PROJECTS\Sabarimala Virtual-Q Booking Assistant`
5. **Settings** tab:
   - Check **If the task fails, restart every: 1 minute** (up to 3 times).
   - Uncheck **Stop the task if it runs longer than...**

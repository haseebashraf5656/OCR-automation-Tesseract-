# OCR Automation Pipeline

A production-grade, fully automated OCR pipeline that watches a Google
Drive folder, extracts text from newly uploaded internship documents
using a local, completely free Tesseract OCR engine, and stores
structured results in both Google Sheets and a local SQLite database
— with zero manual intervention after setup and no cloud billing
required.

---

## 1. Project Overview

When a document image (`jpg`, `jpeg`, `png`) is uploaded to a
watched Google Drive folder, the pipeline automatically:

1. Detects the new file.
2. Computes a SHA-256 content hash and checks it against the database
   to prevent duplicate processing (never compares filenames).
3. Downloads the file and extracts metadata (size, resolution, MIME
   type, upload time, Drive file ID).
4. Runs OCR locally via Tesseract (pytesseract), with lightweight
   Pillow-based preprocessing and automatic retry with exponential
   backoff.
5. Cleans the raw OCR text (whitespace normalization, blank-line
   collapsing).
6. Persists the full record (raw + clean text, confidence, metadata,
   timings) to SQLite.
7. Appends a summary row to a Google Sheet.
8. Logs every step of the workflow to console + rotating log files.
9. Flags low-confidence results (`< 70%`) as `Needs Review` instead of
   silently marking them `Completed`.

The system is designed so that a failure processing any single
document (a corrupt image, an unreadable file, a transient OS-level
error) never crashes the pipeline — it is logged, retried, and the
pipeline continues polling.

---

## 2. Architecture

The codebase follows a layered, single-responsibility architecture:

```
app.py (entrypoint)
      │
      ▼
workflow/pipeline.py   ── orchestrates the full workflow, owns retry/
                           status-transition logic, never crashes on a
                           single document failure
      │
      ▼
services/*             ── one class per external integration or concern
  drive_service.py         Google Drive: list/download/shareable link
  ocr_service.py           Local Tesseract OCR (pytesseract): text + confidence
  sheets_service.py        Google Sheets: append result rows
  database_service.py      SQLite: only module doing ORM CRUD
  duplicate_service.py     SHA-256-based duplicate detection
  metadata_service.py      Assembles file metadata
  logger_service.py        Structured logging (console + rotating file)
      │
      ▼
models/*               ── SQLAlchemy ORM models + DB session lifecycle
  database.py               engine, sessionmaker, session_scope()
  ocr_record.py             OCRRecord, DuplicateLog, ProcessingStatus enum
  error_log.py              ErrorLog

utils/*                ── small, dependency-free, reusable helpers
  hash_utils.py             SHA-256 hashing
  retry_utils.py            tenacity-based exponential backoff decorator
  image_utils.py            Pillow-based resolution/size extraction
  text_cleaner.py           OCR text normalization

config/*               ── centralized configuration & Google auth
  settings.py               loads + validates .env into a frozen dataclass
  google_auth.py            builds cached, authenticated API clients
```

**Design principles applied**

- **Single Responsibility** — each service does exactly one thing
  (Drive I/O, OCR, Sheets, persistence, hashing, cleaning, logging).
- **Dependency Inversion** — `workflow/pipeline.py` depends on service
  abstractions, not on `googleapiclient`/`pytesseract` directly.
- **DRY** — retry logic, Google auth, and logging are each implemented
  exactly once and reused everywhere.
- **Fail-safe by design** — every per-document operation is wrapped so
  one bad file cannot take down the polling loop.
- **Centralized configuration** — no module calls `os.getenv` directly
  except `config/settings.py`.

---

## 3. Workflow Diagram

```
 User uploads image
         │
         ▼
 Drive folder scanned (poll every N seconds)
         │
         ▼
 New file identified ─────────────────────────┐
         │                                     │
         ▼                                     │
 Download file → SHA-256 hash                  │
         │                                     │
         ▼                                     │
 Hash exists in DB? ── YES ──► Duplicate log ──► Skip OCR, status=Duplicate
         │
         NO
         ▼
 Extract metadata (size, resolution, MIME, upload time)
         │
         ▼
 Create Pending record in SQLite
         │
         ▼
 Run OCR (local Tesseract engine, retry x3, exponential backoff)
         │
   ┌─────┴─────┐
 success     failure (after retries)
   │             │
   ▼             ▼
 Clean text   status=Failed, ErrorLogs entry, continue polling
   │
   ▼
 confidence < 70%? ── YES ──► status=Needs Review
   │
   NO
   ▼
 status=Completed
   │
   ▼
 Update SQLite (raw + clean text, confidence, duration)
   │
   ▼
 Append row to Google Sheets
   │
   ▼
 Log completion → back to polling loop
```

---

## 4. Folder Structure

```
ocr_automation/
├── app.py
├── requirements.txt
├── README.md
├── .env.example
├── config/
│   ├── settings.py
│   └── google_auth.py
├── workflow/
│   └── pipeline.py
├── services/
│   ├── drive_service.py
│   ├── ocr_service.py
│   ├── sheets_service.py
│   ├── database_service.py
│   ├── duplicate_service.py
│   ├── metadata_service.py
│   └── logger_service.py
├── models/
│   ├── database.py
│   ├── ocr_record.py
│   └── error_log.py
├── utils/
│   ├── hash_utils.py
│   ├── retry_utils.py
│   ├── image_utils.py
│   └── text_cleaner.py
├── database/
│   └── ocr.db            (created automatically on first run)
├── logs/
│   └── pipeline.log      (created automatically on first run)
└── sql/
    └── schema.sql
```

---

## 5. Installation

```bash
git clone <this-repo>
cd ocr_automation
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Then edit `.env` with your real values (see sections below).

---

## 6. Google Cloud Setup (Drive + Sheets only)

OCR no longer uses Google Cloud, so this project only needs Drive and
Sheets access — no billing account required anywhere.

1. Create (or select) a project in the
   [Google Cloud Console](https://console.cloud.google.com/).
2. Enable these APIs for the project:
   - Google Drive API
   - Google Sheets API
3. Create a **Service Account** (IAM & Admin → Service Accounts) and
   download its JSON key file. No special roles are required for Drive
   read-only + Sheets access beyond the default.
4. Save the key file at the path referenced by
   `GOOGLE_SERVICE_ACCOUNT_FILE` in your `.env` (default:
   `config/service_account.json`). **Never commit this file.**

> **Note:** If your Google account belongs to an organization/Workspace
> that blocks service-account key creation
> (`iam.disableServiceAccountKeyCreation`), use a personal Gmail
> account for this project instead, or ask your org admin to create
> the key for you.

## 7. Tesseract OCR Setup (local, free — no billing)

OCR runs entirely on your machine via
[Tesseract OCR](https://github.com/tesseract-ocr/tesseract), wrapped
by the `pytesseract` Python library. `pytesseract` itself is already
installed via `requirements.txt` — you only need to install the
Tesseract *engine* separately, since it's a native binary, not a
Python package.

### Windows

1. Download the installer from the
   [UB-Mannheim Tesseract build](https://github.com/UB-Mannheim/tesseract/wiki)
   (the most common Windows distribution).
2. Run the installer. Note the install path shown (default is usually
   `C:\Program Files\Tesseract-OCR\tesseract.exe`).
3. In your `.env` file, set:
   ```
   TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
   ```
   (Windows installers rarely add Tesseract to PATH automatically, so
   this variable is effectively required on Windows.)

### Linux (Debian/Ubuntu)

```bash
sudo apt update
sudo apt install tesseract-ocr
```

This installs `tesseract` onto your system PATH. Verify with:
```bash
tesseract --version
```
If that command works, leave `TESSERACT_CMD=` blank in `.env` — the
pipeline will find it automatically.

### macOS

```bash
brew install tesseract
```
Then verify with `tesseract --version`. As with Linux, leave
`TESSERACT_CMD=` blank if this command succeeds.

### Configuring `TESSERACT_CMD`

- **Leave it blank** if `tesseract --version` already works in your
  terminal (Tesseract is on PATH) — this is the normal case on
  Linux/macOS.
- **Set it explicitly** to the full path of the `tesseract` executable
  if it's not on PATH — this is the normal case on Windows, or if you
  installed Tesseract to a custom location.
- If misconfigured, `services/ocr_service.py` fails fast at startup
  with a clear error message (rather than failing per-document, deep
  into the pipeline) telling you exactly what to fix.

## 8. Google Drive Setup

1. Create (or choose) the Drive folder that will be watched for new
   uploads.
2. **Share the folder** with the service account's email address
   (found inside the downloaded JSON key, e.g.
   `xxxx@your-project.iam.gserviceaccount.com`) with at least
   **Viewer** access.
3. Copy the folder ID from its URL into `GOOGLE_DRIVE_FOLDER_ID`.
   Use only the ID segment between `/folders/` and any trailing `?...`
   query string — do not paste the full URL.

## 9. Google Sheets Setup

1. Create a new Google Sheet to receive OCR results.
2. **Share the sheet** with the same service account email, granting
   **Editor** access (required to append rows).
3. Copy the spreadsheet ID from its URL into
   `GOOGLE_SHEETS_SPREADSHEET_ID`.
4. Optionally rename the target worksheet tab and set
   `GOOGLE_SHEETS_WORKSHEET_NAME` to match (default: `OCR_Results`).
   The header row is created automatically on first run if missing.

---

## 10. Environment Variables

| Variable | Description | Default |
|---|---|---|
| `GOOGLE_DRIVE_FOLDER_ID` | Drive folder to watch | *required* |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | Path to service account JSON key | `config/service_account.json` |
| `GOOGLE_SHEETS_SPREADSHEET_ID` | Target spreadsheet ID | *required* |
| `GOOGLE_SHEETS_WORKSHEET_NAME` | Target worksheet/tab name | `OCR_Results` |
| `TESSERACT_CMD` | Full path to the tesseract executable (blank = use system PATH) | *(blank)* |
| `POLL_INTERVAL_SECONDS` | Drive polling interval | `30` |
| `MAX_RETRY_ATTEMPTS` | Max OCR retry attempts | `3` |
| `MIN_CONFIDENCE_THRESHOLD` | Confidence % below which status = Needs Review | `70` |
| `DOWNLOAD_DIR` | Local scratch directory for downloads | `downloads` |
| `DATABASE_URL` | SQLAlchemy connection string | `sqlite:///database/ocr.db` |
| `LOG_LEVEL` | Logging verbosity | `INFO` |
| `LOG_DIR` | Directory for log files | `logs` |

---

## 11. How to Run

```bash
# Continuous mode - polls the Drive folder forever (production usage)
python app.py

# Single-cycle mode - one scan/process pass then exit (cron / CI / testing)
python app.py --once
```

On first run, `app.py` calls `init_db()`, which creates the SQLite
database and all tables automatically from the SQLAlchemy models
(equivalent to `sql/schema.sql`, included for reference/manual setup).

---

## 12. Database Schema

See [`sql/schema.sql`](sql/schema.sql) for the full DDL. Summary:

**`ocr_records`** — one row per unique document (by SHA-256 hash):
`id, file_id, file_hash, file_name, mime_type, file_size, width,
height, upload_time, drive_link, raw_text, clean_text, confidence,
processing_status, processing_duration, created_at, updated_at`.
Indexed on `file_hash`, `processing_status`, `upload_time`.

**`error_logs`** — every exception encountered during processing:
`id, file_id, error_message, retry_attempt, timestamp, resolved`.

**`duplicate_logs`** — audit trail of every duplicate detected:
`id, file_id, file_name, file_hash, original_record_id, detected_at`.

**Status lifecycle:** `Pending → Processing → (Retrying)* →
Completed | Needs Review | Failed | Duplicate`.

---

## 13. Future Improvements

- Replace polling with Google Drive **push notifications** (watch
  channels) to eliminate polling latency entirely.
- Move from SQLite to PostgreSQL for concurrent multi-worker
  processing at scale.
- Add a lightweight FastAPI dashboard to browse `OCRRecords` and
  `ErrorLogs` without querying SQLite directly.
- Add PDF page-splitting so multi-page PDFs produce per-page OCR
  records instead of a single concatenated result.
- Introduce a message queue (e.g. Celery + Redis) so downloading and
  OCR can be parallelized across multiple workers.
- Add Prometheus-style metrics (files/hour, average confidence,
  failure rate) for operational monitoring.
- Support incremental Drive sync via `startPageToken` /
  `changes.list` instead of re-querying the full folder each cycle.

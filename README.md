# DocIntel

DocIntel is a document ingestion and verification app for invoices, receipts, scanned PDFs, images, and spreadsheets (XLSX, XLS, CSV). It extracts text deterministically where possible, runs OCR only when needed, validates totals with exact decimal math, compares documents against each other, and supports keyword plus semantic search.

Live app: https://docintel.13-205-33-205.sslip.io
Health check: https://docintel.13-205-33-205.sslip.io/api/v1/health
Walkthrough video: https://drive.google.com/file/d/1shgGBswAAl1Sdw4UQJ6Ju4UHgJiUN6O2/view?usp=sharing

## What it does

- Uploads single or batched files straight to a private Cloudflare R2 bucket and queues processing in the background (`202 Accepted`).
- Streams large PDFs in 20-page batches with per-page MongoDB checkpoints (`document_pages`), so a crash or retry only redoes unfinished pages.
- Parses digital PDFs with PyMuPDF (`pdfplumber` for tables), runs local RapidOCR + OpenCV preprocessing on scans, and falls back to Anthropic `claude-haiku-5-5` vision only for low-confidence pages.
- Reads XLSX, XLS, and CSV files with `python-calamine`, read-only `openpyxl`, and `charset-normalizer`, including modal-width header detection and formula-injection warnings.
- Validates invoice math using `Decimal` / `Decimal128` (`0.01` tolerance), checks duplicates by file hash and business key (`rapidfuzz`), keeps `raw_extraction` immutable, and logs manual edits to `revisions`.
- Cross-verifies invoices across PDFs, images, and spreadsheets (`PDF_TO_PDF`, `PDF_TO_EXCEL`, `DOC_TO_DOC`, `DOC_TO_SHEET`).
- Searches documents via MongoDB Atlas Search + Vector Search (`$rankFusion`) using local `FastEmbed` (`BAAI/bge-small-en-v1.5`, 384-dim) embeddings.
- Tracks batch upload progress (`GET /api/v1/jobs/{job_id}`) and retries only failed documents (`POST /api/v1/jobs/{job_id}/reprocess-failed`).

## Stack

- **Backend:** Python 3.12 (`uv`), FastAPI, Pydantic v2, PyMongo (`AsyncMongoClient`), ARQ + Upstash Redis, MongoDB Atlas, Cloudflare R2
- **Parsing / OCR / ML:** PyMuPDF, `pdfplumber`, `magika`, `python-calamine`, `openpyxl`, `charset-normalizer`, RapidOCR (ONNX), OpenCV, Anthropic SDK, FastEmbed
- **Frontend:** Next.js 16 (App Router, standalone output), React 19, TypeScript, Tailwind CSS v4, Biome
- **Hosting / CI:** Ubuntu EC2, systemd (`docintel-backend`, `docintel-worker`, `docintel-frontend`), Nginx + Certbot TLS, GitHub Actions

## Branches

The repo keeps `backend` and `frontend` as separate flat branches:

- `backend`: `app/`, `tests/`, `pyproject.toml`, `uv.lock`, `.env.example`, `.github/workflows/deploy-backend.yml`
- `frontend`: `src/`, `package.json`, `package-lock.json`, `next.config.ts`, `biome.json`, `.env.example`, `.github/workflows/deploy-frontend.yml`

## Main API routes (`/api/v1`)

| Method | Path | Notes |
| :--- | :--- | :--- |
| `GET` | `/health` | Checks MongoDB, Redis, and ARQ worker heartbeat |
| `POST` | `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout` | JWT auth (`PyJWT` + Argon2) with rotating `HttpOnly` refresh cookie |
| `GET` / `DELETE` | `/auth/me` | Profile fetch and password-checked account deletion |
| `POST` | `/documents/upload` | Multi-file upload to R2 + enqueue ARQ job (`202`) |
| `GET` | `/documents` | Paginated document list and summary counts |
| `GET` | `/documents/events`, `/documents/{id}/events` | Server-Sent Events for live processing status |
| `GET` | `/documents/{id}/status`, `/download-url`, `/pages` | Status, presigned R2 link, paginated pages/sheets |
| `GET` | `/documents/{id}/sheets/{sheet_index}/rows` | Paginated spreadsheet rows |
| `POST` | `/documents/{id}/reprocess` | Reprocess failed pages, extraction, or full doc (`202`) |
| `DELETE` | `/documents/{id}` | Deletes a document and related records |
| `GET` | `/jobs/{job_id}` | Batch progress and page status counts |
| `POST` | `/jobs/{job_id}/reprocess-failed` | Retries only failed/partial docs in a job (`202`) |
| `GET` | `/search` | Hybrid, keyword, or semantic search with cursor pagination |
| `GET` | `/history` | Cross-checks, manual edit revisions, and upload jobs |
| `GET` | `/cross-verify/candidates` | Eligible documents grouped by kind |
| `POST` | `/cross-verify` | Runs deterministic comparison between two documents |

## Running locally

Copy the example env file first. Real `.env` and `.env.local` files are gitignored.

### Backend (`backend` branch)

```bash
cp .env.example .env
uv sync --frozen --python 3.12

# API server
uv run uvicorn app.main:app --host 0.0.0.0 --port 8888 --reload

# ARQ worker (separate terminal)
uv run arq app.workers.worker.WorkerSettings
```

API runs at `http://localhost:8888` with Swagger docs at `http://localhost:8888/docs`.

### Frontend (`frontend` branch)

```bash
cp .env.example .env.local
# Set NEXT_PUBLIC_API_BASE_URL=http://localhost:8888/api/v1

npm ci
npm run dev
```

Frontend runs at `http://localhost:3000`.

## Checks

```bash
# Backend
uv run ruff check app/ tests/
uv run mypy app/
uv run pytest tests/ -q --ignore=tests/features/auth/test_auth_mongo_integration.py

# Frontend
npm run lint
npm run type-check
npm run build
```

Current status (2026-12-23): 78 backend tests passing, `mypy` clean across 112 files, `ruff` clean, Biome clean across 66 files, TypeScript and Next.js standalone build passing.

## CI/CD

Each branch ships a GitHub Actions workflow that runs checks on push and deploys over SSH when repo secrets are set:

- `EC2_HOST`: server IP or domain
- `EC2_USER`: SSH username (`ubuntu`)
- `EC2_SSH_KEY`: private `.pem` key contents

Optional frontend build variable: `NEXT_PUBLIC_API_BASE_URL` (defaults to `https://docintel.13-205-33-205.sslip.io/api/v1`).

## Environment variables

Backend (`.env`):

- `NODE_ENV`, `BASE_URL`, `PORT`, `CORS_ORIGINS`, `API_KEY`
- `MONGODB_URI`, `DB_NAME`, `REDIS_URL`
- `JWT_SECRET`, `JWT_REFRESH_SECRET`, `JWT_ALGORITHM`, `JWT_EXPIRES_IN`, `JWT_REFRESH_EXPIRES_IN`, `COOKIE_SECURE`, `COOKIE_SAMESITE`
- `STORAGE_PROVIDER`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `AWS_S3_BUCKET_NAME`, `S3_ENDPOINT_URL`, `PRESIGNED_URL_TTL_SECONDS`
- `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `VISION_MAX_TOKENS`, `FASTEMBED_CACHE_PATH`
- `MAX_UPLOAD_MB`, `MAX_PDF_PAGES`, `OCR_CONFIDENCE_THRESHOLD`, `MATH_ROUNDING_TOLERANCE`

Frontend (`.env.local`):

- `NEXT_PUBLIC_API_BASE_URL`
- `INTERNAL_API_BASE_URL`
- `NEXT_PUBLIC_APP_NAME`
- `NEXT_PUBLIC_API_KEY` (optional)

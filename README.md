# DocIntel: AI-Powered Document Intelligence System

Automated ingestion, OCR and text extraction, structured LLM extraction, deterministic financial validation, cross-verification (`PDF <-> PDF`, `PDF <-> Excel`, `Doc <-> Doc`, `Doc <-> Sheet`), and hybrid keyword + semantic search for business documents (invoices, receipts, scanned PDFs, images, TIFF, XLSX, XLS, and CSV). Designed to handle up to **1,000-page PDFs** without blocking HTTP requests or overflowing LLM context windows.

> **Walkthrough Video:** `TBD: add recorded 4-5 min walkthrough link before final submission`

## Live Deployment

- **Web UI and API:** `https://docintel.13-205-33-205.sslip.io`
- **Health Endpoint:** `https://docintel.13-205-33-205.sslip.io/api/v1/health`
- **API Docs (Swagger/OpenAPI):** `https://docintel.13-205-33-205.sslip.io/docs` (when exposed via `/api/v1` or local `:8888/docs`)

## Key Capabilities

- **Multi-format ingestion:** PDF (digital, hybrid, scanned), JPG, PNG, multi-page TIFF, XLSX, XLS, and CSV. Uses `magika` content detection, stream-bounded ZIP bomb checks, OLE2 encryption detection, filename sanitization, and CSV/Excel formula-injection checks.
- **Deterministic-first pipeline:** Digital PDFs via PyMuPDF and lazy `pdfplumber` table reuse. Tier 1 local OCR via `RapidOCR` (ONNX) with OpenCV preprocessing (deskew, CLAHE, illumination normalization, denoising). Tier 2 Vision escalation via Anthropic `claude-haiku-5-5` only for low-confidence, blurry, or empty high-ink pages. Spreadsheets via `python-calamine` and `openpyxl` (`read_only=True`) with streaming CSV decoding via `charset-normalizer` and modal-width header detection.
- **Async 1,000-page streaming:** `POST /api/v1/documents/upload` returns `202 Accepted` immediately. ARQ workers on Upstash Redis process PDFs in 20-page batches with per-page MongoDB checkpoints (`document_pages`, `document_sheets`, `spreadsheet_rows`).
- **Private cloud storage:** Original files live in a private Cloudflare R2 (S3) bucket and are served via short-lived presigned URLs only.
- **Hardened auth and API security:** JWT (`PyJWT`) + Argon2 (`pwdlib[argon2]`), email whitespace/case normalization, `HttpOnly` refresh cookie with rotation, Redis `jti` revocation on `/logout` and `/refresh`, `Origin` validation, explicit CORS allowlists, per-user upload rate limiting, and Redis `SET NX EX` locks on dedup and `/reprocess`.
- **Financial validation and cross-verification:** Pure `Decimal` / `Decimal128` arithmetic checks (`+/-0.01` tolerance), multi-layer duplicate detection (SHA-256 + normalized business key + RapidFuzz), immutable `raw_extraction` with append-only `revisions`, and deterministic cross-verification (`PDF_TO_PDF`, `PDF_TO_EXCEL`, `DOC_TO_DOC`, `DOC_TO_SHEET`) with fuzzy line-item matching.
- **Unified search:** Single MongoDB Atlas database (`AI_Task`) combining Atlas Search (`chunks_lexical_index`) and Atlas Vector Search (`chunks_vector_index`, `384`-dim `FastEmbed` `BAAI/bge-small-en-v1.5`) via `$rankFusion`, plus keyset cursor pagination and Redis query caching.
- **Batch job tracking and retry:** `GET /api/v1/jobs/{job_id}` returns owner-scoped batch progress and page aggregates; `POST /api/v1/jobs/{job_id}/reprocess-failed` retries only failed or partial documents (`202 Accepted`).
- **History and Review UI:** Next.js `16` (App Router, React `19`, TypeScript, Tailwind CSS `v4`, Light "Porcelain & Ice Glass" theme with vendored `liquid-glass` optics) featuring auth, hero bulk upload, merged History + Advanced Search, `/verify` cross-check workspace, `/history` audit view with job retry, paginated page/table inspection, and responsive mobile card layouts.

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| Frontend | Next.js `16` (App Router, standalone), React `19`, TypeScript, Tailwind CSS `v4`, Biome `v2`, Liquid Glass |
| Backend API | Python 3.12 (`uv`), FastAPI (`PORT=8888`), Pydantic v2, PyMongo native `AsyncMongoClient` |
| Queue and Worker | Upstash Redis (`rediss://`) + ARQ async worker (JSON serializer, `poll_delay=1.5`) |
| Database and Search | MongoDB Atlas (`DB_NAME=AI_Task`, `Decimal128`) + Atlas Search + Atlas Vector Search (`$rankFusion`) |
| Object Storage | Private Cloudflare R2 (`STORAGE_PROVIDER=s3`, presigned URLs only) |
| Document Parsing | `pymupdf`, `pdfplumber`, `magika`, `pandas`, `python-calamine`, `openpyxl`, `charset-normalizer` |
| OCR | Tier 1: `rapidocr` (ONNX) + OpenCV IQA. Tier 2: Anthropic `claude-haiku-5-5` Vision fallback |
| LLM and Embeddings | Anthropic `claude-haiku-5-5` (default) / `claude-sonnet-5-6` (escalation); local `FastEmbed` (`BAAI/bge-small-en-v1.5`, 384-dim) |
| CI/CD | GitHub Actions (`deploy-backend.yml` on `backend`, `deploy-frontend.yml` on `frontend`) |
| Runtime | AWS EC2 Ubuntu + `systemd` (`docintel-backend`, `docintel-worker`, `docintel-frontend`) + Nginx + Certbot TLS |

## Repository Branches

This repository uses two flattened orphan branches:

### `backend` branch

```text
.
├── .github/workflows/deploy-backend.yml   # CI (ruff, mypy, pytest) + EC2 deploy
├── .env.example                           # Environment variable template (no secrets)
├── .gitignore
├── README.md
├── pyproject.toml
├── uv.lock
├── app/                                   # FastAPI API, ARQ worker, feature modules
└── tests/                                 # Automated pytest suite (78 unit/API tests)
```

### `frontend` branch

```text
.
├── .github/workflows/deploy-frontend.yml  # CI (Biome, tsc, standalone build) + EC2 deploy
├── .env.example                           # Environment variable template (no secrets)
├── .gitignore
├── README.md
├── biome.json
├── next.config.ts                         # output: "standalone"
├── package.json
├── package-lock.json
├── postcss.config.mjs
├── tsconfig.json
└── src/                                   # Next.js App Router pages and feature modules
```

## Key API Endpoints (`/api/v1`)

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | MongoDB, Redis, and ARQ worker readiness check |
| `POST` | `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout` | JWT + Argon2 auth with rotating `HttpOnly` refresh cookie |
| `GET` / `DELETE` | `/auth/me` | Current user profile and password-verified account deletion |
| `POST` | `/documents/upload` | Multi-file async upload to private R2 + ARQ enqueue (`202 Accepted`) |
| `GET` | `/documents` | Paginated document list with summary counts |
| `GET` | `/documents/events`, `/documents/{document_id}/events` | Live SSE processing updates |
| `GET` | `/documents/{document_id}/status`, `/download-url`, `/pages` | Status, presigned R2 URL, and paginated pages/sheets |
| `GET` | `/documents/{document_id}/sheets/{sheet_index}/rows` | Paginated spreadsheet rows |
| `POST` | `/documents/{document_id}/reprocess` | Reprocess failed pages, extraction, or full document (`202 Accepted`) |
| `DELETE` | `/documents/{document_id}` | Cascade delete document and related records |
| `GET` | `/jobs/{job_id}` | Owner-scoped batch progress and page aggregates |
| `POST` | `/jobs/{job_id}/reprocess-failed` | Retry only failed or partial documents in a batch (`202 Accepted`) |
| `GET` | `/search` | Hybrid (`$rankFusion`), keyword, or semantic search with cursor pagination |
| `GET` | `/history` | Cross-checks, manual edit revisions, and upload jobs |
| `GET` | `/cross-verify/candidates` | Eligible documents grouped by file kind |
| `POST` | `/cross-verify` | Deterministic invoice comparison (`PDF_TO_PDF`, `PDF_TO_EXCEL`, `DOC_TO_DOC`, `DOC_TO_SHEET`) |

## Local Setup

> **Note:** Real `.env` and `.env.local` files are gitignored and never committed. Copy from `.env.example` on a new machine.

### Backend (`backend` branch)

```bash
cp .env.example .env
# Fill in MONGODB_URI, JWT_SECRET, JWT_REFRESH_SECRET, REDIS_URL, AWS_* (R2), and ANTHROPIC_API_KEY

uv sync --frozen --python 3.12

# Terminal 1: FastAPI API
uv run uvicorn app.main:app --host 0.0.0.0 --port 8888 --reload

# Terminal 2: ARQ background worker
uv run arq app.workers.worker.WorkerSettings
```

### Frontend (`frontend` branch)

```bash
cp .env.example .env.local
# Set NEXT_PUBLIC_API_BASE_URL=http://localhost:8888/api/v1

npm ci
npm run dev
```

- **Local Frontend:** `http://localhost:3000`
- **Local Backend API and OpenAPI Docs:** `http://localhost:8888/docs`

## Verification Commands

```bash
# Backend branch
uv run ruff check app/ tests/
uv run mypy app/
uv run pytest tests/ -q --ignore=tests/features/auth/test_auth_mongo_integration.py

# Frontend branch
npm run lint
npm run type-check
npm run build
```

Latest verified status (2026-12-23): `78` backend pytest tests passing (`19.86s`, excluding opt-in MongoDB index test), `mypy app/` clean on `112` source files, `ruff check app/ tests/` clean, frontend Biome (`66` files), TypeScript (`tsc --noEmit`), and Next.js `16.5.3` standalone build clean.

## CI/CD Setup (GitHub Actions)

Both branches ship matching workflows (`.github/workflows/deploy-backend.yml` and `.github/workflows/deploy-frontend.yml`). To enable automatic EC2 deployment on push, add these Repository Secrets in GitHub (`Settings -> Secrets and variables -> Actions`):

- `EC2_HOST`: server IP or hostname
- `EC2_USER`: SSH user (`ubuntu`)
- `EC2_SSH_KEY`: contents of the private SSH `.pem` key

Optional repository variable for frontend build:

- `NEXT_PUBLIC_API_BASE_URL` (defaults to `https://docintel.13-205-33-205.sslip.io/api/v1`)

## Environment Variables (Names Only)

### Backend (`.env`)

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `BASE_URL` / `PORT` | Yes | `0.0.0.0` / `8888` | FastAPI bind host and port |
| `MONGODB_URI` / `DB_NAME` | Yes | - / `AI_Task` | MongoDB Atlas connection URI and database name |
| `JWT_SECRET` / `JWT_REFRESH_SECRET` | Yes | - | Separate signing secrets for access and refresh JWTs |
| `JWT_ALGORITHM` / `JWT_EXPIRES_IN` / `JWT_REFRESH_EXPIRES_IN` | Yes | `HS256` / `15m` / `30d` | JWT algorithm and expiry durations |
| `REFRESH_COOKIE_NAME` / `COOKIE_SAMESITE` / `COOKIE_SECURE` | No | `refresh_token` / `lax` / auto | Refresh cookie config (`secure` auto-enables outside `development`) |
| `REDIS_URL` | Yes | - | Upstash Redis TLS URI (`rediss://...`) for ARQ, locks, rate limit, `jti` revocation |
| `STORAGE_PROVIDER` | Yes | `s3` | Storage backend selector (`s3` for Cloudflare R2) |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | Yes | - | Cloudflare R2 access credentials |
| `AWS_REGION` / `AWS_S3_BUCKET_NAME` | Yes | `auto` / - | R2 region and private bucket name |
| `S3_ENDPOINT_URL` | Yes | - | Cloudflare R2 S3-compatible endpoint |
| `ANTHROPIC_API_KEY` | Yes (for Vision/LLM) | - | Anthropic API key for Tier 2 Vision OCR and LLM extraction |
| `ANTHROPIC_MODEL` | No | `claude-haiku-5-5` | Default Anthropic model |
| `VISION_MAX_TOKENS` / `VISION_TIMEOUT_SECONDS` | No | `4096` / `30.0` | Token and timeout caps for Tier 2 Vision calls |
| `FASTEMBED_CACHE_PATH` | No | default cache | Shared path for `BAAI/bge-small-en-v1.5` embedding model |
| `API_KEY` | No | unset | Optional `X-API-Key` guard for `/api/v1/*` |
| `CORS_ORIGINS` | Yes | `http://localhost:3000` | Comma-separated allowed origins |
| `MAX_UPLOAD_MB` / `MAX_FILES_PER_BATCH` / `MAX_BATCH_MB` | No | `100` / `20` / `250` | Upload size and batch guardrails |
| `UPLOAD_RATE_LIMIT_PER_MINUTE` | No | `30` | Per-user fixed-window Redis upload limit |
| `MAX_PDF_PAGES` / `PDF_BATCH_SIZE` | No | `2000` / `20` | PDF page limit and chunk size |
| `OCR_CONFIDENCE_THRESHOLD` | No | `0.72` | Below this, escalate from RapidOCR to Tier 2 Vision |
| `PRESIGNED_URL_TTL_SECONDS` | No | `600` | Expiration window for private R2 download URLs |
| `MATH_ROUNDING_TOLERANCE` | No | `0.01` | Tolerance for deterministic financial checks (`Decimal`) |

### Frontend (`.env.local`)

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `NEXT_PUBLIC_API_BASE_URL` | Yes | `http://localhost:8888/api/v1` | Browser-side backend API base URL |
| `INTERNAL_API_BASE_URL` | No | `http://localhost:8888/api/v1` | Server-side Next.js API base URL |
| `NEXT_PUBLIC_APP_NAME` | No | `DocIntel` | Displayed application title |
| `NEXT_PUBLIC_API_KEY` | No | unset | Sent as `X-API-Key` if backend `API_KEY` is enabled |

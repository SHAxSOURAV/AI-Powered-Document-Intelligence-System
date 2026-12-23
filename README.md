# DocIntel: AI-Powered Document Intelligence System

Automated ingestion, OCR and text extraction, structured LLM extraction, deterministic financial validation, cross-verification (`PDF <-> PDF`, `PDF <-> Excel`), and hybrid keyword + semantic search for business documents (invoices, receipts, scanned PDFs, images, TIFF, XLSX, XLS, and CSV). Designed to scale up to **1,000-page PDFs** without blocking HTTP requests or overflowing LLM context windows.

> **Walkthrough Video:** `TBD: add recorded 4-5 min walkthrough link before final submission`

## Key Capabilities

- **Multi-format ingestion:** PDF (digital, hybrid, garbled CMap, scanned), JPG, PNG, multi-page TIFF, XLSX, XLS, and CSV. Uses `magika` content detection, stream-bounded ZIP bomb checks, OLE2 encryption detection, filename sanitization, and CSV/Excel formula-injection checks.
- **Deterministic-first pipeline:** Digital PDFs via PyMuPDF and lazy `pdfplumber` table reuse. Tier 1 local OCR via `RapidOCR` (ONNX) with conditional OpenCV preprocessing (deskew, CLAHE, illumination normalization, denoising). Tier 2 Vision escalation via Anthropic `claude-haiku-5-5` only for low-confidence, blurry, or empty high-ink pages. Spreadsheets via `python-calamine` and `openpyxl` (`read_only=True`) with streaming CSV decoding via `charset-normalizer`.
- **Async 1,000-page streaming:** `POST /api/v1/documents/upload` returns `202 Accepted` immediately. ARQ workers on Upstash Redis process PDFs in 20-page batches with per-page MongoDB checkpoints (`document_pages`, `document_sheets`, `spreadsheet_rows`).
- **Private cloud storage:** Original files live in a **private Cloudflare R2 (S3)** bucket and are served via short-lived presigned URLs only (never via a public CDN).
- **Hardened auth and API security:** JWT (`PyJWT`) + Argon2 (`pwdlib[argon2]`), `HttpOnly` refresh cookie with rotation, Redis `jti` revocation on `/logout` and `/refresh`, `Origin` validation, explicit CORS allowlists, per-user upload rate limiting, and Redis `SET NX EX` locks on dedup and `/reprocess`.
- **Financial validation and cross-verification:** Pure `Decimal` / `Decimal128` arithmetic checks (`+/-0.01` tolerance), multi-layer duplicate detection (SHA-256 + normalized business key + RapidFuzz), immutable `raw_extraction` with append-only `revisions`, and deterministic cross-verification (`PDF_TO_PDF`, `PDF_TO_EXCEL`, `DOC_TO_DOC`, `DOC_TO_SHEET`) with fuzzy line-item matching.
- **Unified search:** Single MongoDB Atlas database (`AI_Task`) combining Atlas Search (`chunks_lexical_index`) and Atlas Vector Search (`chunks_vector_index`, `384`-dim `FastEmbed` `BAAI/bge-small-en-v1.5`) via `$rankFusion`, plus keyset cursor pagination and Redis query caching.
- **Batch job tracking and retry:** `GET /api/v1/jobs/{job_id}` returns owner-scoped batch progress and page aggregates; `POST /api/v1/jobs/{job_id}/reprocess-failed` retries only failed/partial documents (`202 Accepted`).
- **History and Review UI:** Next.js `16` (App Router, React `19`, TypeScript, Tailwind CSS `v4`, Light "Porcelain & Ice Glass" theme with vendored `liquid-glass` optics) featuring auth, hero bulk upload, merged History + Advanced Search, `/verify` cross-check workspace, `/history` audit view with job retry, paginated page/table inspection, and responsive mobile card layouts.

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| Frontend | Next.js `16` (App Router), React `19`, TypeScript, Tailwind CSS `v4`, Biome `v2`, Liquid Glass |
| Backend API | Python 3.12 (`uv`), FastAPI (`PORT=8888`), Pydantic v2, PyMongo native `AsyncMongoClient` |
| Queue and Worker | Upstash Redis (`rediss://`) + ARQ async worker (JSON serializer, `poll_delay=1.5`) |
| Database and Search | MongoDB Atlas (`DB_NAME=AI_Task`, `Decimal128`) + Atlas Search + Atlas Vector Search (`$rankFusion`) |
| Object Storage | Private Cloudflare R2 (`STORAGE_PROVIDER=s3`, presigned URLs only) |
| Document Parsing | `pymupdf`, `pdfplumber`, `magika`, `pandas`, `python-calamine`, `openpyxl`, `charset-normalizer` |
| OCR | Tier 1: `rapidocr` (ONNX) + OpenCV IQA. Tier 2: Anthropic `claude-haiku-5-5` Vision fallback |
| LLM and Embeddings | Anthropic `claude-haiku-5-5` (default) / `claude-sonnet-5-6` (escalation); local `FastEmbed` (`BAAI/bge-small-en-v1.5`, 384-dim) |
| Runtime | Local `./start` (API + ARQ worker) and Next.js dev/prod server (`:3000`) |

> **Out of MVP scope (ignored even if present in `.env`):** Cloudinary and SMTP/email notifications.

## Repository Layout

```text
project-root/
├── backend/                               # FastAPI API + ARQ worker (.env, .env.example)
├── frontend/                              # Next.js App Router app (.env.local, .env.example)
├── scripts/check_slop.py                  # Enforces zero em-dashes and zero emojis
├── progress.md                            # Live P0/P1/P2/P3 remediation checklist
├── README.md                              # Project entry point, setup, docs index
├── AGENTS.md                              # Master instructions for AI coding agents
├── CLAUDE.md                              # Thin pointer (@AGENTS.md) for Claude Code
├── .cursor/rules/project-rules.mdc        # Thin pointer (alwaysApply) for Cursor
├── .github/copilot-instructions.md        # Thin pointer for GitHub Copilot
└── Docs/
    ├── ASSIGNMENT_BRIEF.md                # Main assignment brief
    ├── AUTH_SPEC.md                       # JWT + Argon2 + MongoDB users collection spec
    ├── DESIGN.md                          # Light "Porcelain & Ice Glass" UI design system
    ├── REDIS_ARCHITECTURE.md              # Upstash Redis keys, ARQ JSON queue, guardrails
    ├── GOLDEN_RULES.md                    # Engineering rules and anti-patterns
    ├── ARCHITECTURE.md                    # System flow, async queue, 1,000-page streaming
    ├── DATABASE_SCHEMA.md                 # MongoDB collections, Decimal128, Atlas indexes
    ├── API_SPEC.md                        # REST endpoints, JSON examples, error codes
    ├── TASK1_INGESTION_ARCHITECTURE.md    # Task 1 CIR pipeline, routing, IQA, RapidOCR, Calamine
    ├── TASK2_EXTRACTION_ARCHITECTURE.md   # Task 2 structured extraction, grounding, Anthropic cache
    ├── TASK3_VALIDATION_ARCHITECTURE.md   # Task 3 Decimal validation, RapidFuzz dedup, cross-verify
    ├── TASK4_API_RED_TEAM_AUDIT.md        # Task 4 API red-team gap report and remediation plan
    ├── TASK5_SEARCH_ARCHITECTURE.md       # Task 5 Atlas indexing, hybrid search red-team audit and plan
    ├── PIPELINE_AND_VALIDATION.md         # Extraction, math checks, dedup, cross-verify
    ├── PROMPTS_AND_AI_DISCLOSURE.md       # LLM prompts, schema, AI development disclosure
    ├── TESTING.md                         # Test strategy, failure scenarios, results
    ├── EVALUATION_REPORT.md               # Labeled dataset metrics and error analysis
    ├── DEMO_SCRIPT.md                     # 4-5 min walkthrough video script
    └── GIT_WORKFLOW.md                    # Flattened backend/frontend orphan branch push workflow
```

## Documentation Index

| Document | Purpose | Status |
| :--- | :--- | :--- |
| [`progress.md`](progress.md) | P0, P1, P2, P3 hardening checklist and test verification | Done |
| [`Docs/ASSIGNMENT_BRIEF.md`](Docs/ASSIGNMENT_BRIEF.md) | Main 5-day AI Engineer assignment brief | Reference |
| [`Docs/AUTH_SPEC.md`](Docs/AUTH_SPEC.md) | JWT auth (`PyJWT`, `pwdlib[argon2]`, `AsyncMongoClient`, `jti` revocation) | Implemented |
| [`Docs/DESIGN.md`](Docs/DESIGN.md) | UI design system (Light "Porcelain & Ice Glass", Tailwind v4 OKLCH) | Locked |
| [`Docs/REDIS_ARCHITECTURE.md`](Docs/REDIS_ARCHITECTURE.md) | Redis keys, ARQ JSON queue, deprecations and guardrails | Implemented |
| [`Docs/TASK1_INGESTION_ARCHITECTURE.md`](Docs/TASK1_INGESTION_ARCHITECTURE.md) | Task 1 CIR pipeline, page routing, IQA, RapidOCR, Calamine | Implemented and Hardened |
| [`Docs/TASK2_EXTRACTION_ARCHITECTURE.md`](Docs/TASK2_EXTRACTION_ARCHITECTURE.md) | Task 2 extraction, grounding, `claude-haiku-5-5` + `sonnet-5-6` | Implemented and Verified |
| [`Docs/TASK3_VALIDATION_ARCHITECTURE.md`](Docs/TASK3_VALIDATION_ARCHITECTURE.md) | Task 3 validation matrix, RapidFuzz dedup, outer-join cross-verify | Implemented and Verified |
| [`Docs/TASK4_API_RED_TEAM_AUDIT.md`](Docs/TASK4_API_RED_TEAM_AUDIT.md) | Task 4 API red-team gap audit, `context7` checks, P0-P3 plan | P0 & P1 Fixed |
| [`Docs/TASK5_SEARCH_ARCHITECTURE.md`](Docs/TASK5_SEARCH_ARCHITECTURE.md) | Task 5 Atlas indexing, `$rankFusion`, `FastEmbed` red-team audit | Implemented and Live |
| [`Docs/GOLDEN_RULES.md`](Docs/GOLDEN_RULES.md) | Core rules to follow and anti-patterns to avoid | Locked |
| [`Docs/ARCHITECTURE.md`](Docs/ARCHITECTURE.md) | System diagram, 1,000-page streaming, security and scalability | Locked |
| [`Docs/DATABASE_SCHEMA.md`](Docs/DATABASE_SCHEMA.md) | MongoDB collections, `Decimal128`, Atlas Vector/Search indexes | Locked |
| [`Docs/API_SPEC.md`](Docs/API_SPEC.md) | REST API contract and structured error codes | Locked |
| [`Docs/PIPELINE_AND_VALIDATION.md`](Docs/PIPELINE_AND_VALIDATION.md) | Extraction, OCR routing, validation, dedup and cross-verify logic | Locked |
| [`Docs/PROMPTS_AND_AI_DISCLOSURE.md`](Docs/PROMPTS_AND_AI_DISCLOSURE.md) | System/user prompts, JSON schema, AI development disclosure | Template (fill Day 4-5) |
| [`Docs/TESTING.md`](Docs/TESTING.md) | Automated test matrix (7 buckets) and measured results | Complete (`78 passed`) |
| [`Docs/EVALUATION_REPORT.md`](Docs/EVALUATION_REPORT.md) | Real 26-file evaluation metrics, latency, cost, error analysis | Complete (Real Run) |
| [`Docs/DEMO_SCRIPT.md`](Docs/DEMO_SCRIPT.md) | Step-by-step walkthrough video recording plan | Ready |
| [`Docs/GIT_WORKFLOW.md`](Docs/GIT_WORKFLOW.md) | Orphan branch layout (`backend` and `frontend` flat root) | Locked |

## Local Setup

> **Note:** `backend/.env` and `frontend/.env.local` are gitignored. Never commit real credentials. Copy from `.env.example` on a new machine.

```bash
# 1. Prepare env files
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local
# Fill in MONGODB_URI, JWT_SECRET, JWT_REFRESH_SECRET, REDIS_URL, AWS_* (R2), and ANTHROPIC_API_KEY

# 2. Start backend API + ARQ worker together
# Windows PowerShell resolves ./start -> start.ps1; Git Bash/Linux/macOS runs ./start
cd backend
./start

# Useful launcher flags (both PowerShell and Bash):
./start --no-worker             # Run FastAPI API only
./start --worker-only           # Run ARQ background worker only
./start --check-only            # Validate env, uv, venv, uvicorn, arq and port without starting
./start --port 9000             # Override PORT from .env
./start --prod --workers 2      # Production-like mode (no --reload)
./start --sync                  # Force uv sync --python 3.12 before launch
./start --help                  # Show all options

# 3. Verify health
curl http://localhost:8888/api/v1/health

# 4. Start frontend
cd ../frontend
npm install
npm run dev
```

> **Launcher behavior (`backend/start.ps1` and `backend/start`):** Resolves its own directory, validates `.env` and required keys without printing secrets, checks `PORT` (`1-65535`), enforces Uvicorn's mutual exclusion of `--reload` and `--workers > 1`, starts the ARQ worker automatically when `REDIS_URL` is configured, and shuts down both processes cleanly on exit.

- **Frontend UI:** `http://localhost:3000` (login redirects to `/documents`)
- **Backend API and OpenAPI Docs:** `http://localhost:8888/docs`

## Verification Commands

```bash
# Backend
cd backend
uv run python scripts/check_line_limits.py
uv run ruff check .
uv run mypy app tests
uv run pytest -v

# Frontend
cd ../frontend
npm run lint
npm run type-check
npm run build

# Anti-slop (workspace root)
cd ..
python scripts/check_slop.py
```

Latest verified status (2026-12-23): `78` backend pytest tests passing (`19.86s`, excluding opt-in MongoDB index test), `mypy app/` clean on `112` source files, `ruff check app/ tests/` clean, all non-vendor Python and TS/TSX files within `300` lines, frontend Biome (`66` files) and TypeScript (`tsc --noEmit`) clean, `check_slop.py` passing (`0` em-dashes, `0` emojis), 26-file eval report in `Docs/EVALUATION_REPORT.md`, and live Atlas `uq_search_chunks_doc_type_page` + `chunks_vector_index` + `chunks_lexical_index` `READY`.

## Environment Variables (Names Only)

### Backend (`backend/.env`)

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
| `ANTHROPIC_API_KEY` | Yes (for Vision/LLM) | - | Anthropic API key for Tier 2 Vision OCR and LLM tasks |
| `ANTHROPIC_MODEL` | No | `claude-haiku-5-5` | Default Anthropic model (low-cost vision and text) |
| `VISION_MAX_TOKENS` / `VISION_TIMEOUT_SECONDS` | No | `4096` / `30.0` | Token and timeout caps for Tier 2 Vision calls |
| `OPENAI_API_KEY` / `OPENAI_MODEL` / `OPENAI_EMBEDDING_MODEL` | Optional | `gpt-4o-mini` / `text-embedding-3-small` | Reserved for structured extraction and `1536`-dim embeddings |
| `API_KEY` | No | unset | Optional `X-API-Key` guard for `/api/v1/*` |
| `CORS_ORIGINS` | Yes | `http://localhost:3000` | Comma-separated allowed origins (also used for CSRF `Origin` checks) |
| `MAX_UPLOAD_MB` / `MAX_FILES_PER_BATCH` / `MAX_BATCH_MB` | No | `100` / `20` / `250` | Upload size and batch guardrails |
| `UPLOAD_RATE_LIMIT_PER_MINUTE` | No | `30` | Per-user fixed-window Redis upload limit |
| `MAX_PDF_PAGES` / `PDF_BATCH_SIZE` | No | `2000` / `20` | PDF page limit and chunk size |
| `MAX_ZIP_UNCOMPRESSED_MB` / `MAX_ZIP_RATIO` / `MAX_ZIP_MEMBERS` | No | `200` / `100` / `2000` | Stream-bounded XLSX ZIP bomb limits |
| `MAX_IMAGE_PIXELS` / `MAX_TIFF_FRAMES` | No | `40000000` / `200` | Image pixel decompression and multi-page TIFF caps |
| `MAX_SPREADSHEET_ROWS` / `MAX_SPREADSHEET_COLS` / `MAX_CSV_FIELD_BYTES` | No | `50000` / `200` / `1048576` | Spreadsheet parsing caps |
| `OCR_CONFIDENCE_THRESHOLD` | No | `0.72` | Below this, escalate from RapidOCR to Tier 2 Vision |
| `PRESIGNED_URL_TTL_SECONDS` | No | `600` | Expiration window for private R2 download URLs |
| `MATH_ROUNDING_TOLERANCE` | No | `0.01` | Tolerance for deterministic financial checks (`Decimal`) |

### Frontend (`frontend/.env.local`)

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `NEXT_PUBLIC_API_BASE_URL` | Yes | `http://localhost:8888/api/v1` | Browser-side backend API base URL |
| `INTERNAL_API_BASE_URL` | No | `http://localhost:8888/api/v1` | Server-side Next.js API base URL |
| `NEXT_PUBLIC_APP_NAME` | No | `DocIntel` | Displayed application title |
| `NEXT_PUBLIC_API_KEY` | No | unset | Sent as `X-API-Key` if backend `API_KEY` is enabled |

## Assignment Deliverable Mapping

1. **Git repository** - Clean flattened `backend` and `frontend` orphan branches with `.env.example` templates (zero secrets)
2. **README and setup instructions** - This file (local-only per `.gitignore` policy)
3. **Architecture diagram and DB schema** - [`Docs/ARCHITECTURE.md`](Docs/ARCHITECTURE.md), [`Docs/DATABASE_SCHEMA.md`](Docs/DATABASE_SCHEMA.md)
4. **Working backend API and frontend** - FastAPI + ARQ worker (`:8888`) + Next.js UI (`:3000`)
5. **PDF, image, Excel and CSV pipelines** - Implemented per [`Docs/TASK1_INGESTION_ARCHITECTURE.md`](Docs/TASK1_INGESTION_ARCHITECTURE.md)
6. **Automated tests and results** - 78 pytest tests passing (excluding opt-in integration test); full report in [`Docs/TESTING.md`](Docs/TESTING.md)
7. **Evaluation report (real metrics)** - [`Docs/EVALUATION_REPORT.md`](Docs/EVALUATION_REPORT.md)
8. **Recorded walkthrough** - Link above; script in [`Docs/DEMO_SCRIPT.md`](Docs/DEMO_SCRIPT.md)
9. **AI prompts and disclosure** - [`Docs/PROMPTS_AND_AI_DISCLOSURE.md`](Docs/PROMPTS_AND_AI_DISCLOSURE.md)

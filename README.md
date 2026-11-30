# Logistics Operations System (Phase 1 — Software Build)

An internal operations system and public portal for a single-company logistics provider operating **Freight Transport**, **Self-Drive Truck Rental**, and **Transshipment Warehouse** services (`request → quote → confirmed order → execution → manual VND payment tracking`).

> **Current Status:** **Phase 1 Complete (`M0 → M10 DONE`, release tag `phase1-v1.0.0`)**  
> All **40 SRS user stories** (39 Must, 1 Should), **5 DB work packages** (`DB-WP1..5`), and **Stage 2 Phase 1 integration hooks (`H-01..H-08`)** are implemented and verified against real PostgreSQL 16. Phase 1 intentionally contains **zero AI/LLM libraries or calls** (Stage 2 AI services will live separately in `ai_enhancement/`).

---

## 1. Key Capabilities & Roles

- **Three Business Lines:**
  - **Transport (`TRANSPORT`):** Fleet/driver catalog, GIST time-range shared calendar dispatch/reassignment, pickup/transit/delivery POD evidence, incidents, and extension conflict tracking.
  - **Rental (`RENTAL`):** Shared vehicle booking calendar with transport, atomic vehicle swaps, handover & return inspection reports with mandatory photo/PDF evidence, odometer/time checks, and append-only notes.
  - **Warehouse (`WAREHOUSE`):** Multi-unit lot ledger (`lot_lines.on_hand` exclusively trigger-maintained via `trg_whs_post`), partial inbound/outbound documents, linked warehouse-to-transport outbounds, manager-approved adjustments, and explicit lot close.
- **Commercial, Finance & Public Portal:**
  - Public service/FAQ/privacy CMS pages (XSS-sanitized via `nh3`), rate-limited public request intake with encrypted `response_secret` + high-entropy tracking token lookup.
  - Versioned quotes + Vietnamese ReportLab PDF export, idempotent quote acceptance into confirmed orders, surcharges & pre-execution cancellations (`MGR` approval), append-only VND payments, single whole-amount reversals, due-date history, role-scoped dashboard, controlled metrics (`/api/v1/metrics/{id}`), and formula-safe CSV exports.
- **Roles:** Public visitor (`GST`) and 6 internal roles (`SAL`, `DSP`, `WHS`, `FIN`, `MGR`, `ADM`), plus Stage 2 read-only `SERVICE` delegation actors (`roles ∩ scopes`).

---

## 2. Tech Stack

- **Runtime:** Python 3.12, FastAPI (sync endpoints), Pydantic v2, Jinja2, Uvicorn / Gunicorn
- **Database:** PostgreSQL 16 (50 tables, 32 triggers, 7 views, exclusion constraints, partitioned `audit_log`), SQLAlchemy 2.x, Alembic (`psycopg` v3)
- **Security & Docs:** `argon2-cffi`, `cryptography` (AES-GCM), `pyjwt`, `nh3` (HTML sanitizer), `reportlab` (Vietnamese Unicode PDF)
- **Tooling:** `pytest`, `httpx`, `ruff`, `mypy` (strict), Docker Compose (`postgres:16-alpine` + app)

---

## 3. Repository Layout

```text
app/
  core/        config, db, security, errors, idempotency, audit, clock, permissions, pagination, files
  modules/     auth, admin, catalogs, customers, public_site, requests, quotes, orders, surcharges,
               payments, resources, transport, rental, warehouse, dashboard, exports
  web/         Jinja2 templates & static assets
migrations/    Alembic revisions (0001..0011) + raw PostgreSQL DDL/triggers/views in migrations/sql/
scripts/       seed_uat.py, seed_perf.py, backup.sh, restore_check.py
tests/         unit/, db/, integration/, concurrency/, e2e/, negative/, permissions/, security/, perf/
docs/          architecture, domain rules, ERD v2.1, backlog, decisions, runbook, Stage 2 specs & PDFs
```

---

## 4. Third-Party Reproduction Guide (Local Setup from Scratch)

### Prerequisites
- **Python 3.12+**
- **PostgreSQL 16** (required for `btree_gist` range exclusion constraints and custom triggers)
- **Git**

### Step 1: Clone & Install Dependencies

```bash
git clone <repository-url>
cd "Big Project"

python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell):**
  ```powershell
  Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
  .\.venv\Scripts\Activate.ps1
  ```
- **Linux / macOS:**
  ```bash
  source .venv/bin/activate
  ```

Install runtime and dev/test dependencies:
```bash
pip install -e ".[dev]"
```

### Step 2: Provision PostgreSQL 16 Databases & Least-Privilege Roles

This project enforces strict separation between schema owner, application runtime (`app_rw` — cannot update trigger-owned columns like `lot_lines.on_hand` or `service_orders.collected_total`), and read-only analytics (`app_ro_analytics`).

Connect to PostgreSQL 16 as superuser (`postgres`) and run:

```sql
-- 1. Create the 3 database roles (replace passwords with your local dev passwords)
CREATE ROLE logistics_app WITH LOGIN PASSWORD '123';
CREATE ROLE app_rw WITH LOGIN PASSWORD '123';
CREATE ROLE app_ro_analytics WITH LOGIN PASSWORD '123';

-- 2. Create primary dev DB and test DB owned by logistics_app
CREATE DATABASE logistics_ops OWNER logistics_app;
CREATE DATABASE logistics_ops_test OWNER logistics_app;

-- 3. Allow app_owner / runtime extensions inside each DB
\c logistics_ops
CREATE EXTENSION IF NOT EXISTS btree_gist;
GRANT ALL ON SCHEMA public TO logistics_app;

\c logistics_ops_test
CREATE EXTENSION IF NOT EXISTS btree_gist;
GRANT ALL ON SCHEMA public TO logistics_app;
```

> **Note:** On Windows, if your `psql` prompt encounters spaces in the path, run `& "C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -h localhost -p 5432`.

### Step 3: Configure Environment (`.env`)

Copy `.env.example` to `.env` and fill in your DB credentials and strong random keys (never commit `.env`):

```bash
cp .env.example .env
```

Generate cryptographic keys (run inside activated `.venv`):

```bash
python -c "import secrets, base64; print('SECRET_KEY=' + secrets.token_hex(32)); print('DELEGATION_JWT_SECRET=' + secrets.token_hex(32)); print('IDEMPOTENCY_SECRET_KEY=' + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

Verify `.env` contains working connection strings for both `logistics_ops` and `logistics_ops_test`:
- `DATABASE_URL` & `TEST_DATABASE_URL` → user `app_rw`
- `MIGRATION_DATABASE_URL` & `TEST_MIGRATION_DATABASE_URL` → user `logistics_app`
- `ANALYTICS_DATABASE_URL` & `TEST_ANALYTICS_DATABASE_URL` → user `app_ro_analytics`

### Step 4: Run Database Migrations

Run Alembic migrations against the primary DB (and optionally test DB; the `tests/db` suite also validates migrations cleanly):

```bash
alembic upgrade head
```

### Step 5: Seed Data or Bootstrap Initial Admin

Choose **either**:
- **Option A — Clean Admin Only (Production / Custom Setup):**
  ```bash
  # Windows PowerShell
  $env:ADMIN_USERNAME="admin"; $env:ADMIN_PASSWORD="StrongPassword@2026!"; python -m app.cli create-admin

  # Linux / macOS
  ADMIN_USERNAME=admin ADMIN_PASSWORD="StrongPassword@2026!" python -m app.cli create-admin
  ```
- **Option B — Full Anonymized UAT Dataset (Recommended for Demo/QA):**
  ```bash
  python -m scripts.seed_uat
  ```
  Creates accounts across all roles (`uat_adm`, `uat_sal`, `uat_dsp`, `uat_whs`, `uat_fin`, `uat_mgr`, `uat_dual`, `uat_locked`) with default password `UatPass@2026!`, plus sample catalogs, vehicles, drivers, customers, CMS pages, requests, orders, trips, rentals, lots, documents, and payments.

### Step 6: Start the Application Server

```bash
uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --reload
```

Or with Docker Compose:
```bash
POSTGRES_PASSWORD=123 docker compose up --build
```

Key endpoints once running:
- Public Landing / Intake / Tracking: `http://localhost:8000/` · `/request` · `/track`
- Internal Operations Portal / Login: `http://localhost:8000/internal/` · `/internal/login`
- OpenAPI / Swagger Docs: `http://localhost:8000/docs`
- Health / Readiness Probes: `GET /healthz` · `GET /readyz`

---

## 5. Verification & Test Commands

Every check runs against real PostgreSQL 16 (`TEST_*` env vars; `tests/db` runs strictly under least-privileged `app_rw`):

```bash
ruff format --check .
ruff check .
mypy app scripts

pytest -q                      # unit, integration, permissions, negative, security
pytest -q tests/db             # PostgreSQL constraint, trigger, privilege & invariant tests
pytest -q tests/concurrency    # multi-thread barrier race & idempotency tests
pytest -q tests/e2e            # E2E-01 (Transport), E2E-02 (Rental), E2E-03 (Warehouse+Transport)
pytest -q tests/perf           # NFR-04 scaled latency smoke check (read p95 <= 2s, write p95 <= 3s)

alembic upgrade head && alembic downgrade -1 && alembic upgrade head
python -m scripts.restore_check --check-url "$DATABASE_URL"
```

---

## 6. Operations, Backups & Stage 2 AI Roadmap

- **Production Runbook:** See [docs/runbook.md](docs/runbook.md) for deployment, least-privilege DB operations, kill switches, and backup drills (`scripts/backup.sh`, `scripts/restore_check.py`).
- **Stage 2 AI Readiness:** Phase 1 exposes `service_credentials`, short-lived delegation JWTs, `outbox_events` triggers, `entry_source`/`ai_run_id`, feature flags (`ai.enabled`), completeness/timeline/allowed-action endpoints, and controlled `/api/v1/metrics/{id}`. Stage 2 implementation rules reside in `AGENTS_STAGE2.md`.

---

## 7. Project Documentation Index

Start here: [AGENTS.md](AGENTS.md) → [HANDOFF.md](HANDOFF.md) → [docs/01_ROADMAP.md](docs/01_ROADMAP.md).

| File | Audience | Purpose |
|---|---|---|
| [AGENTS.md](AGENTS.md) | agents/devs | Phase 1 critical rules, invariants, checks, report format |
| [HANDOFF.md](HANDOFF.md) | all | Current project state (`M0 → M10 DONE`) |
| [docs/runbook.md](docs/runbook.md) | ops/devs | Deployment, migrations, backups, incident playbooks |
| [docs/00_SRS_ANALYSIS.md](docs/00_SRS_ANALYSIS.md) | owner | SRS investigation, risks, ambiguities |
| [docs/01_ROADMAP.md](docs/01_ROADMAP.md) | owner | Milestones `M0–M10`, exit gates |
| [docs/02_ARCHITECTURE.md](docs/02_ARCHITECTURE.md) | devs | Stack, layers, data model, concurrency patterns |
| [docs/03_WORKFLOW.md](docs/03_WORKFLOW.md) | devs | Task lifecycle & Definition of Done |
| [docs/04_BACKLOG_TRACEABILITY.md](docs/04_BACKLOG_TRACEABILITY.md) | all | 40 stories ↔ milestone ↔ rules ↔ tests ↔ status |
| [docs/05_TEST_PLAN.md](docs/05_TEST_PLAN.md) | QA/devs | Suites, `NEG-01..24`, UAT dataset, perf plan |
| [docs/06_DECISIONS.md](docs/06_DECISIONS.md) | all | Decisions `D-01..44`, assumptions `A-01..07`, questions `Q-01..20` |
| [docs/08_DOMAIN_RULES.md](docs/08_DOMAIN_RULES.md) | devs | Condensed SRS: roles, `BR-01..18`, state machines |
| [docs/09_ERD_AND_DB_DESIGN.md](docs/09_ERD_AND_DB_DESIGN.md) | all | **Schema authority (v2.1)**: ERD, 50 tables, 32 triggers, roles |
| [AGENTS_STAGE2.md](AGENTS_STAGE2.md) | agents/devs | Stage 2 (AI) rules: approved-scope only, no writes to Phase 1, eval-first |
| [docs/10_STAGE2_AI_ANALYSIS.md](docs/10_STAGE2_AI_ANALYSIS.md) | owner | Analysis of Stage 2 PDFs, scoring of 28 AI requirements |
| [docs/11_STAGE2_AI_ROADMAP.md](docs/11_STAGE2_AI_ROADMAP.md) | owner | Stage 2 stages `S0–S8`, Phase 1 hooks, go-live gates |
| [docs/12_AI_INTEGRATION_CONTRACT.md](docs/12_AI_INTEGRATION_CONTRACT.md) | devs | Contract Phase 1 ↔ AI service: auth, events, APIs, slots, PII |
| [docs/13_STAGE2_AI_ARCHITECTURE.md](docs/13_STAGE2_AI_ARCHITECTURE.md) | devs | AI service architecture, `ai_enhancement/`, pipelines, eval |
| [docs/14_AI_REQUIREMENT_CARDS.md](docs/14_AI_REQUIREMENT_CARDS.md) | all | Requirement cards, tiers, registry of 28 AI requirements |
| `docs/srs/*.pdf` & `docs/srs_stage2/*.pdf` | all | Authoritative Phase 1 SRS and proposed Stage 2 PDFs |

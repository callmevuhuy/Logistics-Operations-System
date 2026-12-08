# Production Runbook — Logistics Operations System (Phase 1)

## 1. Architecture & Least-Privilege DB Roles
- Application server: FastAPI (`uvicorn app.main:create_app --factory`), behind Caddy/reverse-proxy enforcing HTTPS/TLS and HSTS.
- PostgreSQL 16 (`logistics_ops`) with 3 strict roles (`D-43`, doc 09 §1.1):
  - `app_owner` (`logistics_app`): Used ONLY for `alembic upgrade head` via `MIGRATION_DATABASE_URL`.
  - `app_rw`: Runtime FastAPI `DATABASE_URL` role. Cannot `DDL`, `DELETE` business records, or `UPDATE` trigger-protected columns (`lot_lines.on_hand`, `service_orders.collected_total`).
  - `app_ro_analytics`: Read-only `ANALYTICS_DATABASE_URL` role for reporting / future Stage 2 batch exports (secret columns masked).

## 2. Deployment & Migration Workflow
1. Configure `.env` from `.env.example` with strong generated secrets (`SESSION_SECRET`, `CSRF_SECRET`, `RESPONSE_ENCRYPTION_KEY`, `DELEGATION_JWT_SECRET`). Never reuse defaults.
2. Run database migrations as owner:
   ```bash
   alembic upgrade head
   ```
3. Bootstrap initial admin account (once per fresh DB):
   ```bash
   python -m app.cli create-admin --username admin --display-name "System Admin"
   ```
4. Start application server:
   ```bash
   uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --workers 4
   ```

## 3. Health Checks & Monitoring
- `GET /healthz`: Process liveness probe (`200 {"status": "ok"}`).
- `GET /readyz`: PostgreSQL connectivity check as `app_rw` (`200 {"status": "ready"}` or `503`).
- Structured JSON logs on stdout with `correlation_id` per request (no secrets, passwords, lookup tokens, or stack traces logged).

## 4. Backup & Restore Verification (NFR-09)
- Run daily automated backup (`pg_dump --format=custom` + `uploads/` archive + SHA-256 verification):
  ```bash
  bash scripts/backup.sh
  ```
- Verify restore integrity and core database invariants (`I-1..I-6`) on target staging/test DB:
  ```bash
  python scripts/restore_check.py --dump-file backups/<timestamp>/logistics_ops.dump --restore-url "$TARGET_OWNER_URL" --check-url "$TARGET_RW_URL"
  ```

## 5. Incident Playbooks
- **Trigger/Constraint 409 Spikes (`OVER_COLLECTION`, `STOCK_INSUFFICIENT`, `BOOKING_CONFLICT`):** Expected concurrency guard protection. Inspect `correlation_id` in JSON logs and `audit_log` / `idempotency_records`. Never disable PostgreSQL triggers or alter protected totals manually.
- **Stage 2 Emergency Kill Switch (`H-05`):** ADM toggles `ai.enabled = false` (or `ai.waa-06.enabled = false`) immediately via `/internal/admin/feature-flags` or `PUT /api/v1/admin/feature-flags/ai.enabled`. Phase 1 core continues running offline.
- **Account Compromise:** ADM locks user via `/internal/admin/users` (immediately revokes active server-side sessions and delegation tokens); revoke any compromised `service_credentials` via `POST /api/v1/admin/service-credentials/{id}/revoke`.

## 6. Stage 2 AI Gateway Operations (`D-51`, `D-55`)
- **Single-port loopback architecture (`D-51`):** The Stage 2 gateway runs in its own virtualenv (`ai_enhancement/.venv`) bound **strictly to loopback (`127.0.0.1:8100`)** and is reached only via Phase 1's pure-HTTP proxy on port `8000`. `ai_enhancement/gateway/server.py` refuses non-loopback hosts unless `AI_ALLOW_NON_LOOPBACK=1` is explicitly set.
- **1-command local demo launcher (outside `app/`):**
  ```bash
  python scripts/run_demo.py
  ```
- **Verify live Gemini models (`D-55`):**
  ```bash
  ./ai_enhancement/.venv/Scripts/python.exe ai_enhancement/scripts/probe_gemini.py
  ```
- **Security route inventory check:**
  ```bash
  ./ai_enhancement/.venv/Scripts/python.exe ai_enhancement/scripts/route_inventory.py
  ```

#!/usr/bin/env bash
# Daily PostgreSQL + attachment archive backup script (NFR-09)
set -euo pipefail

BACKUP_ROOT="${BACKUP_ROOT:-./backups}"
UPLOAD_DIR="${UPLOAD_DIR:-./uploads}"
PG_URL="${MIGRATION_DATABASE_URL:-${DATABASE_URL:-}}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

if [[ -z "${PG_URL}" ]]; then
  echo "ERROR: MIGRATION_DATABASE_URL or DATABASE_URL must be set." >&2
  exit 1
fi

# Strip SQLAlchemy driver suffix if present (+psycopg)
PG_CONN="${PG_URL/postgresql+psycopg:/postgresql:}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${BACKUP_ROOT}/${STAMP}"
mkdir -p "${OUT_DIR}"

echo "[backup] Dumping PostgreSQL custom format archive..."
pg_dump --format=custom --no-owner --no-privileges "${PG_CONN}" -f "${OUT_DIR}/logistics_ops.dump"
sha256sum "${OUT_DIR}/logistics_ops.dump" > "${OUT_DIR}/logistics_ops.dump.sha256"

if [[ -d "${UPLOAD_DIR}" ]]; then
  echo "[backup] Archiving uploaded attachments..."
  tar -czf "${OUT_DIR}/uploads.tar.gz" -C "$(dirname "${UPLOAD_DIR}")" "$(basename "${UPLOAD_DIR}")"
  sha256sum "${OUT_DIR}/uploads.tar.gz" > "${OUT_DIR}/uploads.tar.gz.sha256"
fi

echo "[backup] Pruning backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_ROOT}" -mindepth 1 -maxdepth 1 -type d -mtime +"${RETENTION_DAYS}" -exec rm -rf {} +
echo "[backup] Completed cleanly at ${OUT_DIR}"

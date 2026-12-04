#!/usr/bin/env bash
set -euo pipefail

: "${BACKUP_FILE:?BACKUP_FILE must point to an encrypted .dump.age file}"
: "${BACKUP_AGE_IDENTITY:?BACKUP_AGE_IDENTITY must point to the age private identity file}"
: "${RESTORE_DATABASE_URL:?RESTORE_DATABASE_URL must point to an isolated empty verification database}"

command -v age >/dev/null || { echo "age is required" >&2; exit 1; }
command -v pg_restore >/dev/null || { echo "pg_restore is required" >&2; exit 1; }
command -v psql >/dev/null || { echo "psql is required" >&2; exit 1; }

if [[ -f "$BACKUP_FILE.sha256" ]]; then
  sha256sum --check "$BACKUP_FILE.sha256"
fi

tmp="$(mktemp --suffix=.dump)"
trap 'rm -f "$tmp"' EXIT
age --decrypt --identity "$BACKUP_AGE_IDENTITY" --output "$tmp" "$BACKUP_FILE"
pg_restore --list "$tmp" >/dev/null
pg_restore --clean --if-exists --no-owner --no-acl --dbname="$RESTORE_DATABASE_URL" "$tmp"
psql "$RESTORE_DATABASE_URL" -v ON_ERROR_STOP=1 -c "SELECT 1"
echo "Restore verification succeeded. Run application smoke tests before declaring recovery complete."

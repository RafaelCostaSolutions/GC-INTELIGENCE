#!/usr/bin/env bash
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL is required}"
: "${BACKUP_DIR:=./backups}"
: "${BACKUP_RETENTION_DAYS:=30}"
: "${BACKUP_AGE_RECIPIENT:?BACKUP_AGE_RECIPIENT is required (age public recipient)}"

command -v pg_dump >/dev/null || { echo "pg_dump is required" >&2; exit 1; }
command -v age >/dev/null || { echo "age is required for client-side backup encryption" >&2; exit 1; }

mkdir -p "$BACKUP_DIR"
umask 077
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
tmp="$BACKUP_DIR/gc_intelligence_$stamp.dump"
encrypted="$tmp.age"

pg_dump --dbname="${DATABASE_URL/postgresql+psycopg/postgresql}" --format=custom --no-owner --no-acl --file="$tmp"
age --encrypt --recipient "$BACKUP_AGE_RECIPIENT" --output "$encrypted" "$tmp"
sha256sum "$encrypted" > "$encrypted.sha256"
rm -f "$tmp"

find "$BACKUP_DIR" -type f -name 'gc_intelligence_*.dump.age' -mtime +"$BACKUP_RETENTION_DAYS" -delete
find "$BACKUP_DIR" -type f -name 'gc_intelligence_*.dump.age.sha256' -mtime +"$BACKUP_RETENTION_DAYS" -delete

echo "Encrypted backup created: $encrypted"
echo "Upload this artifact to versioned, immutable off-site storage and alert on non-zero exit."

#!/usr/bin/env bash
# Daily KNEXUS backup: pg_dumpall + uploaded documents, kept for 7 days.
# Run by the systemd user timer knexus-backup.timer.
umask 077
set -euo pipefail

DEST=/mnt/SG1T/backups/knexus
STORAGE=/mnt/SG1T/docker-data/knexus/storage
CONTAINER=knexus-postgres
STAMP=$(date +%Y%m%d-%H%M%S)

mkdir -p "$DEST"

# Dump inside the container over the local socket; no password leaves the container.
docker exec "$CONTAINER" sh -c 'pg_dumpall -U "$POSTGRES_USER"' \
  | gzip -9 > "$DEST/knexus_postgres-all-$STAMP.sql.gz.partial"
gzip -t "$DEST/knexus_postgres-all-$STAMP.sql.gz.partial"
mv "$DEST/knexus_postgres-all-$STAMP.sql.gz.partial" "$DEST/knexus_postgres-all-$STAMP.sql.gz"

tar -C "$STORAGE" -czf "$DEST/knexus_storage-$STAMP.tar.gz.partial" .
mv "$DEST/knexus_storage-$STAMP.tar.gz.partial" "$DEST/knexus_storage-$STAMP.tar.gz"

# Keep 7 days.
find "$DEST" -maxdepth 1 -type f \( -name 'knexus_postgres-all-*.sql.gz' -o -name 'knexus_storage-*.tar.gz' -o -name '*.partial' \) -mtime +6 -delete

echo "knexus backup ok: $STAMP"

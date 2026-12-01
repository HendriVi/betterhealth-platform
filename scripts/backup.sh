#!/bin/sh
set -eu
: "${DATABASE_URL:?Supply libpq-compatible postgresql URL via a protected environment}"
: "${BACKUP_RECIPIENT:?Supply age public recipient}"
# Do not put credentials in command logs; use PGPASSFILE/PGSERVICE in production.
pg_dump --dbname="$DATABASE_URL" --format=custom | age -r "$BACKUP_RECIPIENT" > "${1:?Encrypted backup output path}"

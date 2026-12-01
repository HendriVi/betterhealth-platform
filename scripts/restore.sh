#!/bin/sh
set -eu
: "${RESTORE_DATABASE_URL:?Supply a disposable isolated restore target}"
: "${AGE_IDENTITY_FILE:?Supply protected decryption identity}"
age --decrypt -i "$AGE_IDENTITY_FILE" "${1:?Encrypted backup path}" | pg_restore --dbname="$RESTORE_DATABASE_URL" --no-owner --exit-on-error

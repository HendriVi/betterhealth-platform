#!/bin/sh
set -eu
mkdir -p /tmp/pg-tls
cp /run/secrets/db.crt /tmp/pg-tls/server.crt
cp /run/secrets/db.key /tmp/pg-tls/server.key
chown -R postgres:postgres /tmp/pg-tls
chmod 600 /tmp/pg-tls/server.key
exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/tmp/pg-tls/server.crt -c ssl_key_file=/tmp/pg-tls/server.key -c max_wal_size=64MB -c min_wal_size=32MB -c checkpoint_timeout=60s -c log_statement=none -c log_min_error_statement=panic -c log_error_verbosity=terse

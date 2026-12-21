#!/bin/sh
# Runs once, as the superuser, when the db volume is empty (ADR 0011 §3). Creates:
# - jobwatcher: the app role, owns only the jobwatcher database; no superuser, no server files.
# - jobwatcher_test: CREATEDB, for unit tests, e2e and run-once; can't connect to jobwatcher.
# The superuser may log in only over the container's local socket, never over TCP.
# Passwords come from db.env and are read inside psql (\getenv), never put on a command line.
# The last step writes a marker the healthcheck requires: a failed init never turns healthy,
# even though a restart would skip this script on the now non-empty volume.
set -eu
# First, so even a failed init leaves the superuser socket-only.
sed -i "1i host all $POSTGRES_USER all reject" "$PGDATA/pg_hba.conf"
for v in "$POSTGRES_PASSWORD" "$APP_DB_PASSWORD" "$TEST_DB_PASSWORD"; do
  case "$v" in
    '' | change-me* | *[!A-Za-z0-9_-]*)
      echo "db.env: passwords must be [A-Za-z0-9_-], not empty or change-me." \
        "Fix it, then: docker compose down -v (the volume is half-initialized)" >&2
      exit 1 ;;
  esac
done
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<'SQL'
\getenv app_pw APP_DB_PASSWORD
\getenv test_pw TEST_DB_PASSWORD
CREATE ROLE jobwatcher LOGIN PASSWORD :'app_pw';
CREATE ROLE jobwatcher_test LOGIN CREATEDB PASSWORD :'test_pw';
CREATE DATABASE jobwatcher OWNER jobwatcher;
REVOKE CONNECT ON DATABASE jobwatcher FROM PUBLIC;
GRANT CONNECT ON DATABASE jobwatcher TO jobwatcher;
-- postgres is the test role's maintenance DB (CREATE/DROP DATABASE); the app never needs it.
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
GRANT CONNECT ON DATABASE postgres TO jobwatcher_test;
SQL
touch "$PGDATA/jobwatcher-init.done"

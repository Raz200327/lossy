#!/bin/sh
# Executed by the PostgreSQL image on first boot of a new DB volume.
set -eu
export APP_DB_ROLE="${APP_DB_ROLE:-lossy}"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_password APP_DB_PASSWORD
\getenv app_role APP_DB_ROLE
CREATE ROLE :"app_role" LOGIN PASSWORD :'app_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO :"app_role";
SQL

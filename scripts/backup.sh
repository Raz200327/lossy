#!/bin/sh
# Takes the API offline briefly for a consistent DB and file backup.
set -eu
cd "$(dirname "$0")/.."
umask 077
dest="backups/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p backups
mkdir "$dest"
docker compose ps --status running --services | grep -qx app || {
    echo "Start the stack before using this backup script." >&2
    exit 1
}
docker compose stop app
trap 'docker compose start app >/dev/null' EXIT
docker compose exec -T db sh -c 'pg_dump -U postgres -d "$POSTGRES_DB" -Fc' > "$dest/lossy.dump"
docker compose run --rm -T --no-deps app tar -C /data -cf - weights > "$dest/checkpoints.tar"
test -s "$dest/lossy.dump"
test -s "$dest/checkpoints.tar"
touch "$dest/complete"
echo "Created $dest. Keep a separate private copy of .env and encrypt your backups."

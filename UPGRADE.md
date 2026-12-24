# Upgrading an existing installation

For a new installation, skip this page and follow [README.md](README.md).

The platform is now **lossy**. New installations use the Docker Compose project, PostgreSQL database and role `lossy`. Existing Peakline installations can reuse the original named volumes and database without copying or rewriting user data. The steps below assume the names from the original bundle and the same Docker host. If you customised the names, substitute the actual ones.

1. Back up the original installation with `sh scripts/backup.sh` in its original directory. Keep its `.env` private and retain the original folder for rollback.
2. Stop the old stack with `docker compose down` in the original directory. Do not use `-v`, which would remove the named volumes.
3. Extract the new source into a separate directory. Copy the old private `.env` into the new `lossy` directory. Add these settings to that copy before starting it.

```dotenv
COMPOSE_PROJECT_NAME=peakline
LOSSY_DATABASE=peakline
LOSSY_DB_ROLE=peakline
```

4. In the new directory, run `docker compose config --quiet` and `docker compose config --volumes`. Confirm the existing `peakline_postgres_data` and `peakline_checkpoints` volumes are present on this host with `docker volume ls`. Keep the original database and tunnel credentials.
5. Run `sh start.sh` from the new folder. Reusing the old project name preserves the existing volumes. The dashboard name will still be lossy. Sign in again because the browser cookie name changed. Check your projects and download one checkpoint before restarting training.
6. On training machines, install the new client, change `import peakline` to `import lossy_tracker as lossy`, and use `lossy.init` and `lossy.Client`. Rename `PEAKLINE_URL` and `PEAKLINE_API_KEY` to `LOSSY_URL` and `LOSSY_API_KEY`. Existing API key values are valid against the retained database. Requests still use the `X-API-Key` header.

If you need to restore a backup from the older release, the database dump is called `peakline.dump`. Use that filename in the restore command in the README. Preserve the role and database settings above when restoring into a fresh stack.

The compatibility settings were checked through Compose configuration. Always verify backups on your server before changing an existing installation.

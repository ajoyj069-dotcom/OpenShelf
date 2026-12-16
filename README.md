# OpenShelf

OpenShelf is a self-hosted downloader for publicly accessible Instagram and Facebook photos and videos. Paste a public profile, page, or post URL to create a background download job, preview its public metadata, and manage results from the web UI or the Android companion app.

## Product rules

- Instagram and Facebook public URLs only (hosts: `instagram.com`, `www.instagram.com`, `facebook.com`, `www.facebook.com`, `m.facebook.com`; HTTPS only).
- No social-media login, cookies, session tokens, OAuth, private-content access, login-wall bypass, or anti-bot circumvention. Extraction is unauthenticated.
- An explicit ownership/permission confirmation is required in both the web and Android UI before a job is accepted (server-enforced).
- Profile/page collection is bounded by a hard cap: `MAX_ITEMS_PER_JOB` (default **25**). There is no unlimited bulk scraping.
- Server-side limits: queued jobs (`MAX_QUEUED_JOBS`, default 50), single file size (`MAX_FILE_SIZE_MB`, default 512 MB), media duration (`MAX_MEDIA_DURATION_SECONDS`, default 3600 s), request rate (`RATE_LIMIT_PER_HOUR`, default 60/h per IP), and concurrency (`MAX_CONCURRENT_DOWNLOADS`, default **1**). Users can only pick from fixed, server-defined choices (quality presets, photo/video selection) — arbitrary command-line options are never accepted.

## Anonymous access is not guaranteed

A profile visible in a normal browser does not guarantee anonymous automated retrieval. Meta may block, rate-limit, or change access at any time. When extraction fails, OpenShelf shows an actionable error and does not imply the restriction can be overridden. The `/api/metadata` preview only reports what the extractor sees; it never claims a URL is downloadable until the extractor actually returns media.

Use this only for media you own or are authorized to download, and follow platform terms, copyright, privacy rules, and local law.

## Deploy on Replit

1. Import this GitHub repository into a Replit project.
2. Set the port: Replit injects `PORT`; the app binds `0.0.0.0:$PORT` automatically.
3. Configure deployment settings as **Replit Secrets** (never commit them): `DATA_DIR=/data`, `MAX_CONCURRENT_DOWNLOADS=1`, plus any limits from the table below.
4. Use a Replit deployment (Autoscale or Reserved VM) with a persistent disk attached at `/data` so SQLite and downloads survive restarts. The dev workspace filesystem is ephemeral.
5. Deploy with **one replica only**; multiple replicas would process the same SQLite queue.
6. Configure the deployment health check on `/health`. It returns `ok`, `readiness`, and a `storage` object (`writable`, `used_mb`, `limit_mb`) so readiness and storage can be verified separately.
7. After redeploy, confirm `/health` and a previously completed job's files still resolve to verify persistence.

**Privacy requirement:** the deployment must be private (Replit access controls / private deployment visibility). OpenShelf has no user accounts or app login. If your Replit plan cannot keep the deployment URL private, **stop before publishing** and do not share the public URL.

### Environment

| Variable | Default | Description |
|---|---:|---|
| `DATA_DIR` | `/data` | Durable storage for SQLite + downloads |
| `PORT` | `8000` | HTTP port (Replit injects this) |
| `MAX_CONCURRENT_DOWNLOADS` | `1` | Concurrent extraction tasks |
| `MAX_MEDIA_DURATION_SECONDS` | `3600` | Skip longer media |
| `MAX_ITEMS_PER_JOB` | `25` | Hard cap per job |
| `MAX_QUEUED_JOBS` | `50` | Waiting jobs before new requests are rejected |
| `MAX_FILE_SIZE_MB` | `512` | Per-file size limit |
| `MAX_STORAGE_MB` | `0` | Storage budget (0 = unlimited) |
| `RETENTION_DAYS` | `0` | Auto-delete finished jobs after N days (0 = never) |
| `RATE_LIMIT_PER_HOUR` | `60` | Job/metadata requests per IP per hour |

## Run with Docker

```sh
docker compose up --build -d
```

The named volume `openshelf-data` stores the job database and downloaded files.

## API

OpenAPI docs are available at `/docs` and `/openapi.json`.

- `GET /health` — liveness + readiness + storage writability.
- `GET /api/capabilities` — supported platforms, quality presets, media types, limits, installed yt-dlp version (used by the Android client).
- `GET /api/metadata?url=…` — optional public preview (title, thumbnail, estimated items). Returns `422` with an actionable message when the platform blocks anonymous retrieval.
- `POST /api/jobs` — body `{"url": "…", "mode": "single"|"bulk", "quality": "best"|"1080p"|"720p", "media": ["photos","videos"], "confirm_permission": true}`. `urls` (max `MAX_ITEMS_PER_JOB`, requires `mode:"bulk"`) may replace `url`. `confirm_permission` must be true. Duplicate active jobs for the same URL return `409`; a full queue returns `429`. Returns `202 {"id", "status", "total_urls"}`.
- `GET /api/jobs?status=&q=&limit=` — list with status/search filters.
- `GET /api/jobs/{id}` — status, `progress_done`/`progress_total`, `message`, `error`, `files`, `download_url`.
- `POST /api/jobs/{id}/retry` — requeue a finished/canceled job.
- `POST /api/jobs/{id}/cancel` — cancel a queued (immediately) or running (cooperatively) job.
- `DELETE /api/jobs/{id}` — delete a job and its files (UI asks for confirmation).
- `GET /api/jobs/{id}/files` — file listing with size, kind, title, thumbnail, duration where available.
- `GET /api/jobs/{id}/archive` — ZIP export of a completed job (`download_url` field).
- `GET /api/files/{job_id}/{filename}` — individual file download (path-traversal safe; also serves files recorded by the legacy schema).

Progress/status is served by polling `GET /api/jobs`; the web UI refreshes every 4 s. Jobs that were running when the process stopped are safely requeued at startup.

Breaking changes vs 1.1: `POST /api/jobs` now requires `confirm_permission: true` and validates `quality`/`media` enums; `GET /api/jobs` rows include the new fields. The legacy `{url}` single-job shape still works.

## Android companion

Native client in `android/`. Configure an HTTPS OpenShelf server in the app. The APK is built by [.github/workflows/android-apk.yml](.github/workflows/android-apk.yml) (JDK 17, Gradle 8.9, SDK Platform 35, Build Tools 35.0.0, Platform Tools) and uploaded as a workflow artifact. It requires the same permission confirmation as the web UI.

## Security status

Single-instance deployment for private use. It has no app login; rely on your platform's private access controls. Review downloaded files before opening them.

## License

All rights reserved. See [LICENSE](LICENSE).

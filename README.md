# OpenShelf

A self-hosted web app for queuing and downloading publicly accessible media from supported Instagram, Facebook, and X (formerly Twitter) post or profile URLs.

## Features

- Single URL submission for a supported post, page, or public profile.
- Background download queue with status refresh.
- Download links for files saved by completed jobs.
- FastAPI backend and responsive browser UI.
- Docker image and Docker Compose setup.
- Persistent SQLite queue and media directory.

## Platform support and limitations

Extraction uses [yt-dlp](https://github.com/yt-dlp/yt-dlp). Site support and profile extraction can change at any time. Public visibility does not guarantee anonymous automated access. Some platforms may require authentication, block automated requests, limit profile extraction, or change their page formats. OpenShelf does not bypass login walls, private accounts, private groups, paywalls, or other access controls. It only processes content available to the server without bypassing those restrictions.

Use this software only for content you own or are authorized to download, and comply with platform terms, copyright, privacy laws, and local regulations.

## Run locally with Docker

```sh
docker compose up --build -d
```

Open http://localhost:8000. Data is stored in the named Docker volume `openshelf-data`.

To stop:

```sh
docker compose down
```

To stop and delete downloaded files and database too:

```sh
docker compose down -v
```

## Deploy to Railway

1. Create a Railway project and deploy this GitHub repository as a Dockerfile service.
2. Add a Railway Volume mounted at `/data`. This is essential: the queue database and downloaded media are stored there.
3. Set `DATA_DIR=/data`.
4. Set `MAX_CONCURRENT_DOWNLOADS=1` or `2` initially.
5. Deploy and wait for the `/health` health check to pass.
6. Open the generated public domain.

The API and background queue worker run together in one service. Do not scale this service to multiple replicas: each replica would run its own worker against the same database and could duplicate work. A persistent volume is required; without it, data may be lost on redeploy/restart.

## Configuration

| Variable | Default | Purpose |
|---|---:|---|
| `DATA_DIR` | `/data` | Persistent database and downloads |
| `MAX_CONCURRENT_DOWNLOADS` | `2` | Concurrent jobs |
| `MAX_MEDIA_DURATION_SECONDS` | `3600` | Maximum duration of each media item |
| `PORT` | `8000` | HTTP port |

## API

- `GET /health` — health check
- `POST /api/jobs` — queue a URL; JSON body: `{"url":"https://…"}`
- `GET /api/jobs` — recent jobs
- `GET /api/jobs/{id}` — job details
- `GET /api/files/{job_id}/{filename}` — download a saved file

## Security and production notes

This is an early self-hosted release, not a hardened multi-user service. There is no user authentication, rate limiting, quota system, or administrative interface. Do not expose it publicly with sensitive data or allow untrusted users to submit arbitrary jobs. Restrict access at the hosting layer or add authentication before public multi-user use. Review downloaded files before opening them. Keep the host and yt-dlp updated.

## License

All rights reserved. See [LICENSE](LICENSE).

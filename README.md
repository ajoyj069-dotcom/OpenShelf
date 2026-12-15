# OpenShelf

OpenShelf is a self-hosted downloader for publicly accessible Instagram and Facebook photos and videos. Paste a public profile, page, or post URL to create a background download job.

## Product goals

- Instagram and Facebook only.
- No social-media account login, cookies, credentials, or OAuth flow requested from the user.
- One public profile/page/post URL per job.
- Background queue and a simple download shelf.
- Docker deployment with persistent media and SQLite storage.

## Anonymous access is not guaranteed

The app does not ask for Instagram or Facebook credentials and does not attempt to bypass login walls, private profiles, private groups, or other access restrictions. A profile being visible in a normal browser does not guarantee that its media can be retrieved anonymously by an automated server. Meta may block, rate-limit, or change access at any time. Some profile URLs may fail while individual public posts work. This is a technical limitation of the platforms, not something the app can override.

Use this only for media you own or are authorized to download, and follow platform terms, copyright, privacy rules, and local law.

## Run with Docker

```sh
docker compose up --build -d
```

Open http://localhost:8000. The named volume `openshelf-data` stores the job database and downloaded files.

## Deploy on Railway

1. Create a Railway project and deploy this GitHub repository as a Dockerfile service.
2. Attach a persistent volume mounted at `/data`.
3. Set `DATA_DIR=/data` and initially `MAX_CONCURRENT_DOWNLOADS=1`.
4. Expose container port 8000 using a Railway domain.
5. Confirm `/health` responds successfully.

The API and background worker run together in one service. Keep one replica only; multiple replicas could process the same queue. A persistent volume is required or jobs and downloaded media may be lost on redeploy.

## Environment

| Variable | Default | Description |
|---|---:|---|
| `DATA_DIR` | `/data` | Persistent storage |
| `MAX_CONCURRENT_DOWNLOADS` | `1` | Concurrent jobs |
| `MAX_MEDIA_DURATION_SECONDS` | `3600` | Maximum media duration |
| `PORT` | `8000` | HTTP port |

## API

- `GET /health`
- `POST /api/jobs` with JSON `{"url":"https://www.instagram.com/..." }`
- `GET /api/jobs`
- `GET /api/jobs/{id}`
- `GET /api/files/{job_id}/{filename}`

## Security status

This is an early single-instance deployment scaffold, not a hardened public multi-user service. It has no app login, rate limiting, user quotas, or abuse controls. Do not expose it as an unrestricted public service until access controls and request limits are added. Review downloaded files before opening them.

## License

All rights reserved. See [LICENSE](LICENSE).

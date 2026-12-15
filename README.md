# OpenShelf

OpenShelf is a self-hosted web application for collecting and downloading publicly accessible photos and videos from supported social-media URLs.

## Intended features

- Submit a public profile, page, or post URL.
- Discover media that the source platform makes accessible without bypassing access controls.
- Queue supported media for background downloading.
- Track job status and review downloaded files in a web interface.
- Run the application on infrastructure that supports containers and persistent storage.

## Supported sources

The project is intended to support Instagram, Facebook, and X (formerly Twitter), using compatible extraction tools such as yt-dlp and gallery-dl. Platform support changes frequently, and profile-level collection may not work for every account or URL. A public profile is not a guarantee that its media is accessible to anonymous automated clients.

## Important limitations

- Only content you own or are authorized to download should be collected.
- OpenShelf does not bypass login walls, private accounts, private groups, paywalls, or other access restrictions.
- Availability depends on each platform's current technical restrictions and extractor support.
- Do not use this project to violate copyright, privacy, platform terms, or applicable law.

## Deployment

The full application requires a host that can run the web/API service and a background worker, with persistent storage for downloaded files. A static hosting service such as GitHub Pages is not sufficient for the downloader backend.

Deployment instructions and the complete application source will be added as the project is uploaded and validated.

## Project status

This repository is being prepared for the first public deployment. Features and platform compatibility are subject to testing.

## License

No license has been selected yet. Unless a license is added, the default copyright rules apply and reuse is not automatically granted.

# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [1.0.0] - Unreleased

### Added

- `Pushimo.send()` for `POST /v1/push` with every supported field: `source`, `title`, `message`, `priority`, `url`, `image_url`, `metadata`, `dedupe_key`, `devices`.
- `Pushimo.account()` (`GET /v1/account`) and `Pushimo.usage()` (`GET /v1/usage`).
- `AsyncPushimo` with the same methods for asyncio.
- Typed dataclass results, typed exceptions for every API error, `py.typed` marker.
- Automatic retries for network errors, timeouts, 409, 429 and 5xx, with one `Idempotency-Key` per send.
- Requires Pushimo API 0.10.0 or later (contract v1.9).

# Contributing

Thank you for helping improve the Pushimo Python SDK.

## Before you start

- Bugs and feature ideas: open an issue first, so we can agree on the approach.
- The SDK only exposes what the Pushimo API supports. New API features land in the API first.
- Security problems: follow [SECURITY.md](SECURITY.md), not a public issue.

## Development

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
```

Run every check before opening a pull request:

```sh
ruff format --check .
ruff check .
mypy
pytest
```

Tests use a mock transport and never call the real API. Do not add tests that need real credentials.

## Shared test fixtures

`tests/fixtures/cases.json` is a copy of the shared conformance fixtures used by every official Pushimo SDK.
Do not edit it here: changes to behaviour are made in the shared specification first, then synced to every SDK.

## Pull requests

- One topic per pull request, with tests.
- Update `CHANGELOG.md` under "Unreleased".
- Keep the public API backward compatible within a major version.

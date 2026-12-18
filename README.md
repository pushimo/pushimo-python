# Pushimo Python SDK

The official Python library for the [Pushimo](https://pushimo.com) API. Send notifications from your
Python applications, scripts, cron jobs and servers to your own connected phones.

<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/pushimo-python-demo-dark.svg">
  <img alt="Python code sends a push through the Pushimo API to your phone" src="assets/pushimo-python-demo-light.svg" width="100%">
</picture>
</p>

```python
from pushimo import Pushimo

client = Pushimo(source="Shop")  # reads PUSHIMO_API_KEY
client.send("New order", message="Order #1042, €84.00")
```

## Features

- Sends notifications with every field the API supports: source, title, message, priority, tap URL,
  image, metadata, deduplication key and phone targeting.
- Reads the account, plan, usage and phones behind your API key.
- Synchronous `Pushimo` and asyncio `AsyncPushimo` clients with the same methods.
- Typed dataclass results and typed exceptions. Ships `py.typed`.
- Safe automatic retries: one `Idempotency-Key` per send, so a retry never sends twice.
- One dependency: [httpx](https://www.python-httpx.org/).

## Requirements

- Python 3.10 or later.
- A Pushimo account, the Pushimo app on at least one phone, and an API key from the
  [Pushimo dashboard](https://pushimo.com).

## Installation

```sh
pip install pushimo
```

## Quick start

```sh
export PUSHIMO_API_KEY=pak_live_…
```

```python
from pushimo import Pushimo

with Pushimo(source="My app") as client:
    result = client.send("Deployment finished", message="v2.4.1 is live")
    print(result.id)  # ntf_…
```

The notification appears on every phone linked to your account.

## Authentication

The SDK authenticates with an **API key** (`pak_live_…`), sent as `Authorization: Bearer`.

- Create, rotate and revoke keys in the pushimo.com dashboard. A rotated key keeps working for 24 hours.
- Pass the key as the first argument, or leave it out and set `PUSHIMO_API_KEY`.
- The key never appears in `repr()`, `vars()`, logs or exceptions, and the client refuses to be pickled.
- Your **User Key** (`PUSHIMO-…`) only links phones and cannot send. A WordPress **site key**
  (`pwk_live_…`) only works in the Pushimo WordPress plugin. The client refuses both with a
  `ConfigurationError`.

## Sending notifications

```python
from pushimo import Priority

result = client.send(
    "New order #1042",                            # title, required
    "Maria ordered 3 items\nTotal: €84.00",       # message
    source="Shop",                                # required here or on the client
    priority=Priority.HIGH,                       # or "low" | "normal" | "high"
    url="https://shop.example.com/admin/orders/1042",
    image_url="https://shop.example.com/img/1042.png",
    metadata={"order_id": "1042", "items": 3},
    dedupe_key="order-1042-created",
    devices=["dev_01JD3K8Z9Q4W5E6R7T8Y9V0A1D"],
)

result.id            # ntf_…
result.source_id     # src_…
result.status        # "queued"
result.deduplicated  # True when dedupe_key matched an earlier send
result.devices       # phones it was queued for
result.quota.remaining if result.quota else None
```

A successful send means Pushimo **accepted and queued** the notification. Delivery to the phones
happens right after, asynchronously. The API does not report per-phone delivery.

### Parameters

| Parameter | Type | Rules |
|---|---|---|
| `title` | `str` | **Required.** 1–250 characters, one line. |
| `message` | `str` | Up to 4,000 characters. Line breaks are kept. |
| `source` | `str` | **Required** (per send or as `source=` on the client). 1–100 characters. Groups notifications in the app; created on first use. Free plan: 100 new source names per month. |
| `priority` | `Priority` or `str` | `low` (quiet), `normal` (default), `high` (heads-up alert with its own sound). |
| `url` | `str` | `http://` or `https://`, up to 2,048 characters. Opened when the notification is tapped. |
| `image_url` | `str` | `https://` only, up to 2,048 characters. |
| `metadata` | `Mapping[str, str \| int \| bool]` | Up to 20 keys of 1–40 characters, values up to 500 characters. Integers and booleans are sent as strings. |
| `dedupe_key` | `str` | Up to 128 characters. The same key within 24 hours returns the original result and sends nothing new. |
| `devices` | `Sequence[str]` | Up to 20 phone ids (`dev_…`, from `account()`). Unknown ids are ignored; if none can receive push, every phone receives it. |
| `idempotency_key` | `str` | Optional. Your own retry key (see below). |

Formatting: `message` may use `<b>`/`<strong>`, `<i>`/`<em>`, `<u>`, `<p>`, `<br>` and `<a href="https://…">`
links (http/https only). Every other tag is removed by the API, and links show only their text in the apps.
The API also keeps a plain-text copy for lock screens. Length limits apply after that cleaning, so they are
checked by the API, not locally.

One accepted send counts as one notification against your monthly quota, however many phones
receive it. Rejected and deduplicated sends are not counted.

## Account and usage

```python
account = client.account()

account.name
account.plan.name                       # "API Free"
account.entitlements.notifications_used
account.entitlements.notification_limit

for device in account.devices:
    print(device.id, device.name, "ready" if device.push_enabled else "push off")

usage = client.usage()
usage.notifications_used
usage.period_end                        # timezone-aware datetime (UTC)
```

`push_enabled` tells whether a send would reach that phone now. Pushimo does not report whether a
phone is online.

## Async

```python
from pushimo import AsyncPushimo

async with AsyncPushimo(source="Workers") as client:
    await client.send("Job finished", message="42 items processed")
```

## Configuration

```python
client = Pushimo(
    "pak_live_…",
    source="Billing",          # default source for every send
    timeout=10.0,              # seconds per attempt (default 10)
    connect_timeout=5.0,       # seconds to connect (default 5)
    max_retries=2,             # extra attempts after a retryable failure (default 2, 0 disables)
    app_info="billing/3.2",    # appended to the X-Pushimo-Client header
    http_client=httpx.Client(proxy="http://proxy:3128"),  # optional, you then close it yourself
)
```

`base_url` exists for local testing only and must be `https://` (or `http://localhost`).

## Error handling

Every exception extends `PushimoError`, which carries `message` (the API's message, safe to show),
`code`, `status_code`, `details`, `field`, `request_id`, `retry_after` and `quota`.

| Exception | When |
|---|---|
| `ValidationError` | A parameter is invalid (checked locally, or HTTP 400, 413, 422). `field` names it. |
| `AuthenticationError` | 401: the key is missing, malformed or unknown. |
| `PermissionDeniedError` | 403: key revoked or rotated more than 24 hours ago, account suspended, or wrong key type. |
| `QuotaExceededError` | 402: monthly quota used up. `details["resets_at"]` says when it resets. |
| `RateLimitError` | 429 after the automatic retries. `retry_after` is in seconds. |
| `ConflictError` | 409: the same request or `dedupe_key` is still being processed. |
| `NotFoundError` | 404 or 405, usually a wrong `base_url`. |
| `ServerError` | 5xx, or a response that could not be read. |
| `APIConnectionError` | Network failure. `APITimeoutError` extends it. |
| `ConfigurationError` | Invalid options, missing key, or a User Key or site key. |

Calling `send()` without a title, or with an unknown keyword, raises Python's usual `TypeError`.

```python
from pushimo import PushimoError, QuotaExceededError

try:
    client.send("Backup done")
except QuotaExceededError as e:
    ...  # upgrade, or wait for e.details["resets_at"]
except PushimoError as e:
    log.error("Pushimo %s: %s (request %s)", e.code, e.message, e.request_id)
```

See [`examples/`](examples) for complete scripts.

## Retries and idempotency

- The SDK retries network errors, timeouts, 409, 429, 500, 502, 503 and 504, up to `max_retries`
  times, with exponential backoff. It waits `Retry-After` when the API sends it, and stops at once
  when that is more than 60 seconds.
- It never retries 400, 401, 402, 403, 404, 405, 413 or 422.
- Every `send()` carries an `Idempotency-Key`, the same one on each retry, so a retry after a timeout
  does not create a second notification or count twice. Pass `idempotency_key=` to use your own.
- `dedupe_key` is different: it is your business key (for example `order-1042-created`). Any send with
  the same key in the next 24 hours, from any process, returns the original result with
  `deduplicated=True`.

## Troubleshooting

| Symptom | Check |
|---|---|
| `ConfigurationError: No API key` | Pass the key or set `PUSHIMO_API_KEY` for the process (cron and services often have a different environment). |
| `AuthenticationError` | Copy the key again from the dashboard. It starts with `pak_live_`. |
| `PermissionDeniedError` with code `api_key_revoked` | The key was revoked or rotated more than 24 hours ago. Use the new key. |
| `ValidationError` on `source` with code `unprocessable` | The Free plan's 100 new source names per month are used. Use a fixed source name. |
| `result.devices == 0` | No phone is linked, or none has push enabled. Open the Pushimo app. |

Include `request_id` when you contact support.

## Compatibility

| SDK | Pushimo API | Python |
|---|---|---|
| 1.x | v1, API 0.10.0 or later (contract v1.9) | 3.10 – 3.13 |

The SDK follows [Semantic Versioning](https://semver.org/). New optional API fields arrive in minor
releases. Unknown response fields are ignored, so older SDK versions keep working when the API grows.

## Documentation

- Pushimo docs: https://pushimo.com/docs/
- API base URL: `https://api.pushimo.com/v1/`

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities privately as described in
[SECURITY.md](SECURITY.md).

## License

MIT. See [LICENSE](LICENSE).

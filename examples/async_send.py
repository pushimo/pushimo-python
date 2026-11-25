"""Usage: PUSHIMO_API_KEY=pak_live_… python examples/async_send.py"""

import asyncio

from pushimo import AsyncPushimo, PushimoError, QuotaExceededError, RateLimitError, ValidationError


async def main() -> None:
    async with AsyncPushimo(source="Backups", timeout=5, max_retries=3) as pushimo:
        try:
            await pushimo.send("Backup done", "3.2 GB in 4 min", priority="low")
        except ValidationError as e:
            print(f"Invalid {e.field}: {e.message}")
        except QuotaExceededError as e:
            print(f"Quota reached, resets at {e.details.get('resets_at')}")
        except RateLimitError as e:
            print(f"Rate limited, retry in {e.retry_after} s")
        except PushimoError as e:
            print(f"Pushimo {e.code}: {e.message} (request {e.request_id})")


asyncio.run(main())

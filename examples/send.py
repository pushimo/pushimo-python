"""Usage: PUSHIMO_API_KEY=pak_live_… python examples/send.py"""

import sys

from pushimo import Priority, Pushimo, PushimoError

with Pushimo(source="Shop") as pushimo:  # reads PUSHIMO_API_KEY
    try:
        result = pushimo.send(
            "New order #1042",
            "Maria ordered 3 items\nTotal: €84.00",
            priority=Priority.HIGH,
            url="https://shop.example.com/admin/orders/1042",
            metadata={"order_id": "1042", "items": 3},
            # Same key within 24 h: the original result comes back and nothing is sent twice.
            dedupe_key="order-1042-created",
        )
    except PushimoError as e:
        print(f"Pushimo error {e.code} ({e.status_code}): {e.message}", file=sys.stderr)
        sys.exit(1)

remaining = result.quota.remaining if result.quota else "n/a"
print(f"Queued {result.id} for {result.devices or 0} phone(s). Quota left: {remaining}")

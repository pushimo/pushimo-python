"""Usage: PUSHIMO_API_KEY=pak_live_… python examples/account.py"""

from pushimo import Pushimo

with Pushimo() as pushimo:
    account = pushimo.account()
    e = account.entitlements
    print(f"{account.name}, {account.plan.name}: {e.notifications_used} of {e.notification_limit} used.")

    for device in account.devices:
        print(f"- {device.name} ({device.platform}) {device.id}{'' if device.push_enabled else ' [push off]'}")

    # Send only to the first phone that can receive push.
    phone = next((d for d in account.devices if d.push_enabled), None)
    if phone:
        pushimo.send(f"Only on {phone.name}", source="Scripts", devices=[phone.id])

    usage = pushimo.usage()
    print(f"Period ends {usage.period_end:%Y-%m-%d}." if usage.period_end else "No period end.")

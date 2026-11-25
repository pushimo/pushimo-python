"""Typed results returned by the client."""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


class Priority(str, enum.Enum):
    """Notification priority. ``HIGH`` uses a heads-up alert and its own sound; ``LOW`` is quiet."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


def _dt(v: Any) -> datetime | None:
    if not isinstance(v, str) or not v:
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _int(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _str(v: Any) -> str | None:
    return v if isinstance(v, str) else None


def _obj(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


@dataclass(frozen=True)
class Quota:
    """Monthly quota. ``remaining`` can be 0 during a paid plan's grace while sends are still accepted."""

    limit: int
    remaining: int
    reset: datetime | None

    @classmethod
    def from_headers(cls, h: Mapping[str, str]) -> Quota | None:
        limit, remaining = h.get("x-pushimo-quota-limit"), h.get("x-pushimo-quota-remaining")
        if limit is None or remaining is None:
            return None
        return cls(int(limit), int(remaining), _dt(h.get("x-pushimo-quota-reset")))


@dataclass(frozen=True)
class RateLimit:
    """Rate-limit window. ``reset`` is a Unix timestamp in seconds."""

    limit: int
    remaining: int
    reset: int

    @classmethod
    def from_headers(cls, h: Mapping[str, str]) -> RateLimit | None:
        values = [h.get(f"x-ratelimit-{k}") for k in ("limit", "remaining", "reset")]
        if any(v is None for v in values):
            return None
        return cls(*(int(v) for v in values if v is not None))


@dataclass(frozen=True)
class SendResult:
    """The notification was accepted and queued. It does not mean a phone has received it."""

    id: str
    source_id: str
    status: str
    #: True when ``dedupe_key`` matched an earlier send: nothing new was sent or counted.
    deduplicated: bool
    #: Phones the notification was queued for (can be 0).
    devices: int | None
    quota: Quota | None
    rate_limit: RateLimit | None
    request_id: str | None


@dataclass(frozen=True)
class Entitlements:
    """Plan period, limits and usage of the API product."""

    plan: str
    status: str
    period_start: datetime | None
    period_end: datetime | None
    cancel_at_period_end: bool
    notification_limit: int | None
    send_rate_per_minute: int | None
    notifications_used: int | None

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Entitlements:
        limits, usage = _obj(d.get("limits")), _obj(d.get("usage"))
        return cls(
            plan=_str(d.get("plan")) or "",
            status=_str(d.get("status")) or "",
            period_start=_dt(d.get("period_start")),
            period_end=_dt(d.get("period_end")),
            cancel_at_period_end=d.get("cancel_at_period_end") is True,
            notification_limit=_int(limits.get("notifications")),
            send_rate_per_minute=_int(limits.get("send_rate_per_minute")),
            notifications_used=_int(usage.get("notifications")),
        )


@dataclass(frozen=True)
class Usage(Entitlements):
    """Result of ``GET /v1/usage``."""

    request_id: str | None = None


@dataclass(frozen=True)
class Device:
    """A phone linked to the account."""

    #: Usable in ``devices`` when sending.
    id: str
    name: str
    #: ``android`` or ``ios``.
    platform: str
    model: str | None
    #: True when a send reaches this phone right now. There is no online status.
    push_enabled: bool


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    paid: bool


@dataclass(frozen=True)
class Account:
    """Result of ``GET /v1/account``: the account behind the API key."""

    id: str
    name: str
    email: str
    plan: Plan
    entitlements: Entitlements
    device_limit: int | None
    devices_used: int | None
    #: Up to 50 phones, most recently seen first.
    devices: list[Device] = field(default_factory=list)
    history_days: int | None = None
    upgrade_url: str | None = None
    request_id: str | None = None

    @classmethod
    def from_dict(cls, d: Mapping[str, Any], request_id: str | None) -> Account:
        acc, plan, devices = _obj(d.get("account")), _obj(d.get("plan")), _obj(d.get("devices"))
        items = devices.get("list") if isinstance(devices.get("list"), list) else []
        return cls(
            id=_str(acc.get("id")) or "",
            name=_str(acc.get("name")) or "",
            email=_str(acc.get("email")) or "",
            plan=Plan(_str(plan.get("key")) or "", _str(plan.get("name")) or "", plan.get("paid") is True),
            entitlements=Entitlements.from_dict(_obj(d.get("entitlements"))),
            device_limit=_int(devices.get("limit")),
            devices_used=_int(devices.get("used")),
            devices=[
                Device(
                    id=_str(x.get("id")) or "",
                    name=_str(x.get("name")) or "",
                    platform=_str(x.get("platform")) or "",
                    model=_str(x.get("model")),
                    push_enabled=x.get("push_enabled") is True,
                )
                for x in (items or [])
                if isinstance(x, dict)
            ],
            history_days=_int(d.get("history_days")),
            upgrade_url=_str(d.get("upgrade_url")),
            request_id=request_id,
        )

"""Runs the shared fixtures (spec/fixtures/cases.json, CONFORMANCE.md) through httpx.MockTransport."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from pushimo import AsyncPushimo, Pushimo, PushimoError

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "cases.json").read_text(encoding="utf-8"))
UUID4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
# Python rejects these at the call (TypeError), before any request: the idiomatic equivalent.
TYPE_ERROR_CASES = {"validate_missing_title", "validate_unknown_field"}
TYPE_NAMES = {"APIConnectionError": "ConnectionError", "APITimeoutError": "TimeoutError"}


def iso(v: datetime | None) -> str | None:
    return v.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{v.microsecond // 1000:03d}Z" if v else None


def canonical(r: Any) -> Any:
    if r is None:
        return None
    d = {f.name: getattr(r, f.name) for f in dataclasses.fields(r)}
    if "entitlements" in d:  # Account
        return {
            "account": {"id": r.id, "name": r.name, "email": r.email},
            "plan": dataclasses.asdict(r.plan),
            "entitlements": entitlements(r.entitlements),
            "devices": {
                "limit": r.device_limit,
                "used": r.devices_used,
                "list": [dataclasses.asdict(x) for x in r.devices],
            },
            "history_days": r.history_days,
            "upgrade_url": r.upgrade_url,
            "request_id": r.request_id,
        }
    if "plan" in d:  # Usage
        return {**entitlements(r), "request_id": r.request_id}
    return {
        **{k: d[k] for k in ("id", "source_id", "status", "deduplicated", "devices", "request_id")},
        "quota": quota(r.quota),
        "rate_limit": dataclasses.asdict(r.rate_limit) if r.rate_limit else None,
    }


def entitlements(e: Any) -> dict[str, Any]:
    return {
        "plan": e.plan,
        "status": e.status,
        "period_start": iso(e.period_start),
        "period_end": iso(e.period_end),
        "cancel_at_period_end": e.cancel_at_period_end,
        "limits": {"notifications": e.notification_limit, "send_rate_per_minute": e.send_rate_per_minute},
        "usage": {"notifications": e.notifications_used},
    }


def quota(q: Any) -> dict[str, Any] | None:
    return {"limit": q.limit, "remaining": q.remaining, "reset": iso(q.reset)} if q else None


def partial(expected: Any, actual: Any, path: str) -> None:
    if isinstance(expected, dict):
        assert isinstance(actual, dict), path
        for k, v in expected.items():
            partial(v, actual.get(k), f"{path}.{k}")
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), path
        for i, v in enumerate(expected):
            partial(v, actual[i], f"{path}[{i}]")
    else:
        assert actual == expected, f"{path}: {actual!r} != {expected!r}"


class Recorder:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        nxt = self.responses.pop(0)
        if nxt.get("transport") == "network_error":
            raise httpx.ConnectError("simulated", request=request)
        if nxt.get("transport") == "timeout":
            raise httpx.ReadTimeout("simulated", request=request)
        content = nxt["raw_body"] if "raw_body" in nxt else json.dumps(nxt["body"])
        return httpx.Response(nxt["status"], headers=nxt.get("headers", {}), content=content.encode())


def run_case(case: dict[str, Any], use_async: bool) -> tuple[Any, BaseException | None, Recorder, list[float]]:
    rec = Recorder(case.get("responses", []))
    sleeps: list[float] = []
    c = case.get("client", {})
    kwargs: dict[str, Any] = {k: c[k] for k in ("source", "base_url", "max_retries") if k in c}
    key = c.get("api_key", FIXTURES["api_key"])
    params = dict(case.get("params", {}))
    if "options" in case:
        params["idempotency_key"] = case["options"]["idempotency_key"]
    op = case["operation"]
    result: Any = None
    error: BaseException | None = None

    if not use_async:
        try:
            client = Pushimo(
                key, http_client=httpx.Client(transport=httpx.MockTransport(rec)), _sleep=sleeps.append, **kwargs
            )
            if op == "send":
                result = client.send(**params)
            elif op != "construct":
                result = getattr(client, op)()
        except (PushimoError, TypeError) as e:
            error = e
        return result, error, rec, sleeps

    async def sleep(s: float) -> None:
        sleeps.append(s)

    async def main() -> Any:
        client = AsyncPushimo(
            key, http_client=httpx.AsyncClient(transport=httpx.MockTransport(rec)), _sleep=sleep, **kwargs
        )
        if op == "send":
            return await client.send(**params)
        if op != "construct":
            return await getattr(client, op)()
        return None

    try:
        result = asyncio.run(main())
    except (PushimoError, TypeError) as e:
        error = e
    return result, error, rec, sleeps


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("case", FIXTURES["cases"], ids=[c["name"] for c in FIXTURES["cases"]])
def test_case(case: dict[str, Any], use_async: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PUSHIMO_API_KEY", raising=False)
    result, error, rec, sleeps = run_case(case, use_async)

    if case["name"] in TYPE_ERROR_CASES:
        assert isinstance(error, TypeError)
        assert rec.requests == []
        return
    if "expect_error" in case:
        assert isinstance(error, PushimoError), f"expected an error, got {error!r}"
        name = type(error).__name__
        partial(
            case["expect_error"],
            {
                "type": TYPE_NAMES.get(name, name),
                "code": error.code,
                "http_status": error.status_code,
                "field": error.field,
                "retry_after": error.retry_after,
                "request_id": error.request_id,
                "message": error.message,
                "quota": quota(error.quota),
            },
            "error",
        )
    else:
        assert error is None, repr(error)
    if "expect_result" in case:
        partial(case["expect_result"], canonical(result), "result")
    if "expect_attempts" in case:
        assert len(rec.requests) == case["expect_attempts"]
    if "expect_sleeps" in case:
        assert sleeps == [float(s) for s in case["expect_sleeps"]]

    exp = case.get("expect_request", {})
    for r in rec.requests:
        if "method" in exp:
            assert r.method == exp["method"]
        if "path" in exp:
            assert r.url.path == exp["path"]
            assert str(r.url).startswith("https://api.pushimo.com/")
        if "url" in exp:
            assert str(r.url) == exp["url"]
        for name, value in exp.get("headers", {}).items():
            actual = r.headers.get(name)
            assert actual is not None, name
            if value == "{{uuid}}":
                assert UUID4.match(actual)
            elif value == "{{client}}":
                assert re.match(r"^pushimo-python/\d+\.\d+\.\d+", actual)
            else:
                assert actual == value, name
        for name in exp.get("headers_absent", []):
            assert name not in r.headers, name
        if "body" in exp:
            assert json.loads(r.content) == exp["body"]
    if case.get("expect_same_idempotency_key"):
        assert len({r.headers.get("idempotency-key") for r in rec.requests}) == 1

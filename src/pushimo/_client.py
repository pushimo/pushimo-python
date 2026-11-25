from __future__ import annotations

import asyncio
import json
import os
import random
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import httpx

from . import _validate
from ._version import __version__
from .errors import (
    APIConnectionError,
    APITimeoutError,
    ConfigurationError,
    PushimoError,
    ServerError,
    error_class_for_status,
)
from .models import Account, Entitlements, Priority, Quota, RateLimit, SendResult, Usage

DEFAULT_BASE_URL = "https://api.pushimo.com/v1/"
_MAX_RETRY_AFTER = 60
_RETRY_STATUSES = frozenset({409, 429, 500, 502, 503, 504})
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class _Secret:
    """Holds the API key so that repr(), vars() and debuggers never show it."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "_Secret('[redacted]')"


class _Base:
    def __init__(
        self,
        api_key: str | None,
        *,
        source: str | None,
        base_url: str,
        timeout: float,
        connect_timeout: float,
        max_retries: int,
        app_info: str | None,
    ) -> None:
        key = (api_key or "").strip() or os.environ.get("PUSHIMO_API_KEY", "").strip()
        if not key:
            raise ConfigurationError(
                "No API key. Pass your Pushimo API key (pak_live_…) or set PUSHIMO_API_KEY.", code="missing_api_key"
            )
        if key.upper().startswith("PUSHIMO-"):
            raise ConfigurationError(
                "This is a User Key: it only links phones. Use an API key (pak_live_…) from your Pushimo dashboard.",
                code="unsupported_credential",
            )
        if key.startswith("pwk_"):
            raise ConfigurationError(
                "This is a WordPress site key: it only works in the Pushimo WordPress plugin. "
                "Use an API key (pak_live_…).",
                code="unsupported_credential",
            )
        if key.startswith(("pat_", "prt_")):
            raise ConfigurationError(
                "App tokens cannot send notifications. Use an API key (pak_live_…).", code="unsupported_credential"
            )
        self._api_key = _Secret(key)

        url = httpx.URL(base_url) if isinstance(base_url, str) else None
        if (
            url is None
            or not url.host
            or not (url.scheme == "https" or (url.scheme == "http" and url.host in _LOCAL_HOSTS))
        ):
            raise ConfigurationError(
                "base_url must be an https:// URL (http:// is allowed only for localhost).", code="invalid_base_url"
            )
        if not isinstance(max_retries, int) or isinstance(max_retries, bool) or max_retries < 0:
            raise ConfigurationError("max_retries must be an integer of 0 or more.", code="invalid_option")
        if not timeout > 0 or not connect_timeout > 0:
            raise ConfigurationError(
                "timeout and connect_timeout must be positive numbers of seconds.", code="invalid_option"
            )
        if source is not None and not isinstance(source, str):
            raise ConfigurationError("source must be a string.", code="invalid_option")

        self._base_url = base_url.rstrip("/") + "/"
        self._source = source
        self._timeout = httpx.Timeout(timeout, connect=connect_timeout)
        self._max_retries = max_retries
        self._client_header = f"pushimo-python/{__version__}" + (f" {app_info}" if app_info else "")

    def __repr__(self) -> str:
        return f"{type(self).__name__}(base_url={self._base_url!r}, source={self._source!r})"

    def __getstate__(self) -> Any:
        raise TypeError(f"{type(self).__name__} cannot be pickled: it holds an API key.")

    def _headers(self, idempotency_key: str | None, has_body: bool) -> dict[str, str]:
        h = {
            "Authorization": f"Bearer {self._api_key.reveal()}",
            "Accept": "application/json",
            "X-Pushimo-Client": self._client_header,
            "User-Agent": self._client_header,
        }
        if has_body:
            h["Content-Type"] = "application/json"
        if idempotency_key is not None:
            h["Idempotency-Key"] = idempotency_key
        return h

    def _send_body(self, params: dict[str, Any]) -> bytes:
        source = params.pop("source", None)
        body = _validate.send_body(source=source if source is not None else self._source, **params)
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def _transport_error(e: httpx.TransportError) -> PushimoError:
        if isinstance(e, httpx.TimeoutException):
            return APITimeoutError(
                "Pushimo did not answer in time. Check your connection and try again.", code="timeout"
            )
        return APIConnectionError(
            "Could not reach Pushimo. Check your connection and try again.", code="connection_error"
        )

    @staticmethod
    def _parse(response: httpx.Response) -> tuple[dict[str, Any], str | None]:
        try:
            parsed = json.loads(response.content) if response.content else None
        except ValueError:
            parsed = None
        data_root: dict[str, Any] | None = parsed if isinstance(parsed, dict) else None
        meta = data_root.get("meta") if data_root else None
        request_id = meta.get("request_id") if isinstance(meta, dict) else None
        if not isinstance(request_id, str):
            request_id = response.headers.get("x-request-id")
        status = response.status_code
        if status < 200 or status >= 300:
            raise _error_from(response, data_root, request_id)
        data = data_root.get("data") if data_root else None
        if not isinstance(data, dict):
            raise ServerError(
                "Pushimo sent a response the SDK could not read.",
                code="invalid_response",
                status_code=status,
                request_id=request_id,
            )
        return data, request_id

    def _retry_delay(self, e: PushimoError, attempt: int) -> float | None:
        """Seconds to wait before the next attempt, or None when the error must be raised (CONFORMANCE.md §7)."""
        if attempt > self._max_retries:
            return None
        if not (isinstance(e, APIConnectionError) or e.status_code in _RETRY_STATUSES):
            return None
        if e.retry_after is not None:
            return None if e.retry_after > _MAX_RETRY_AFTER else float(e.retry_after)
        backoff: float = min(8.0, 0.5 * 2 ** (attempt - 1))
        return backoff * random.uniform(0.75, 1.25)  # noqa: S311 (jitter, not security)

    @staticmethod
    def _send_result(data: dict[str, Any], response: httpx.Response, request_id: str | None) -> SendResult:
        devices = data.get("devices")
        return SendResult(
            id=str(data.get("id") or ""),
            source_id=str(data.get("source_id") or ""),
            status=str(data.get("status") or "queued"),
            deduplicated=data.get("deduplicated") is True,
            devices=devices if isinstance(devices, int) and not isinstance(devices, bool) else None,
            quota=Quota.from_headers(response.headers),
            rate_limit=RateLimit.from_headers(response.headers),
            request_id=request_id,
        )

    @staticmethod
    def _usage(data: dict[str, Any], request_id: str | None) -> Usage:
        e = Entitlements.from_dict(data)
        return Usage(**{**e.__dict__, "request_id": request_id})


def _error_from(response: httpx.Response, root: dict[str, Any] | None, request_id: str | None) -> PushimoError:
    status = response.status_code
    raw = root.get("error") if root else None
    error: dict[str, Any] = raw if isinstance(raw, dict) else {}
    raw_code = error.get("code")
    code: str = raw_code if isinstance(raw_code, str) else f"http_{status}"
    message = error.get("message")
    if not isinstance(message, str):
        message = (
            f"Pushimo is having a problem right now (HTTP {status}). Please try again in a minute."
            if status >= 500
            else f"The request failed with HTTP {status}."
        )
    raw_details = error.get("details")
    details: dict[str, Any] = raw_details if isinstance(raw_details, dict) else {}
    header = response.headers.get("retry-after", "").strip()
    retry_after: int | None = int(header) if header.isdigit() else None
    detail_retry = details.get("retry_after")
    if retry_after is None and isinstance(detail_retry, int):
        retry_after = detail_retry
    cls = error_class_for_status(status)
    return cls(
        message,
        code=code,
        status_code=status,
        details=details,
        request_id=request_id,
        retry_after=retry_after,
        quota=Quota.from_headers(response.headers),
    )


class Pushimo(_Base):
    """Pushimo API client (synchronous).

    >>> client = Pushimo(source="Shop")  # reads PUSHIMO_API_KEY
    >>> client.send("New order", message="Order #1042")

    Use it as a context manager, or call :meth:`close`, to release connections.
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        source: str | None = None,
        timeout: float = 10.0,
        connect_timeout: float = 5.0,
        max_retries: int = 2,
        app_info: str | None = None,
        http_client: httpx.Client | None = None,
        base_url: str = DEFAULT_BASE_URL,
        _sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(
            api_key,
            source=source,
            base_url=base_url,
            timeout=timeout,
            connect_timeout=connect_timeout,
            max_retries=max_retries,
            app_info=app_info,
        )
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(follow_redirects=False)
        self._sleep = _sleep

    def send(
        self,
        title: str,
        message: str | None = None,
        *,
        source: str | None = None,
        priority: Priority | str | None = None,
        url: str | None = None,
        image_url: str | None = None,
        metadata: Mapping[str, str | int | bool] | None = None,
        dedupe_key: str | None = None,
        devices: Sequence[str] | None = None,
        idempotency_key: str | None = None,
    ) -> SendResult:
        """Sends a notification to the account's phones (``POST /v1/push``).

        The result means the notification was accepted and queued, not that a phone received it.
        """
        body = self._send_body(
            dict(
                title=title,
                message=message,
                source=source,
                priority=priority,
                url=url,
                image_url=image_url,
                metadata=metadata,
                dedupe_key=dedupe_key,
                devices=devices,
            )
        )
        response, data, request_id = self._request("POST", "push", body, idempotency_key or str(uuid.uuid4()))
        return self._send_result(data, response, request_id)

    def account(self) -> Account:
        """The account behind the API key: name, API plan, usage and phones (``GET /v1/account``)."""
        _, data, request_id = self._request("GET", "account")
        return Account.from_dict(data, request_id)

    def usage(self) -> Usage:
        """Plan period, limits and usage of the API product (``GET /v1/usage``)."""
        _, data, request_id = self._request("GET", "usage")
        return self._usage(data, request_id)

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> Pushimo:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _request(
        self, method: str, path: str, body: bytes | None = None, idempotency_key: str | None = None
    ) -> tuple[httpx.Response, dict[str, Any], str | None]:
        headers = self._headers(idempotency_key, body is not None)
        attempt = 0
        while True:
            attempt += 1
            try:
                try:
                    response = self._http.request(
                        method,
                        self._base_url + path,
                        content=body,
                        headers=headers,
                        timeout=self._timeout,
                        follow_redirects=False,
                    )
                except httpx.TransportError as e:
                    raise self._transport_error(e) from None
                data, request_id = self._parse(response)
                return response, data, request_id
            except PushimoError as e:
                wait = self._retry_delay(e, attempt)
                if wait is None:
                    raise
                self._sleep(wait)


class AsyncPushimo(_Base):
    """Pushimo API client for asyncio. Same options and methods as :class:`Pushimo`, awaited.

    >>> async with AsyncPushimo(source="Shop") as client:
    ...     await client.send("New order")
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        source: str | None = None,
        timeout: float = 10.0,
        connect_timeout: float = 5.0,
        max_retries: int = 2,
        app_info: str | None = None,
        http_client: httpx.AsyncClient | None = None,
        base_url: str = DEFAULT_BASE_URL,
        _sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        super().__init__(
            api_key,
            source=source,
            base_url=base_url,
            timeout=timeout,
            connect_timeout=connect_timeout,
            max_retries=max_retries,
            app_info=app_info,
        )
        self._owns_client = http_client is None
        self._http = http_client or httpx.AsyncClient(follow_redirects=False)
        self._sleep = _sleep

    async def send(
        self,
        title: str,
        message: str | None = None,
        *,
        source: str | None = None,
        priority: Priority | str | None = None,
        url: str | None = None,
        image_url: str | None = None,
        metadata: Mapping[str, str | int | bool] | None = None,
        dedupe_key: str | None = None,
        devices: Sequence[str] | None = None,
        idempotency_key: str | None = None,
    ) -> SendResult:
        """Sends a notification to the account's phones (``POST /v1/push``)."""
        body = self._send_body(
            dict(
                title=title,
                message=message,
                source=source,
                priority=priority,
                url=url,
                image_url=image_url,
                metadata=metadata,
                dedupe_key=dedupe_key,
                devices=devices,
            )
        )
        response, data, request_id = await self._request("POST", "push", body, idempotency_key or str(uuid.uuid4()))
        return self._send_result(data, response, request_id)

    async def account(self) -> Account:
        """The account behind the API key (``GET /v1/account``)."""
        _, data, request_id = await self._request("GET", "account")
        return Account.from_dict(data, request_id)

    async def usage(self) -> Usage:
        """Plan period, limits and usage of the API product (``GET /v1/usage``)."""
        _, data, request_id = await self._request("GET", "usage")
        return self._usage(data, request_id)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    async def __aenter__(self) -> AsyncPushimo:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def _request(
        self, method: str, path: str, body: bytes | None = None, idempotency_key: str | None = None
    ) -> tuple[httpx.Response, dict[str, Any], str | None]:
        headers = self._headers(idempotency_key, body is not None)
        attempt = 0
        while True:
            attempt += 1
            try:
                try:
                    response = await self._http.request(
                        method,
                        self._base_url + path,
                        content=body,
                        headers=headers,
                        timeout=self._timeout,
                        follow_redirects=False,
                    )
                except httpx.TransportError as e:
                    raise self._transport_error(e) from None
                data, request_id = self._parse(response)
                return response, data, request_id
            except PushimoError as e:
                wait = self._retry_delay(e, attempt)
                if wait is None:
                    raise
                await self._sleep(wait)

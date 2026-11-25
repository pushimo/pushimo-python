"""Errors raised by the Pushimo SDK. Every error extends :class:`PushimoError`."""

from __future__ import annotations

from typing import Any

from .models import Quota


class PushimoError(Exception):
    """Base class of every SDK error.

    ``message`` is the API's own message when there is one: plain English, safe to show.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
        request_id: str | None = None,
        retry_after: int | None = None,
        quota: Quota | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        #: API error code (``quota_exceeded``…) or an SDK code (``timeout``…).
        self.code = code
        #: HTTP status, or ``None`` for local and network errors.
        self.status_code = status_code
        self.details: dict[str, Any] = details or {}
        self.request_id = request_id
        #: Seconds to wait, from ``Retry-After``.
        self.retry_after = retry_after
        self.quota = quota

    @property
    def field(self) -> str | None:
        """The field the error is about, when the API or the SDK named one."""
        f = self.details.get("field")
        return f if isinstance(f, str) else None

    def __repr__(self) -> str:
        return f"{type(self).__name__}(code={self.code!r}, status_code={self.status_code!r}, message={self.message!r})"


class ConfigurationError(PushimoError):
    """Invalid client options (raised before any request)."""


class ValidationError(PushimoError):
    """A parameter is invalid: 400, 413, 422, or rejected locally before sending."""


class AuthenticationError(PushimoError):
    """401: the API key is missing, malformed or unknown."""


class PermissionDeniedError(PushimoError):
    """403: key revoked, account suspended, or credential not allowed here."""


class QuotaExceededError(PushimoError):
    """402: the monthly notification quota is used up. Not retried."""


class NotFoundError(PushimoError):
    """404 or 405: usually a wrong base URL."""


class ConflictError(PushimoError):
    """409: the same request or dedupe_key is still being processed."""


class RateLimitError(PushimoError):
    """429: too many requests. See ``retry_after``."""


class ServerError(PushimoError):
    """5xx, or a response the SDK could not read."""


class APIConnectionError(PushimoError):
    """The API could not be reached (DNS, TCP or TLS failure)."""


class APITimeoutError(APIConnectionError):
    """The request timed out."""


def error_class_for_status(status: int) -> type[PushimoError]:
    if status in (400, 413, 422):
        return ValidationError
    if status == 401:
        return AuthenticationError
    if status == 402:
        return QuotaExceededError
    if status == 403:
        return PermissionDeniedError
    if status in (404, 405):
        return NotFoundError
    if status == 409:
        return ConflictError
    if status == 429:
        return RateLimitError
    if status >= 500:
        return ServerError
    return PushimoError

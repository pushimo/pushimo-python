"""Local checks for what the API's HTML-to-text cleaning cannot change (CONFORMANCE.md §4).

Text length limits are left to the API, which measures them after cleaning.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

from .errors import ValidationError
from .models import Priority

_DEVICE_ID = re.compile(r"^dev_[0-9A-HJKMNP-TV-Z]{26}$")
_PRIORITIES = {"low", "normal", "high"}


def _fail(field: str, message: str) -> ValidationError:
    return ValidationError(message, code="validation_failed", details={"field": field})


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise _fail(field, f"{field} must be a string.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise _fail(field, f"{field} must be valid Unicode text.") from None
    return value


def _url(value: Any, field: str, https_only: bool) -> str:
    v = _text(value, field)
    try:
        parts = urlsplit(v)
        scheme, host = parts.scheme.lower(), parts.hostname or ""
    except ValueError:
        scheme, host = "", ""
    ok = scheme == "https" if https_only else scheme in ("http", "https")
    if not ok or not host or re.search(r"\s", v):
        raise _fail(
            field, f"{field} must be an https:// URL." if https_only else f"{field} must be an http:// or https:// URL."
        )
    return v


def _metadata(value: Any) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise _fail("metadata", "metadata must be a dict of strings.")
    if len(value) > 20:
        raise _fail("metadata", "metadata can have at most 20 keys.")
    out: dict[str, str] = {}
    for k, v in value.items():
        if not isinstance(k, str) or not 1 <= len(k) <= 40:
            raise _fail("metadata", "metadata keys must be strings of 1 to 40 characters.")
        if isinstance(v, bool):
            out[k] = "true" if v else "false"
        elif isinstance(v, int):
            out[k] = str(v)
        elif isinstance(v, str):
            out[k] = _text(v, "metadata")
        else:
            raise _fail("metadata", f"metadata.{k} must be a string.")
    return out


def send_body(
    *,
    title: Any,
    source: Any,
    message: Any = None,
    priority: Any = None,
    url: Any = None,
    image_url: Any = None,
    metadata: Any = None,
    dedupe_key: Any = None,
    devices: Any = None,
) -> dict[str, Any]:
    """Builds the JSON body of ``POST /v1/push``. Python counts ``len()`` in code points, like the API."""
    if not isinstance(source, str) or not source.strip():
        raise _fail("source", "source is required: pass it to send() or set source= on the client.")
    if not isinstance(title, str) or not title.strip():
        raise _fail("title", "title is required.")
    body: dict[str, Any] = {"source": _text(source, "source"), "title": _text(title, "title")}
    if message is not None:
        body["message"] = _text(message, "message")
    if priority is not None:
        p = priority.value if isinstance(priority, Priority) else priority
        if p not in _PRIORITIES:
            raise _fail("priority", "priority must be one of: low, normal, high.")
        body["priority"] = p
    if url is not None:
        body["url"] = _url(url, "url", False)
    if image_url is not None:
        body["image_url"] = _url(image_url, "image_url", True)
    if metadata is not None:
        body["metadata"] = _metadata(metadata)
    if dedupe_key is not None:
        k = _text(dedupe_key, "dedupe_key")
        if not 1 <= len(k) <= 128:
            raise _fail("dedupe_key", "dedupe_key must be between 1 and 128 characters.")
        body["dedupe_key"] = k
    if devices is not None:
        if isinstance(devices, (str, bytes)) or not isinstance(devices, Sequence) or len(devices) > 20:
            raise _fail("devices", "devices must be a list of at most 20 device ids (dev_…).")
        for d in devices:
            if not isinstance(d, str) or not _DEVICE_ID.match(d):
                raise _fail("devices", "devices must contain device ids like dev_01H….")
        body["devices"] = list(devices)
    return body

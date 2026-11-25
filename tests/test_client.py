from __future__ import annotations

import json
import pickle
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import pytest

from pushimo import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    Priority,
    Pushimo,
    PushimoError,
    ValidationError,
)

KEY = "pak_live_0123456789abcdefghijABCDEFGHIJ01"
OK = {"data": {"id": "ntf_x", "source_id": "src_x", "status": "queued", "deduplicated": False}}


def mock(seen: list[httpx.Request], status: int = 202, body: Any = OK) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_reads_key_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUSHIMO_API_KEY", KEY)
    seen: list[httpx.Request] = []
    Pushimo(source="Env", http_client=mock(seen)).send("Hi")
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"


def test_priority_enum_app_info_and_new_idempotency_key_per_send() -> None:
    seen: list[httpx.Request] = []
    client = Pushimo(KEY, source="S", app_info="my-app/2.1", http_client=mock(seen))
    client.send("A", priority=Priority.HIGH)
    client.send("B")
    assert json.loads(seen[0].content)["priority"] == "high"
    assert seen[0].headers["idempotency-key"] != seen[1].headers["idempotency-key"]
    assert seen[0].headers["x-pushimo-client"].endswith(" my-app/2.1")


def test_key_never_exposed() -> None:
    seen: list[httpx.Request] = []
    body = {"error": {"code": "invalid_api_key", "message": "API key missing or not recognised."}}
    client = Pushimo(KEY, source="S", max_retries=0, http_client=mock(seen, 401, body))
    assert KEY not in repr(client)
    assert KEY not in repr(vars(client))
    with pytest.raises(TypeError):
        pickle.dumps(client)
    with pytest.raises(AuthenticationError) as info:
        client.send("Hi")
    assert KEY not in repr(info.value) and KEY not in str(info.value) and KEY not in repr(vars(info.value))


def test_non_string_title_is_rejected_locally() -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(ValidationError) as info:
        Pushimo(KEY, source="S", http_client=mock(seen)).send(123)  # type: ignore[arg-type]
    assert info.value.field == "title" and seen == []


def test_context_manager_closes_owned_client() -> None:
    with Pushimo(KEY) as client:
        http = client._http
    assert http.is_closed


class Handler(BaseHTTPRequestHandler):
    last: dict[str, Any] = {}  # noqa: RUF012

    def log_message(self, *args: Any) -> None:
        pass

    def _reply(self) -> None:
        length = int(self.headers.get("content-length") or 0)
        Handler.last = {"headers": dict(self.headers), "body": self.rfile.read(length).decode("utf-8")}
        if self.path.startswith("/slow/"):
            time.sleep(1.5)
        if self.path.startswith("/redirect/"):
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/")
            self.end_headers()
            return
        payload = json.dumps(
            {"data": {**OK["data"], "id": "ntf_local", "devices": 1}, "meta": {"request_id": "req_local"}}
        ).encode()
        self.send_response(202)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Pushimo-Quota-Limit", "1000")
        self.send_header("X-Pushimo-Quota-Remaining", "999")
        self.send_header("X-Pushimo-Quota-Reset", "2026-12-01T00:00:00.000Z")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = _reply
    do_POST = _reply


@pytest.fixture(scope="module")
def server() -> Iterator[str]:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_real_http_send(server: str) -> None:
    with Pushimo(KEY, source="Local", base_url=f"{server}/v1") as client:
        r = client.send("Café ✅", message="two\nlines")
    assert (r.id, r.devices, r.request_id) == ("ntf_local", 1, "req_local")
    assert r.quota is not None and r.quota.remaining == 999 and r.quota.reset is not None
    assert Handler.last["headers"]["Authorization"] == f"Bearer {KEY}"
    assert json.loads(Handler.last["body"]) == {"source": "Local", "title": "Café ✅", "message": "two\nlines"}


def test_real_http_timeout(server: str) -> None:
    with (
        Pushimo(KEY, base_url=f"{server}/slow/v1/", timeout=0.3, max_retries=0) as client,
        pytest.raises(APITimeoutError),
    ):
        client.usage()


def test_real_http_redirect_not_followed(server: str) -> None:
    with Pushimo(KEY, base_url=f"{server}/redirect/v1/", max_retries=0) as client, pytest.raises(PushimoError) as info:
        client.usage()
    assert info.value.status_code == 302 and info.value.code == "http_302"


def test_real_http_connection_refused() -> None:
    with Pushimo(KEY, base_url="http://127.0.0.1:1/v1/", max_retries=0) as client, pytest.raises(APIConnectionError):
        client.usage()

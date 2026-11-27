"""Slice 7, D4: the local signing proxy lets the unchanged UI call the IAM-protected function URL
(AC-03)."""

import threading
import urllib.error
import urllib.request
from email.message import Message
from http.server import ThreadingHTTPServer
from typing import Any

from botocore.credentials import Credentials

from study_planner_infra import signing_proxy
from study_planner_infra.signing_proxy import forward, make_handler

TARGET = "https://abc123.lambda-url.us-east-2.on.aws"


class Upstream:
    """Stands in for urllib's opener: records the signed request, answers or fails."""

    def __init__(self, status: int = 201, body: bytes = b'{"ok": true}') -> None:
        self.status = status
        self.body = body
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> Any:
        self.requests.append(request)
        headers = Message()
        headers["Content-Type"] = "application/json"
        headers["X-Correlation-ID"] = "c-1"
        headers["Access-Control-Allow-Origin"] = "http://localhost:3000"
        headers["Server"] = "hidden"
        if self.status >= 400:
            raise urllib.error.HTTPError(request.full_url, self.status, "x", headers, None)

        class Response:
            status = self.status

            def __init__(self, body: bytes) -> None:
                self.headers = headers
                self._body = body

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> "Response":
                return self

            def __exit__(self, *args: Any) -> None:
                return None

        return Response(self.body)


def credentials() -> Credentials:
    return Credentials("AKIDEXAMPLE", "secret", "token")


def test_a_request_is_forwarded_signed_for_lambda() -> None:
    upstream = Upstream()

    status, headers, body = forward(
        "POST",
        "/plans?x=1",
        {
            "Content-Type": "application/json",
            "X-Learner-Id": "l-1",
            "Cookie": "drop me",
            "Access-Control-Request-Method": "POST",  # a browser preflight reaches FastAPI's CORS
            "Access-Control-Request-Headers": "content-type",
        },
        b'{"goal": "g"}',
        TARGET,
        "us-east-2",
        credentials,
        upstream,
    )

    sent = upstream.requests[0]
    assert sent.full_url == f"{TARGET}/plans?x=1" and sent.get_method() == "POST"
    assert sent.data == b'{"goal": "g"}'
    signed = {k.lower(): v for k, v in sent.header_items()}
    assert signed["authorization"].startswith("AWS4-HMAC-SHA256")
    assert "/lambda/aws4_request" in signed["authorization"]
    assert signed["x-learner-id"] == "l-1" and "cookie" not in signed
    assert signed["access-control-request-method"] == "POST"
    assert (status, body) == (201, b'{"ok": true}')
    assert headers["X-Correlation-ID"] == "c-1" and "Server" not in headers


def test_upstream_errors_pass_through_with_their_body() -> None:
    status, headers, _ = forward(
        "GET", "/plans/x", {}, b"", TARGET, "us-east-2", credentials, Upstream(status=422)
    )

    assert status == 422 and headers["Content-Type"] == "application/json"


def test_the_proxy_serves_the_ui_on_localhost() -> None:
    upstream = Upstream(status=200)
    handler = make_handler(TARGET, "us-east-2", credentials, upstream)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        for method, data in (("GET", None), ("POST", b"{}"), ("PUT", b"{}"), ("DELETE", None)):
            request = urllib.request.Request(f"{base}/subjects", data=data, method=method)
            with urllib.request.urlopen(request) as answer:  # noqa: S310 - local test server
                assert answer.status == 200
        options = urllib.request.Request(f"{base}/plans", method="OPTIONS")
        with urllib.request.urlopen(options) as answer:  # noqa: S310
            assert answer.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    finally:
        server.shutdown()
    assert [r.get_method() for r in upstream.requests] == [
        "GET",
        "POST",
        "PUT",
        "DELETE",
        "OPTIONS",
    ]


def test_the_command_reads_the_target_and_serves(monkeypatch: Any) -> None:
    served: list[Any] = []

    class Server:
        def __init__(self, address: Any, handler: Any) -> None:
            served.append(address)

        def serve_forever(self) -> None:
            served.append("serving")

    monkeypatch.setattr(signing_proxy, "ThreadingHTTPServer", Server)
    signing_proxy.main([TARGET, "--port", "8123"])

    assert served == [("127.0.0.1", 8123), "serving"]

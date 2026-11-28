"""A local signing proxy for the hosted API (Slice 7, D4).

The function URL uses AWS_IAM auth: every request must be signed with SigV4 by a role allowed to
invoke it. Browsers cannot sign, so until Slice 8 adds sign-in, this proxy listens on
localhost:8000 (where the UI already calls the API), signs each request with your credentials,
and forwards it. Only the headers the API needs are forwarded; cookies never are.

Usage: python -m study_planner_infra.signing_proxy <function-url> [--port 8000]
"""

import argparse
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

FORWARDED = (
    "content-type",
    "x-learner-id",
    "origin",
    "accept",
    "access-control-request-method",
    "access-control-request-headers",
)
RETURNED = (
    "content-type",
    "x-correlation-id",
    "x-trace-id",
    "retry-after",
    "access-control-allow-origin",
    "access-control-allow-methods",
    "access-control-allow-headers",
    "access-control-expose-headers",
    "access-control-allow-credentials",
    "vary",
)
TIMEOUT_SECONDS = 150  # longer than the Lambda's 120 s


def forward(
    method: str,
    path: str,
    headers: Mapping[str, str],
    body: bytes,
    target: str,
    region: str,
    credentials: Callable[[], Any],
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> tuple[int, dict[str, str], bytes]:
    """Sign one request for Lambda and send it; the upstream status, headers and body."""
    url = target.rstrip("/") + path
    kept = {k: v for k, v in headers.items() if k.lower() in FORWARDED}
    signing = AWSRequest(method=method, url=url, data=body or None, headers=kept)
    SigV4Auth(credentials(), "lambda", region).add_auth(signing)
    request = urllib.request.Request(  # noqa: S310 - the target is the owner's function URL
        url, data=body or None, method=method, headers=dict(signing.headers.items())
    )
    try:
        with opener(request, timeout=TIMEOUT_SECONDS) as response:
            status, answer, payload = response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        status, answer, payload = error.code, error.headers, error.read() if error.fp else b""
    returned = {k: v for k, v in answer.items() if k.lower() in RETURNED}
    return status, returned, payload


def make_handler(
    target: str,
    region: str,
    credentials: Callable[[], Any],
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _relay(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            status, headers, payload = forward(
                self.command,
                self.path,
                dict(self.headers.items()),
                body,
                target,
                region,
                credentials,
                opener,
            )
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = do_POST = do_PUT = do_DELETE = do_OPTIONS = _relay

        def log_message(self, format: str, *args: Any) -> None:
            print(f"{self.command} {self.path} -> {args[1] if len(args) > 1 else ''}")

    return Handler


def _credentials() -> Any:  # pragma: no cover - the owner's credentials
    credentials = boto3.Session().get_credentials()
    return credentials.get_frozen_credentials() if credentials else None


def main(argv: Sequence[str]) -> None:
    parser = argparse.ArgumentParser(prog="signing-proxy")
    parser.add_argument("target")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--region", default="us-east-2")
    args = parser.parse_args(argv)
    handler = make_handler(args.target, args.region, _credentials)
    print(f"Signing proxy: http://127.0.0.1:{args.port} -> {args.target}")
    ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()


if __name__ == "__main__":  # pragma: no cover
    import sys

    main(sys.argv[1:])

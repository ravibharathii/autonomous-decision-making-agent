"""Least-privilege probe (Slice 5a): one signed MCP initialize request to the tool Gateway.

Usage: uv run python scripts/gateway_probe.py <gateway_url>   (with the role's credentials in env)
Exit 0 when the Gateway accepts the caller; prints AccessDeniedException and exits 1 on 401/403.
"""

import json
import sys

import httpx2

from study_planner_api.tool_gateway import SigV4HttpAuth, app_credentials

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "least-privilege-probe", "version": "1"},
    },
}


def main(url: str) -> int:
    with httpx2.Client(auth=SigV4HttpAuth(app_credentials(), "us-east-2"), timeout=15) as client:
        response = client.post(
            url,
            content=json.dumps(INITIALIZE).encode(),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )
    if response.status_code in (401, 403):
        print(f"AccessDeniedException: HTTP {response.status_code}")
        return 1
    print(f"HTTP {response.status_code}")
    return 0 if response.is_success else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

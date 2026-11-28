"""Tool errors as data (Slice 5b), shared by the Gateway client and the in-process fakes."""

import re
from typing import Any

# The Gateway's DEBUG exception level passes the target's HTTP status through (spike, 5b).
_HTTP_STATUS = re.compile(r"API request failed with status: (\d{3})")


def tool_error(text: str) -> dict[str, Any]:
    """A tool error, with the target's HTTP status when the Gateway passed it through."""
    status = _HTTP_STATUS.search(text)
    return {"error": text or "Tool error", **({"status": int(status.group(1))} if status else {})}

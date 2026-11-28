"""An in-process YouTube search for --fake and --local (Slice 5f, D8): no key, no network, $0.

It answers in the shape of the YouTube Data API's search.list response (items with id.videoId
and snippet), as the Gateway's OpenAPI target passes it through.
"""

from typing import Any


class FakeYouTube:
    """Three sample videos named after the search words. Set `fail` for one failed search."""

    def __init__(self) -> None:
        self.searches = 0
        self.fail = False

    def run(self, arguments: dict[str, Any]) -> dict[str, Any]:
        self.searches += 1
        if self.fail:
            self.fail = False
            return {"error": "unavailable", "status": 500}
        words = str(arguments.get("q", ""))
        titles = (f"{words} explained", f"{words} in 10 minutes", f"Hands-on {words}")
        return {
            "items": [
                {
                    "id": {"kind": "youtube#video", "videoId": f"sample{index:05d}"},
                    "snippet": {
                        "title": title,
                        "channelTitle": "Sample Channel",
                        "description": f"A sample video for offline runs: {title}.",
                    },
                }
                for index, title in enumerate(titles, start=1)
            ]
        }

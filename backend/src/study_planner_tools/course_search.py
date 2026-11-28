"""Knowledge Base search for one subject (moved from the app in Slice 5a)."""

import hashlib
from typing import Any

MAX_RESULTS = 5


def search_knowledge_base(
    runtime: Any, knowledge_base_id: str, subject_id: str, query: str, limit: int
) -> list[dict[str, Any]]:
    """Retrieve up to limit chunks of one subject's material, best first, as citable dicts."""
    response = runtime.retrieve(
        knowledgeBaseId=knowledge_base_id,
        retrievalQuery={"text": query},
        retrievalConfiguration={
            "vectorSearchConfiguration": {
                "numberOfResults": limit,
                "filter": {"equals": {"key": "subject_id", "value": subject_id}},
            }
        },
    )
    return [_chunk(result) for result in response["retrievalResults"]]


def _chunk(result: dict[str, Any]) -> dict[str, Any]:
    metadata = result.get("metadata", {})
    text = result["content"]["text"]
    chunk_id = (
        metadata.get("x-amz-bedrock-kb-chunk-id")
        or hashlib.sha256(
            f"{result['location']['s3Location']['uri']}\n{text}".encode()
        ).hexdigest()[:16]
    )
    return {
        "chunk_id": str(chunk_id),
        "text": text,
        "score": round(float(result["score"]), 4),
        "source_id": str(metadata.get("source_id", "")),
        "title": str(metadata.get("title", "Untitled source")),
        "official_url": str(metadata.get("official_url", "")),
        "version": str(metadata.get("version", "")),
    }

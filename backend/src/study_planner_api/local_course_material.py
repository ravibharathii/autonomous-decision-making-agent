"""Offline course material adapters: files on disk and a small TF-IDF search ($0, no AWS).

They mirror the Knowledge Base flow: documents are stored with a `.metadata.json`, an ingestion
builds the index from the current documents, and search sees only what was last ingested. Ranking
is lexical, so it differs from the Knowledge Base's embedding similarity.
"""

import json
import math
import os
import re
from collections import Counter
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from study_planner_api.course_material import (
    IngestionJob,
    RetrievedChunk,
    SourceRecord,
    document_metadata,
)

CHUNK_WORDS = 200
CHUNK_OVERLAP = 40
_TOKEN = re.compile(r"[a-z0-9]+")


class LocalDocumentStore:
    """Documents under `<root>/documents/<key>` with `<key>.metadata.json` beside them."""

    def __init__(self, root: Path) -> None:
        self._documents = root / "documents"

    def put(self, record: SourceRecord, content: bytes, previous_key: str | None) -> None:
        path = self._documents / record.document_key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        Path(f"{path}.metadata.json").write_text(json.dumps(document_metadata(record)))
        if previous_key and previous_key != record.document_key:
            previous = self._documents / previous_key
            previous.unlink(missing_ok=True)
            Path(f"{previous}.metadata.json").unlink(missing_ok=True)


def extract_text(filename: str, content: bytes) -> str:
    """Plain text of a Markdown, text or PDF document."""
    if filename.endswith(".pdf"):
        reader = PdfReader(BytesIO(content))
        return "\n".join(page.extract_text() for page in reader.pages)
    return content.decode("utf-8", errors="replace")


def chunk_words(text: str, size: int, overlap: int) -> list[str]:
    """Split text into windows of `size` words, each starting `size - overlap` words later."""
    words = text.split()
    chunks: list[str] = []
    start = 0
    while start < len(words):
        chunks.append(" ".join(words[start : start + size]))
        if start + size >= len(words):
            break
        start += size - overlap
    return chunks


class LocalIngestion:
    """Rebuild `<root>/index.json` from the current documents; completes immediately."""

    def __init__(self, root: Path, now: Callable[[], str]) -> None:
        self._root = root
        self._now = now
        self._jobs: dict[str, IngestionJob] = {}

    def start(self) -> IngestionJob:
        documents = self._root / "documents"
        chunks: list[dict[str, Any]] = []
        scanned, failures = 0, []
        for path in sorted(documents.glob("*/*/document.*")):
            if path.name.endswith(".metadata.json"):
                continue
            scanned += 1
            attributes = json.loads(Path(f"{path}.metadata.json").read_text())["metadataAttributes"]
            try:
                text = extract_text(path.name, path.read_bytes())
            except PyPdfError:
                text = ""
            pieces = chunk_words(text, CHUNK_WORDS, CHUNK_OVERLAP)
            if not pieces:
                failures.append(f"{path.relative_to(documents).as_posix()}: unreadable")
            for number, piece in enumerate(pieces):
                chunk_id = f"{attributes['source_id']}-{attributes['version']}-{number:03d}"
                chunks.append({**attributes, "chunk_id": chunk_id, "text": piece})
        index = self._root / "index.json"
        temporary = index.with_suffix(".tmp")
        temporary.write_text(json.dumps({"chunks": chunks}))
        os.replace(temporary, index)

        timestamp = self._now()
        job = IngestionJob(
            job_id=str(uuid4()),
            status="COMPLETE",
            started_at=timestamp,
            updated_at=timestamp,
            statistics={
                "documents_scanned": scanned,
                "documents_indexed": scanned - len(failures),
                "documents_failed": len(failures),
            },
            failure_reasons=tuple(failures),
        )
        self._jobs[job.job_id] = job
        return job

    def get(self, job_id: str) -> IngestionJob:
        return self._jobs[job_id]


class LocalRetriever:
    """TF-IDF cosine similarity over the last ingested chunks of one subject."""

    def __init__(self, root: Path) -> None:
        self._index = root / "index.json"

    def search(self, query: str, subject_id: str, limit: int) -> list[RetrievedChunk]:
        if not self._index.exists():
            return []
        chunks = [
            chunk
            for chunk in json.loads(self._index.read_text())["chunks"]
            if chunk["subject_id"] == subject_id
        ]
        counts = [Counter(_tokens(chunk["text"])) for chunk in chunks]
        frequency = Counter(term for count in counts for term in count)
        idf = {
            term: math.log((1 + len(chunks)) / (1 + documents)) + 1
            for term, documents in frequency.items()
        }
        query_vector = {term: idf.get(term, 0.0) for term in set(_tokens(query))}
        scored = []
        for chunk, count in zip(chunks, counts, strict=True):
            vector = {term: tf * idf[term] for term, tf in count.items()}
            score = _cosine(query_vector, vector)
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            RetrievedChunk(
                chunk_id=chunk["chunk_id"],
                text=chunk["text"],
                score=round(score, 4),
                source_id=chunk["source_id"],
                title=chunk["title"],
                official_url=chunk["official_url"],
                version=chunk["version"],
            )
            for score, chunk in scored[:limit]
        ]


def _tokens(text: str) -> list[str]:
    return [token for token in _TOKEN.findall(text.lower()) if len(token) > 1]


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    dot = sum(weight * right.get(term, 0.0) for term, weight in left.items())
    if dot == 0:
        return 0.0
    norm = math.sqrt(sum(w * w for w in left.values())) * math.sqrt(
        sum(w * w for w in right.values())
    )
    return dot / norm

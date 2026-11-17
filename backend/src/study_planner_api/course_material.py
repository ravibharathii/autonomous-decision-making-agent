"""Administrator-managed course material: rules, ports and the service that applies them (Slice 3b).

A source is an approved document for one subject, identified by its official URL. Each upload is a
new version; the latest registered version is current and is the only one in the document store,
so ingestion indexes current material only. Older versions stay in the registry as history.
"""

import hashlib
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath
from typing import Any, Protocol
from urllib.parse import urlparse

MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
MAX_QUERY_CHARACTERS = 500
MAX_RESULTS = 10
DOCUMENT_TYPES = {".md": "text/markdown", ".txt": "text/plain", ".pdf": "application/pdf"}
TERMINAL_JOB_STATUSES = frozenset({"COMPLETE", "FAILED", "STOPPED"})
_VERSION = re.compile(r"^[A-Za-z0-9._-]{1,40}$")


class CourseMaterialError(ValueError):
    """An administrator request breaks a course material rule; nothing was changed."""


class SourceVersionExistsError(Exception):
    """This version of the source is already registered."""

    def __init__(self, source_id: str, version: str) -> None:
        super().__init__(f"Version '{version}' of source '{source_id}' is already registered")


@dataclass(frozen=True)
class SourceUpload:
    """An approved document as submitted by the administrator."""

    subject_id: str
    title: str
    official_url: str
    version: str
    filename: str
    content: bytes


@dataclass(frozen=True)
class SourceRecord:
    """One registered version of a source."""

    subject_id: str
    source_id: str
    title: str
    official_url: str
    version: str
    document_key: str
    registered_at: str
    current: bool = False


@dataclass(frozen=True)
class IngestionJob:
    """One run that chunks, embeds and indexes the current documents."""

    job_id: str
    status: str
    started_at: str
    updated_at: str
    statistics: dict[str, int] = field(default_factory=dict)
    failure_reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class RetrievedChunk:
    """A passage returned by a search, with what is needed to cite it."""

    chunk_id: str
    text: str
    score: float
    source_id: str
    title: str
    official_url: str
    version: str


class DocumentStore(Protocol):
    def put(self, record: SourceRecord, content: bytes, previous_key: str | None) -> None:
        """Store the document and its metadata; remove the previous version's files if moved."""


class SourceRegistry(Protocol):
    def add_version(self, record: SourceRecord) -> None:
        """Record a version; raise SourceVersionExistsError if it already exists."""

    def list_sources(self, subject_id: str) -> list[SourceRecord]:
        """Every version of every source of the subject, with the current ones marked."""

    def record_job(self, job: IngestionJob) -> None:
        """Insert or update an ingestion job."""

    def list_jobs(self) -> list[IngestionJob]:
        """Recent ingestion jobs, newest first."""


class Ingestion(Protocol):
    def start(self) -> IngestionJob:
        """Start indexing the current documents."""

    def get(self, job_id: str) -> IngestionJob:
        """Read a job's latest status."""


class Retriever(Protocol):
    def search(self, query: str, subject_id: str, limit: int) -> list[RetrievedChunk]:
        """Return the best-matching chunks of one subject's material, best first."""


def source_id_for(official_url: str) -> str:
    """A short, stable identifier: the same official page is always the same source."""
    return hashlib.sha256(official_url.encode()).hexdigest()[:12]


def document_metadata(record: SourceRecord) -> dict[str, Any]:
    """The `.metadata.json` the Knowledge Base attaches to every chunk of the document."""
    return {
        "metadataAttributes": {
            "subject_id": record.subject_id,
            "source_id": record.source_id,
            "title": record.title,
            "official_url": record.official_url,
            "version": record.version,
        }
    }


def mark_current(records: Iterable[SourceRecord]) -> list[SourceRecord]:
    """Mark the latest version of each source current; order by title, newest version first."""
    ordered = sorted(records, key=lambda record: record.registered_at, reverse=True)
    ordered.sort(key=lambda record: (record.title.lower(), record.source_id))
    seen: set[str] = set()
    marked = []
    for record in ordered:
        marked.append(replace(record, current=record.source_id not in seen))
        seen.add(record.source_id)
    return marked


class CourseMaterialService:
    """Apply the rules, then use the ports in an order that never records unstored documents."""

    def __init__(
        self,
        subjects: Sequence[str],
        store: DocumentStore,
        registry: SourceRegistry,
        ingestion: Ingestion,
        retriever: Retriever,
        now: Callable[[], str],
    ) -> None:
        self._subjects = frozenset(subjects)
        self._store = store
        self._registry = registry
        self._ingestion = ingestion
        self._retriever = retriever
        self._now = now

    def register_source(self, upload: SourceUpload) -> SourceRecord:
        self._require_subject(upload.subject_id)
        title = _validated_title(upload.title)
        _validate_url(upload.official_url)
        extension = _validated_extension(upload.filename)
        _validate_version(upload.version)
        _validate_content(upload.content)

        source_id = source_id_for(upload.official_url)
        versions = [s for s in self.list_sources(upload.subject_id) if s.source_id == source_id]
        if any(version.version == upload.version for version in versions):
            raise SourceVersionExistsError(source_id, upload.version)
        previous = next((version for version in versions if version.current), None)

        record = SourceRecord(
            subject_id=upload.subject_id,
            source_id=source_id,
            title=title,
            official_url=upload.official_url,
            version=upload.version,
            document_key=f"{upload.subject_id}/{source_id}/document{extension}",
            registered_at=self._now(),
            current=True,
        )
        self._store.put(record, upload.content, previous.document_key if previous else None)
        self._registry.add_version(record)
        return record

    def list_sources(self, subject_id: str) -> list[SourceRecord]:
        self._require_subject(subject_id)
        return self._registry.list_sources(subject_id)

    def start_ingestion(self) -> IngestionJob:
        job = self._ingestion.start()
        self._registry.record_job(job)
        return job

    def list_jobs(self) -> list[IngestionJob]:
        jobs = []
        for job in self._registry.list_jobs():
            if job.status not in TERMINAL_JOB_STATUSES:
                job = self._ingestion.get(job.job_id)
                self._registry.record_job(job)
            jobs.append(job)
        return jobs

    def search(self, subject_id: str, query: str, limit: int) -> list[RetrievedChunk]:
        self._require_subject(subject_id)
        text = query.strip()
        if not text:
            raise CourseMaterialError("The query is required")
        if len(text) > MAX_QUERY_CHARACTERS:
            raise CourseMaterialError(
                f"The query must be at most {MAX_QUERY_CHARACTERS} characters"
            )
        if not 1 <= limit <= MAX_RESULTS:
            raise CourseMaterialError(f"The result limit must be between 1 and {MAX_RESULTS}")
        return self._retriever.search(text, subject_id, limit)

    def _require_subject(self, subject_id: str) -> None:
        if subject_id not in self._subjects:
            raise CourseMaterialError(f"Subject '{subject_id}' is not configured")


def _validated_title(title: str) -> str:
    text = title.strip()
    if not text:
        raise CourseMaterialError("The title is required")
    if len(text) > 200:
        raise CourseMaterialError("The title must be at most 200 characters")
    return text


def _validate_url(url: str) -> None:
    if len(url) > 500:
        raise CourseMaterialError("The official URL must be at most 500 characters")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise CourseMaterialError("The official URL must use https")


def _validated_extension(filename: str) -> str:
    extension = PurePosixPath(filename).suffix.lower()
    if extension not in DOCUMENT_TYPES:
        raise CourseMaterialError(
            "Only Markdown (.md), text (.txt) or PDF (.pdf) files are accepted"
        )
    return extension


def _validate_version(version: str) -> None:
    if not _VERSION.match(version):
        raise CourseMaterialError(
            "The version must be 1 to 40 letters, digits, dots, dashes or underscores"
        )


def _validate_content(content: bytes) -> None:
    if not content:
        raise CourseMaterialError("The document is empty")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise CourseMaterialError("The document is larger than 2 MB")

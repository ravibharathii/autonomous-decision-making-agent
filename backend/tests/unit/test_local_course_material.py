"""Local, offline course material adapters used by --fake, --local and the tests (AC-05)."""

import json
from pathlib import Path

import pytest

from study_planner_api.course_material import SourceRecord, document_metadata
from study_planner_api.local_course_material import (
    LocalDocumentStore,
    LocalIngestion,
    LocalRetriever,
    chunk_words,
    extract_text,
)


def record(
    subject_id: str = "aws-bedrock-agentcore",
    source_id: str = "aaaaaaaaaaaa",
    extension: str = ".md",
    version: str = "1",
    title: str = "Runtime",
) -> SourceRecord:
    return SourceRecord(
        subject_id=subject_id,
        source_id=source_id,
        title=title,
        official_url=f"https://docs.example.com/{source_id}",
        version=version,
        document_key=f"{subject_id}/{source_id}/document{extension}",
        registered_at="2026-11-16T10:00:00Z",
        current=True,
    )


def pdf_with_text(text: str) -> bytes:
    """Build a minimal valid one-page PDF whose page shows `text`."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(output)
    output += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    output += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    output += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(output)


def test_store_writes_the_document_and_its_metadata(tmp_path: Path) -> None:
    store = LocalDocumentStore(tmp_path)
    item = record()

    store.put(item, b"# Runtime", None)

    document = tmp_path / "documents" / item.document_key
    assert document.read_bytes() == b"# Runtime"
    metadata = Path(f"{document}.metadata.json")
    assert json.loads(metadata.read_text()) == document_metadata(item)


def test_store_removes_the_previous_file_when_the_type_changes(tmp_path: Path) -> None:
    store = LocalDocumentStore(tmp_path)
    old, new = record(), record(extension=".txt", version="2")
    store.put(old, b"old", None)

    store.put(new, b"new", old.document_key)

    files = sorted(p.name for p in (tmp_path / "documents").rglob("*") if p.is_file())
    assert files == ["document.txt", "document.txt.metadata.json"]


def test_store_overwrites_in_place_for_the_same_type(tmp_path: Path) -> None:
    store = LocalDocumentStore(tmp_path)
    old, new = record(), record(version="2")
    store.put(old, b"old", None)

    store.put(new, b"new", old.document_key)

    assert (tmp_path / "documents" / new.document_key).read_bytes() == b"new"


def test_text_is_extracted_from_markdown_text_and_pdf() -> None:
    assert extract_text("document.md", b"# Title\nBody") == "# Title\nBody"
    assert extract_text("document.txt", b"caf\xc3\xa9 \xff") == "café �"
    assert "Strands agent loop" in extract_text("document.pdf", pdf_with_text("Strands agent loop"))


def test_chunks_are_overlapping_word_windows() -> None:
    words = [f"w{index}" for index in range(450)]

    chunks = chunk_words(" ".join(words), size=200, overlap=40)

    assert [len(chunk.split()) for chunk in chunks] == [200, 200, 130]
    assert chunks[1].split()[0] == "w160"
    assert chunk_words("   ", size=200, overlap=40) == []


def ingest(tmp_path: Path, *documents: tuple[SourceRecord, bytes]) -> LocalIngestion:
    store = LocalDocumentStore(tmp_path)
    for item, content in documents:
        store.put(item, content, None)
    ingestion = LocalIngestion(tmp_path, now=lambda: "2026-11-16T10:00:00Z")
    return ingestion


def test_ingestion_indexes_current_documents_and_reports_statistics(tmp_path: Path) -> None:
    ingestion = ingest(
        tmp_path,
        (record(), b"AgentCore Runtime hosts agents in managed microVMs."),
        (record(source_id="bbbbbbbbbbbb", extension=".pdf"), b"not a pdf"),
    )

    job = ingestion.start()

    assert job.status == "COMPLETE"
    assert job.statistics == {"documents_scanned": 2, "documents_indexed": 1, "documents_failed": 1}
    assert job.failure_reasons == ("aws-bedrock-agentcore/bbbbbbbbbbbb/document.pdf: unreadable",)
    assert ingestion.get(job.job_id) == job


def test_status_of_an_unknown_local_job_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        LocalIngestion(tmp_path, now=lambda: "t").get("missing")


def test_search_finds_the_most_relevant_chunk_of_the_subject_only(tmp_path: Path) -> None:
    ingest(
        tmp_path,
        (record(), b"AgentCore Runtime hosts agents. Sessions are isolated in microVMs."),
        (
            record(source_id="bbbbbbbbbbbb", title="Gateway"),
            b"AgentCore Gateway turns APIs into MCP tools for agents.",
        ),
        (
            record(subject_id="azure-ai-foundry", source_id="cccccccccccc"),
            b"Foundry Agent Service runtime hosts agents with isolated sessions.",
        ),
    ).start()

    results = LocalRetriever(tmp_path).search(
        "isolated runtime sessions", "aws-bedrock-agentcore", 5
    )

    assert [chunk.source_id for chunk in results] == ["aaaaaaaaaaaa"]
    best = results[0]
    assert best.chunk_id == "aaaaaaaaaaaa-1-000"
    assert best.title == "Runtime"
    assert best.official_url == "https://docs.example.com/aaaaaaaaaaaa"
    assert best.version == "1"
    assert 0 < best.score <= 1
    assert "microVMs" in best.text


def test_search_respects_the_limit_and_orders_best_first(tmp_path: Path) -> None:
    ingest(
        tmp_path,
        (record(), b"tools tools tools for agents"),
        (record(source_id="bbbbbbbbbbbb"), b"tools for agents and more words here"),
    ).start()

    results = LocalRetriever(tmp_path).search("tools", "aws-bedrock-agentcore", 1)

    assert [chunk.source_id for chunk in results] == ["aaaaaaaaaaaa"]


def test_search_sees_only_ingested_material(tmp_path: Path) -> None:
    store = LocalDocumentStore(tmp_path)
    store.put(record(), b"AgentCore Runtime", None)
    retriever = LocalRetriever(tmp_path)

    assert retriever.search("runtime", "aws-bedrock-agentcore", 5) == []
    LocalIngestion(tmp_path, now=lambda: "t").start()
    assert len(retriever.search("runtime", "aws-bedrock-agentcore", 5)) == 1
    assert retriever.search("unrelated words", "aws-bedrock-agentcore", 5) == []

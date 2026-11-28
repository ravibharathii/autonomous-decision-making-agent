"""Course material settings: local vs AWS adapters, and admin vs app credentials (AC-02/05)."""

import re
from pathlib import Path
from typing import Any

import boto3
import pytest

from study_planner_api import course_material_backend
from study_planner_api.aws_course_material import (
    KnowledgeBaseIngestion,
    S3DocumentStore,
)
from study_planner_api.course_material_backend import (
    CourseMaterialConfigurationError,
    course_material_factory,
    utc_now,
)
from study_planner_api.local_course_material import (
    LocalDocumentStore,
    LocalIngestion,
    LocalRetriever,
)
from study_planner_api.source_registry import DynamoDBSourceRegistry
from study_planner_api.tool_gateway import GatewayRetriever, McpToolGateway

AWS_ENV = {
    "COURSE_MATERIAL_BACKEND": "aws",
    "KNOWLEDGE_BASE_ID": "KB12345678",
    "DATA_SOURCE_ID": "DS12345678",
    "DOCUMENTS_BUCKET": "docs",
    "ADMIN_AWS_ACCESS_KEY_ID": "ASIAADMINADMINADMIN1",
    "ADMIN_AWS_SECRET_ACCESS_KEY": "admin-secret",
    "ADMIN_AWS_SESSION_TOKEN": "admin-token",
    "TOOLS_BACKEND": "gateway",
}
TOOLS = McpToolGateway(lambda: None)  # type: ignore[arg-type,return-value]


def test_local_backend_uses_files_and_local_search(tmp_path: Path) -> None:
    service = course_material_factory(
        {"COURSE_MATERIAL_DIR": str(tmp_path)}, make_table=lambda: "table", make_tools=lambda: TOOLS
    )()

    assert isinstance(service._store, LocalDocumentStore)
    assert isinstance(service._ingestion, LocalIngestion)
    assert isinstance(service._retriever, LocalRetriever)
    assert isinstance(service._registry, DynamoDBSourceRegistry)
    assert set(service._subjects) == {"aws-bedrock-agentcore", "azure-ai-foundry"}


def test_aws_backend_uses_admin_credentials_only_for_admin_actions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sessions: list[dict[str, Any]] = []

    class RecordingSession:
        def __init__(self, **kwargs: Any) -> None:
            sessions.append(kwargs)

        def client(self, name: str) -> str:
            return f"admin-{name}"

    monkeypatch.setattr(course_material_backend.boto3, "Session", RecordingSession)

    service = course_material_factory(
        AWS_ENV, make_table=lambda: "table", make_tools=lambda: TOOLS
    )()

    assert sessions == [
        {
            "aws_access_key_id": "ASIAADMINADMINADMIN1",
            "aws_secret_access_key": "admin-secret",
            "aws_session_token": "admin-token",
            "region_name": "us-east-2",
        }
    ]
    assert isinstance(service._store, S3DocumentStore)
    assert service._store._s3 == "admin-s3"
    assert isinstance(service._ingestion, KnowledgeBaseIngestion)
    assert service._ingestion._agent == "admin-bedrock-agent"
    # Search goes through the AgentCore Gateway with the app's credentials (Slice 5a).
    assert isinstance(service._retriever, GatewayRetriever)
    assert service._retriever._tools is TOOLS


def test_aws_course_material_requires_the_tool_gateway() -> None:
    with pytest.raises(CourseMaterialConfigurationError, match="TOOLS_BACKEND=gateway"):
        course_material_factory(
            {**AWS_ENV, "TOOLS_BACKEND": "local"},
            make_table=lambda: "table",
            make_tools=lambda: TOOLS,
        )


def test_aws_backend_lists_every_missing_setting() -> None:
    with pytest.raises(
        CourseMaterialConfigurationError,
        match="needs DATA_SOURCE_ID, ADMIN_AWS_SESSION_TOKEN",
    ):
        course_material_factory(
            {
                k: v
                for k, v in AWS_ENV.items()
                if k not in {"DATA_SOURCE_ID", "ADMIN_AWS_SESSION_TOKEN"}
            },
            make_table=lambda: "table",
            make_tools=lambda: TOOLS,
        )


def test_unknown_backend_stops_startup() -> None:
    with pytest.raises(
        CourseMaterialConfigurationError, match="must be local, aws or gateway; got 's3'"
    ):
        course_material_factory(
            {"COURSE_MATERIAL_BACKEND": "s3"}, make_table=lambda: "table", make_tools=lambda: TOOLS
        )


def test_timestamps_are_utc_with_milliseconds() -> None:
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", utc_now())


def test_the_real_boto3_session_accepts_the_admin_settings() -> None:
    session = boto3.Session(
        aws_access_key_id="a", aws_secret_access_key="b", aws_session_token="c", region_name="r"
    )

    assert session.get_credentials().token == "c"  # type: ignore[union-attr]

"""Choose the course material adapters from the environment (validated at startup).

COURSE_MATERIAL_BACKEND=local (default): files under COURSE_MATERIAL_DIR and local search, $0.
COURSE_MATERIAL_BACKEND=aws: S3 documents and Knowledge Base ingestion with the *admin* role's
credentials (ADMIN_AWS_*); search through the AgentCore Gateway's tool (Slice 5a), signed with
the app's own credentials. The app role itself has no Knowledge Base permission.
"""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import boto3

from study_planner_api.aws_course_material import KnowledgeBaseIngestion, S3DocumentStore
from study_planner_api.course_material import CourseMaterialError, CourseMaterialService
from study_planner_api.curricula import list_curricula
from study_planner_api.local_course_material import (
    LocalDocumentStore,
    LocalIngestion,
    LocalRetriever,
)
from study_planner_api.source_registry import DynamoDBSourceRegistry
from study_planner_api.tool_gateway import GatewayRetriever, McpToolGateway

AWS_SETTINGS = (
    "KNOWLEDGE_BASE_ID",
    "DATA_SOURCE_ID",
    "DOCUMENTS_BUCKET",
    "ADMIN_AWS_ACCESS_KEY_ID",
    "ADMIN_AWS_SECRET_ACCESS_KEY",
    "ADMIN_AWS_SESSION_TOKEN",
)


class CourseMaterialConfigurationError(ValueError):
    """Raised at startup when the course material settings are invalid."""


def utc_now() -> str:
    """Millisecond UTC timestamps, so two uploads in the same second still order correctly."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def course_material_factory(
    env: Mapping[str, str], make_table: Callable[[], Any], make_tools: Callable[[], Any]
) -> Callable[[], CourseMaterialService]:
    """Validate settings now; return a function that connects on first use."""
    backend = env.get("COURSE_MATERIAL_BACKEND", "local").strip()
    subjects = [curriculum.subject_id for curriculum in list_curricula()]

    if backend == "local":
        root = Path(env.get("COURSE_MATERIAL_DIR", ".course-material"))

        def local() -> CourseMaterialService:
            return CourseMaterialService(
                subjects=subjects,
                store=LocalDocumentStore(root),
                registry=DynamoDBSourceRegistry(make_table()),
                ingestion=LocalIngestion(root, now=utc_now),
                retriever=LocalRetriever(root),
                now=utc_now,
            )

        return local

    if backend == "aws":
        missing = [name for name in AWS_SETTINGS if not env.get(name)]
        if missing:
            raise CourseMaterialConfigurationError(
                "COURSE_MATERIAL_BACKEND=aws needs " + ", ".join(missing)
            )
        if env.get("TOOLS_BACKEND", "local").strip() != "gateway":
            raise CourseMaterialConfigurationError(
                "COURSE_MATERIAL_BACKEND=aws needs TOOLS_BACKEND=gateway: course search runs "
                "behind the AgentCore Gateway (Slice 5a)"
            )
        region = env.get("KNOWLEDGE_BASE_REGION", "us-east-2")

        def aws() -> CourseMaterialService:
            admin = boto3.Session(
                aws_access_key_id=env["ADMIN_AWS_ACCESS_KEY_ID"],
                aws_secret_access_key=env["ADMIN_AWS_SECRET_ACCESS_KEY"],
                aws_session_token=env["ADMIN_AWS_SESSION_TOKEN"],
                region_name=region,
            )
            return CourseMaterialService(
                subjects=subjects,
                store=S3DocumentStore(admin.client("s3"), env["DOCUMENTS_BUCKET"]),
                registry=DynamoDBSourceRegistry(make_table()),
                ingestion=KnowledgeBaseIngestion(
                    admin.client("bedrock-agent"), env["KNOWLEDGE_BASE_ID"], env["DATA_SOURCE_ID"]
                ),
                retriever=GatewayRetriever(cast(McpToolGateway, make_tools())),
                now=utc_now,
            )

        return aws

    if backend == "gateway":
        # Slice 7: hosted code (Lambda, AgentCore Runtime) only searches, through the Gateway;
        # uploads and ingestion stay with the local admin app and its separate role.
        if env.get("TOOLS_BACKEND", "local").strip() != "gateway":
            raise CourseMaterialConfigurationError(
                "COURSE_MATERIAL_BACKEND=gateway needs TOOLS_BACKEND=gateway"
            )
        hosted = HostedOnly()

        def gateway() -> CourseMaterialService:
            return CourseMaterialService(
                subjects=subjects,
                store=hosted,
                registry=hosted,
                ingestion=hosted,
                retriever=GatewayRetriever(cast(McpToolGateway, make_tools())),
                now=utc_now,
            )

        return gateway

    raise CourseMaterialConfigurationError(
        f"COURSE_MATERIAL_BACKEND must be local, aws or gateway; got '{backend}'"
    )


class HostedOnly:
    """The admin side of course material, refused in hosted code (Slice 7)."""

    def _refuse(self, *args: Any, **kwargs: Any) -> Any:
        raise CourseMaterialError("Course material is managed from the local admin app")

    put = add_version = list_sources = record_job = list_jobs = start = get = _refuse

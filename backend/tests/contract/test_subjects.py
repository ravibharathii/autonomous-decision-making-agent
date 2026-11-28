"""Contract tests for discovering configured subjects."""

from fastapi.testclient import TestClient


def test_list_subjects_returns_configured_curricula_in_order(client: TestClient) -> None:
    """The UI learns which subjects exist from configuration, never from hard-coded values."""
    response = client.get("/subjects")

    assert response.status_code == 200
    assert response.json() == [
        {"subject_id": "aws-bedrock-agentcore", "display_name": "AWS Bedrock AgentCore"},
        {"subject_id": "azure-ai-foundry", "display_name": "Azure AI Foundry"},
    ]

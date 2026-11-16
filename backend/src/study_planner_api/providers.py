"""Select the plan explainer from configuration: fake, local (Ollama) or cloud (Bedrock)."""

from collections.abc import Mapping

from strands.models.bedrock import BedrockModel
from strands.models.ollama import OllamaModel

from study_planner_api.explainer import PlanExplainer
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.strands_explainer import StrandsPlanExplainer

DEFAULT_MAX_OUTPUT_TOKENS = 4096
PROVIDERS = ("fake", "ollama", "bedrock")


class ProviderConfigurationError(ValueError):
    """Raised at startup when the model provider configuration is unusable."""


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ProviderConfigurationError(f"{name} is required for this MODEL_PROVIDER")
    return value


def build_explainer(env: Mapping[str, str]) -> PlanExplainer:
    """Build the configured explainer, failing fast on unknown or incomplete settings."""
    provider = env.get("MODEL_PROVIDER", "fake").strip()
    if provider == "fake":
        return FakePlanExplainer()
    if provider == "ollama":
        model_id = _required(env, "OLLAMA_MODEL")
        model = OllamaModel(
            env.get("OLLAMA_HOST", "http://localhost:11434"),
            model_id=model_id,
            max_tokens=model_max_tokens(env),
        )
        return StrandsPlanExplainer(model, "ollama", model_id)
    if provider == "bedrock":
        model_id = _required(env, "BEDROCK_MODEL_ID")
        bedrock = BedrockModel(
            region_name=env.get("BEDROCK_REGION", "us-east-2"),
            model_id=model_id,
            max_tokens=model_max_tokens(env),
        )
        return StrandsPlanExplainer(bedrock, "bedrock", model_id)
    raise ProviderConfigurationError(
        f"MODEL_PROVIDER must be one of {', '.join(PROVIDERS)}; got '{provider}'"
    )


def planner_timeout_seconds(env: Mapping[str, str]) -> float:
    """Return the bounded wall-clock time allowed for one explanation."""
    raw = env.get("PLANNER_TIMEOUT_SECONDS", "60")
    try:
        value = float(raw)
    except ValueError:
        value = 0
    if value <= 0:
        raise ProviderConfigurationError("PLANNER_TIMEOUT_SECONDS must be a positive number")
    return value


def model_max_tokens(env: Mapping[str, str]) -> int:
    """Return the per-call output-token cap, which bounds both cost and response length.

    Thinking models count hidden reasoning against this cap, so it needs headroom.
    """
    raw = env.get("MODEL_MAX_TOKENS", str(DEFAULT_MAX_OUTPUT_TOKENS))
    if not raw.isdigit() or int(raw) <= 0:
        raise ProviderConfigurationError("MODEL_MAX_TOKENS must be a positive whole number")
    return int(raw)

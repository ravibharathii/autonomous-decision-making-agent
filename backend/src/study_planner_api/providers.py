"""Select the plan explainer from configuration: fake, local (Ollama) or cloud (Bedrock)."""

import threading
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from strands.models.bedrock import BedrockModel
from strands.models.ollama import OllamaModel

from study_planner_api.explainer import PlanExplainer
from study_planner_api.fake_chooser import FakeActivityChooser
from study_planner_api.fake_drafter import FakeStudyLogDrafter
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.next_activity import ActivityChooser
from study_planner_api.strands_chooser import StrandsActivityChooser
from study_planner_api.strands_drafter import StrandsStudyLogDrafter
from study_planner_api.strands_explainer import StrandsPlanExplainer
from study_planner_api.study_log import StudyLogDrafter

DEFAULT_MAX_OUTPUT_TOKENS = 4096
PROVIDERS = ("fake", "ollama", "bedrock")


class ProviderConfigurationError(ValueError):
    """Raised at startup when the model provider configuration is unusable."""


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ProviderConfigurationError(f"{name} is required for this MODEL_PROVIDER")
    return value


def _strands_model(
    env: Mapping[str, str], provider: str, model_id: str | None = None
) -> tuple[Any, str]:
    """The configured Strands model and its ID, shared by the explainer and the chooser."""
    if provider == "ollama":
        model_id = _required(env, "OLLAMA_MODEL")
        model: Any = OllamaModel(
            env.get("OLLAMA_HOST", "http://localhost:11434"),
            model_id=model_id,
            max_tokens=model_max_tokens(env),
        )
        return model, model_id
    model_id = model_id or _required(env, "BEDROCK_MODEL_ID")
    model = BedrockModel(
        region_name=env.get("BEDROCK_REGION", "us-east-2"),
        model_id=model_id,
        max_tokens=model_max_tokens(env),
    )
    return model, model_id


def _provider(env: Mapping[str, str]) -> str:
    provider = env.get("MODEL_PROVIDER", "fake").strip()
    if provider not in PROVIDERS:
        raise ProviderConfigurationError(
            f"MODEL_PROVIDER must be one of {', '.join(PROVIDERS)}; got '{provider}'"
        )
    return provider


def build_explainer(env: Mapping[str, str]) -> PlanExplainer:
    """Build the configured explainer, failing fast on unknown or incomplete settings."""
    provider = _provider(env)
    if provider == "fake":
        return FakePlanExplainer()
    model, model_id = _strands_model(env, provider)
    return StrandsPlanExplainer(model, provider, model_id)


def build_chooser(env: Mapping[str, str]) -> ActivityChooser:
    """Build the next-activity chooser on the same provider as the explainer (Slice 4b)."""
    provider = _provider(env)
    if provider == "fake":
        return FakeActivityChooser()
    model, model_id = _strands_model(env, provider)
    return StrandsActivityChooser(model, provider, model_id)


def build_drafter(env: Mapping[str, str]) -> StudyLogDrafter:
    """Build the study log drafter on the same provider as the explainer (Slice 5b)."""
    provider = _provider(env)
    if provider == "fake":
        return FakeStudyLogDrafter()
    model, model_id = _strands_model(env, provider)
    return StrandsStudyLogDrafter(model, provider, model_id)


@dataclass(frozen=True)
class ModelAgents:
    """The three agents a plan uses, all on one model (Slice 5c)."""

    explainer: PlanExplainer
    chooser: ActivityChooser
    drafter: StudyLogDrafter


class AgentFactory:
    """One agent set per catalog model on Bedrock; the same set for fake and Ollama, which run
    whatever the learner picked on their own model (and say so in the plan's generation)."""

    def __init__(
        self,
        env: Mapping[str, str],
        explainer: PlanExplainer | None = None,
        chooser: ActivityChooser | None = None,
        drafter: StudyLogDrafter | None = None,
    ) -> None:
        self._env = dict(env)
        self.provider = _provider(env)
        self._overrides = (explainer, chooser, drafter)
        self._shared: ModelAgents | None = None
        if self.provider != "bedrock":
            self._shared = self._build(None)
        else:
            model_max_tokens(env)
        self._cache: dict[str, ModelAgents] = {}
        self._lock = threading.Lock()

    def _build(self, model_id: str | None) -> ModelAgents:
        explainer, chooser, drafter = self._overrides
        if self.provider == "fake":
            return ModelAgents(
                explainer or FakePlanExplainer(),
                chooser or FakeActivityChooser(),
                drafter or FakeStudyLogDrafter(),
            )
        model, built_id = _strands_model(self._env, self.provider, model_id)
        return ModelAgents(
            explainer or StrandsPlanExplainer(model, self.provider, built_id),
            chooser or StrandsActivityChooser(model, self.provider, built_id),
            drafter or StrandsStudyLogDrafter(model, self.provider, built_id),
        )

    def for_model(self, model_id: str) -> ModelAgents:
        if self._shared is not None:
            return self._shared
        with self._lock:
            if model_id not in self._cache:
                self._cache[model_id] = self._build(model_id)
            return self._cache[model_id]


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

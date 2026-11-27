"""Select the plan explainer from configuration: fake, local (Ollama) or cloud (Bedrock)."""

import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import boto3
import botocore.config
from strands.models.bedrock import BedrockModel
from strands.models.ollama import OllamaModel

from study_planner_api.agent_runtime import (
    RuntimeChooser,
    RuntimeClient,
    RuntimeDrafter,
    RuntimeExplainer,
)
from study_planner_api.curriculum_generator import (
    ConverseCurriculumGenerator,
    CurriculumGenerator,
    DeterministicCurriculumGenerator,
    StrandsCurriculumGenerator,
)
from study_planner_api.explainer import PlanExplainer
from study_planner_api.fake_chooser import FakeActivityChooser
from study_planner_api.fake_drafter import FakeStudyLogDrafter
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.focus import (
    ConverseFocusPicker,
    FocusPicker,
    KeywordFocusPicker,
    StrandsFocusPicker,
)
from study_planner_api.model_catalog import UnknownModelError, catalog_model
from study_planner_api.next_activity import ActivityChooser
from study_planner_api.resources import (
    ConverseResourcePicker,
    DeterministicResourcePicker,
    ResourcePicker,
    StrandsResourcePicker,
)
from study_planner_api.strands_chooser import StrandsActivityChooser
from study_planner_api.strands_drafter import StrandsStudyLogDrafter
from study_planner_api.strands_explainer import StrandsPlanExplainer
from study_planner_api.study_log import StudyLogDrafter

DEFAULT_MAX_OUTPUT_TOKENS = 4096
PROVIDERS = ("fake", "ollama", "bedrock")
AGENT_BACKENDS = ("local", "runtime")  # Slice 7: in this process, or in AgentCore Runtime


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
    """The agents a plan uses, all on one model (Slice 5c)."""

    explainer: PlanExplainer
    chooser: ActivityChooser
    drafter: StudyLogDrafter
    focus: FocusPicker = field(default_factory=KeywordFocusPicker)  # Slice 5d
    curriculum: CurriculumGenerator = field(  # Slice 5e
        default_factory=DeterministicCurriculumGenerator
    )
    resources: ResourcePicker = field(default_factory=DeterministicResourcePicker)  # Slice 5f


def _native(model_id: str) -> bool:
    try:
        return catalog_model(model_id).native_structured_output
    except UnknownModelError:
        return False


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
        self._runtime: RuntimeClient | None = None
        backend = env.get("AGENTS_BACKEND", "local").strip() or "local"
        if backend not in AGENT_BACKENDS:
            raise ProviderConfigurationError(
                f"AGENTS_BACKEND must be one of {', '.join(AGENT_BACKENDS)}; got '{backend}'"
            )
        if backend == "runtime" and self.provider == "bedrock":
            arn = _required(env, "AGENT_RUNTIME_ARN")
            region = env.get("BEDROCK_REGION", "us-east-2")
            self._runtime = RuntimeClient(lambda: _agentcore_client(region), arn)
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
        if self._runtime is not None and not any(self._overrides):
            # Slice 7: the Strands agents run in AgentCore Runtime, on the same model.
            explainer = RuntimeExplainer(self._runtime, built_id)
            chooser = RuntimeChooser(self._runtime, built_id)
            drafter = RuntimeDrafter(self._runtime, built_id)
        focus: FocusPicker = KeywordFocusPicker()
        curriculum: CurriculumGenerator = DeterministicCurriculumGenerator()
        resources: ResourcePicker = DeterministicResourcePicker()
        if self.provider == "bedrock":
            region = self._env.get("BEDROCK_REGION", "us-east-2")
            if _native(built_id):
                focus = ConverseFocusPicker(lambda: _runtime_client(region), built_id)
                curriculum = ConverseCurriculumGenerator(lambda: _runtime_client(region), built_id)
                resources = ConverseResourcePicker(lambda: _runtime_client(region), built_id)
            else:
                focus = StrandsFocusPicker(model, self.provider, built_id)
                curriculum = StrandsCurriculumGenerator(model, self.provider, built_id)
                resources = StrandsResourcePicker(model, self.provider, built_id)
        return ModelAgents(
            explainer or StrandsPlanExplainer(model, self.provider, built_id),
            chooser or StrandsActivityChooser(model, self.provider, built_id),
            drafter or StrandsStudyLogDrafter(model, self.provider, built_id),
            focus,
            curriculum,
            resources,
        )

    @property
    def runs_in_process(self) -> bool:
        return self._runtime is None

    def for_model(self, model_id: str) -> ModelAgents:
        if self._shared is not None:
            return self._shared
        with self._lock:
            if model_id not in self._cache:
                self._cache[model_id] = self._build(model_id)
            return self._cache[model_id]


_clients: dict[str, Any] = {}
_clients_lock = threading.Lock()


def _runtime_client(region: str) -> Any:
    """One bedrock-runtime client per region for direct Converse calls (the focus picker)."""
    with _clients_lock:
        if region not in _clients:
            _clients[region] = boto3.client(
                "bedrock-runtime",
                region_name=region,
                config=botocore.config.Config(read_timeout=30, retries={"max_attempts": 2}),
            )
        return _clients[region]


def _agentcore_client(region: str) -> Any:  # pragma: no cover - a real AWS client
    """The AgentCore data-plane client: long enough to wait for an agent's answer."""
    with _clients_lock:
        key = f"agentcore:{region}"
        if key not in _clients:
            _clients[key] = boto3.client(
                "bedrock-agentcore",
                region_name=region,
                config=botocore.config.Config(read_timeout=120, retries={"max_attempts": 1}),
            )
        return _clients[key]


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

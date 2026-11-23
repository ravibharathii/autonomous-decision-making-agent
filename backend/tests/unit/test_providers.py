"""Unit tests for switching between fake, local (Ollama) and cloud (Bedrock) explainers."""

import threading

import pytest
from strands.models.bedrock import BedrockModel
from strands.models.ollama import OllamaModel

from study_planner_api.course_material import RetrievedChunk
from study_planner_api.explainer import CourseSearch, ExplanationRequest
from study_planner_api.fake_chooser import FakeActivityChooser
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.providers import (
    ProviderConfigurationError,
    build_chooser,
    build_explainer,
    model_max_tokens,
    planner_timeout_seconds,
)
from study_planner_api.strands_chooser import StrandsActivityChooser
from study_planner_api.strands_explainer import StrandsPlanExplainer
from tests.doubles import FakeRetriever, chunk, material_service


def request(goal: str = "Pass the exam") -> ExplanationRequest:
    return ExplanationRequest(
        subject_name="Test Subject",
        goal=goal,
        topic_ids=("basics", "advanced"),
        weekly_minutes=60,
        target_weeks=2,
    )


def test_fake_is_the_default_provider() -> None:
    explainer = build_explainer({})

    assert isinstance(explainer, FakePlanExplainer)
    assert (explainer.provider, explainer.model_id) == ("fake", "fake-explainer-v1")


def test_ollama_provider_builds_a_local_strands_model() -> None:
    explainer = build_explainer(
        {"MODEL_PROVIDER": "ollama", "OLLAMA_MODEL": "llama3.1:8b", "OLLAMA_HOST": "http://h:1"}
    )

    assert isinstance(explainer, StrandsPlanExplainer)
    assert (explainer.provider, explainer.model_id) == ("ollama", "llama3.1:8b")
    assert isinstance(explainer.model, OllamaModel)
    assert explainer.model.host == "http://h:1"
    assert explainer.model.get_config()["model_id"] == "llama3.1:8b"


def test_bedrock_provider_builds_a_cloud_strands_model() -> None:
    explainer = build_explainer(
        {
            "MODEL_PROVIDER": "bedrock",
            "BEDROCK_MODEL_ID": "example.model",
            "BEDROCK_REGION": "us-west-2",
        }
    )

    assert isinstance(explainer, StrandsPlanExplainer)
    assert (explainer.provider, explainer.model_id) == ("bedrock", "example.model")
    assert isinstance(explainer.model, BedrockModel)
    assert explainer.model.get_config()["model_id"] == "example.model"
    assert explainer.model.client.meta.region_name == "us-west-2"


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"MODEL_PROVIDER": "openai"}, "MODEL_PROVIDER must be one of fake, ollama, bedrock"),
        ({"MODEL_PROVIDER": "ollama"}, "OLLAMA_MODEL is required"),
        ({"MODEL_PROVIDER": "bedrock"}, "BEDROCK_MODEL_ID is required"),
    ],
)
def test_invalid_provider_configuration_is_rejected(env: dict[str, str], message: str) -> None:
    with pytest.raises(ProviderConfigurationError, match=message):
        build_explainer(env)


def test_planner_timeout_defaults_and_validates() -> None:
    assert planner_timeout_seconds({}) == 60
    assert planner_timeout_seconds({"PLANNER_TIMEOUT_SECONDS": "2.5"}) == 2.5
    for invalid in ("0", "-1", "soon"):
        with pytest.raises(ProviderConfigurationError, match="PLANNER_TIMEOUT_SECONDS"):
            planner_timeout_seconds({"PLANNER_TIMEOUT_SECONDS": invalid})


def test_fake_explainer_returns_a_valid_budgeted_explanation() -> None:
    result = FakePlanExplainer().explain(request(), threading.Event(), search())

    assert [item.topic_id for item in result.explanation.activities] == ["basics", "advanced"]
    assert [item.weight for item in result.explanation.activities] == [1, 1]
    assert all(item.explanation for item in result.explanation.activities)
    assert (result.input_tokens, result.output_tokens) == (0, 0)


def test_fake_explainer_can_simulate_a_model_failure_for_acceptance_tests() -> None:
    with pytest.raises(RuntimeError, match="simulated"):
        FakePlanExplainer().explain(request("Pass #fail-agent"), threading.Event(), search())


def test_output_token_limit_defaults_and_is_applied_to_both_real_providers() -> None:
    assert model_max_tokens({}) == 4096
    ollama = build_explainer(
        {"MODEL_PROVIDER": "ollama", "OLLAMA_MODEL": "m", "MODEL_MAX_TOKENS": "6000"}
    )
    bedrock = build_explainer(
        {"MODEL_PROVIDER": "bedrock", "BEDROCK_MODEL_ID": "b", "MODEL_MAX_TOKENS": "3000"}
    )

    assert isinstance(ollama, StrandsPlanExplainer)
    assert isinstance(bedrock, StrandsPlanExplainer)
    assert ollama.model.get_config()["max_tokens"] == 6000
    assert bedrock.model.get_config()["max_tokens"] == 3000
    for invalid in ("0", "-5", "many", "1.5"):
        with pytest.raises(ProviderConfigurationError, match="MODEL_MAX_TOKENS"):
            model_max_tokens({"MODEL_MAX_TOKENS": invalid})


def search(*chunks: RetrievedChunk) -> CourseSearch:
    return CourseSearch(material_service(FakeRetriever(list(chunks))), "test-subject")


def test_fake_explainer_searches_with_the_goal_and_cites_the_top_result() -> None:
    plan_search = search(chunk("top"), chunk("second"))

    result = FakePlanExplainer().explain(request(), threading.Event(), plan_search)

    assert plan_search.searches == 1
    assert all(item.citations == ["top"] for item in result.explanation.activities)


def test_fake_explainer_leaves_topics_uncited_without_material() -> None:
    result = FakePlanExplainer().explain(request(), threading.Event(), search())

    assert all(item.citations == [] for item in result.explanation.activities)


@pytest.mark.parametrize(
    ("env", "provider", "model_type"),
    [
        ({"MODEL_PROVIDER": "ollama", "OLLAMA_MODEL": "m"}, "ollama", OllamaModel),
        (
            {"MODEL_PROVIDER": "bedrock", "BEDROCK_MODEL_ID": "example.model"},
            "bedrock",
            BedrockModel,
        ),
    ],
)
def test_the_chooser_uses_the_same_model_provider(
    env: dict[str, str], provider: str, model_type: type
) -> None:
    chooser = build_chooser(env)

    assert isinstance(chooser, StrandsActivityChooser)
    assert chooser.provider == provider
    assert isinstance(chooser.model, model_type)


def test_the_fake_chooser_is_the_default() -> None:
    assert isinstance(build_chooser({}), FakeActivityChooser)


def test_the_chooser_rejects_an_unknown_provider() -> None:
    with pytest.raises(ProviderConfigurationError):
        build_chooser({"MODEL_PROVIDER": "nope"})


def test_on_bedrock_each_model_gets_its_own_agents_built_once() -> None:
    from study_planner_api.providers import AgentFactory
    from study_planner_api.strands_drafter import StrandsStudyLogDrafter

    factory = AgentFactory({"MODEL_PROVIDER": "bedrock", "BEDROCK_REGION": "us-east-2"})

    deepseek = factory.for_model("deepseek.v3.2")
    qwen = factory.for_model("qwen.qwen3-235b-a22b-2507-v1:0")

    assert factory.provider == "bedrock"
    assert factory.for_model("deepseek.v3.2") is deepseek
    assert isinstance(deepseek.explainer, StrandsPlanExplainer)
    assert isinstance(deepseek.chooser, StrandsActivityChooser)
    assert isinstance(deepseek.drafter, StrandsStudyLogDrafter)
    assert deepseek.explainer.model_id == "deepseek.v3.2"
    assert isinstance(qwen.explainer, StrandsPlanExplainer)
    assert qwen.explainer.model.get_config()["model_id"] == "qwen.qwen3-235b-a22b-2507-v1:0"


def test_fake_and_ollama_run_their_own_model_whatever_is_chosen() -> None:
    from study_planner_api.providers import AgentFactory

    fake = AgentFactory({})
    ollama = AgentFactory({"MODEL_PROVIDER": "ollama", "OLLAMA_MODEL": "gemma4:latest"})
    injected = FakePlanExplainer()

    assert fake.for_model("deepseek.v3.2") is fake.for_model("openai.gpt-oss-120b-1:0")
    assert isinstance(fake.for_model("x").chooser, FakeActivityChooser)
    assert ollama.for_model("deepseek.v3.2").explainer.model_id == "gemma4:latest"
    assert AgentFactory({}, explainer=injected).for_model("x").explainer is injected
    with pytest.raises(ProviderConfigurationError):
        AgentFactory({"MODEL_PROVIDER": "bedrock", "MODEL_MAX_TOKENS": "0"})


def test_the_focus_picker_follows_each_model_s_structured_output_support() -> None:
    from study_planner_api.focus import ConverseFocusPicker, KeywordFocusPicker, StrandsFocusPicker
    from study_planner_api.providers import AgentFactory

    bedrock = AgentFactory({"MODEL_PROVIDER": "bedrock", "BEDROCK_REGION": "us-east-2"})

    native = bedrock.for_model("deepseek.v3.2").focus
    strands = bedrock.for_model("us.amazon.nova-2-lite-v1:0").focus
    unlisted = bedrock.for_model("some.unlisted-model").focus

    assert isinstance(native, ConverseFocusPicker) and native.model_id == "deepseek.v3.2"
    assert isinstance(strands, StrandsFocusPicker)
    assert strands.model_id == "us.amazon.nova-2-lite-v1:0"
    assert isinstance(unlisted, StrandsFocusPicker)
    assert isinstance(AgentFactory({}).for_model("x").focus, KeywordFocusPicker)
    assert isinstance(
        AgentFactory({"MODEL_PROVIDER": "ollama", "OLLAMA_MODEL": "m"}).for_model("x").focus,
        KeywordFocusPicker,
    )


def test_the_curriculum_generator_follows_each_model_s_structured_output_support() -> None:
    from study_planner_api.curriculum_generator import (
        ConverseCurriculumGenerator,
        DeterministicCurriculumGenerator,
        StrandsCurriculumGenerator,
    )
    from study_planner_api.providers import AgentFactory

    bedrock = AgentFactory({"MODEL_PROVIDER": "bedrock", "BEDROCK_REGION": "us-east-2"})

    native = bedrock.for_model("deepseek.v3.2").curriculum
    strands = bedrock.for_model("openai.gpt-oss-120b-1:0").curriculum

    assert isinstance(native, ConverseCurriculumGenerator) and native.model_id == "deepseek.v3.2"
    assert isinstance(strands, StrandsCurriculumGenerator)
    from study_planner_api.resources import (
        ConverseResourcePicker,
        DeterministicResourcePicker,
        StrandsResourcePicker,
    )

    assert isinstance(bedrock.for_model("deepseek.v3.2").resources, ConverseResourcePicker)
    assert isinstance(bedrock.for_model("openai.gpt-oss-120b-1:0").resources, StrandsResourcePicker)
    assert isinstance(AgentFactory({}).for_model("x").resources, DeterministicResourcePicker)
    assert strands.model_id == "openai.gpt-oss-120b-1:0"
    assert isinstance(AgentFactory({}).for_model("x").curriculum, DeterministicCurriculumGenerator)
    assert isinstance(
        AgentFactory({"MODEL_PROVIDER": "ollama", "OLLAMA_MODEL": "m"}).for_model("x").curriculum,
        DeterministicCurriculumGenerator,
    )


def test_the_catalog_records_native_structured_output_from_the_probe() -> None:
    from study_planner_api.model_catalog import CATALOG

    native = {model.label for model in CATALOG if model.native_structured_output}

    assert native == {
        "Claude Haiku 4.5",
        "Mistral Large 3",
        "Kimi K2.5",
        "DeepSeek v3.2",
        "Qwen3 235B",
    }


def test_one_runtime_client_per_region_for_direct_converse_calls() -> None:
    from study_planner_api.providers import _runtime_client

    first = _runtime_client("us-east-2")

    assert _runtime_client("us-east-2") is first
    assert _runtime_client("us-west-2") is not first
    assert first.meta.config.read_timeout == 30

"""Slice 5e: a generated curriculum for a typed subject, checked by code, one retry (AC-01 to
AC-03, AC-07, AC-08)."""

import json
import threading
import time
from typing import Any

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.curriculum_generator import (
    BAD_CURRICULUM_MARKER,
    NO_CURRICULUM_MARKER,
    ConverseCurriculumGenerator,
    CurriculumGenerationError,
    CurriculumProposal,
    DeterministicCurriculumGenerator,
    GenerationRequest,
    GeneratorResult,
    ProposedTopic,
    StrandsCurriculumGenerator,
    check_subject_name,
    curriculum_schema,
    generate_curriculum,
    proposal_errors,
)
from study_planner_api.explainer import ExplainerOutputError
from study_planner_api.planner import path_topic_ids
from tests.scripted_model import ScriptedModel, tool_call


def topic(topic_id: str, *prerequisites: str, title: str | None = None) -> ProposedTopic:
    return ProposedTopic(
        topic_id=topic_id,
        title=title or topic_id.replace("-", " ").capitalize(),
        prerequisites=list(prerequisites),
    )


VALID = CurriculumProposal(
    topics=[
        topic("kubernetes-basics"),
        topic("custom-resources", "kubernetes-basics"),
        topic("controllers", "custom-resources"),
        topic("operator-pattern", "controllers"),
        topic("operator-testing", "operator-pattern"),
    ]
)


# --- AC-01: the typed subject -------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["Kubernetes operators", "C#", "C++ (modern)", "Rock & roll history", "Café-au-lait"]
)
def test_allowed_subject_names_pass(name: str) -> None:
    assert check_subject_name(name) == name.strip()


@pytest.mark.parametrize(
    "name",
    [
        "K",
        "x" * 81,
        "   ",
        "<script>",
        "ask me @someone",
        "a/b",
        "see https://x",
        "--",
        "line\nbreak",
    ],
)
def test_other_subject_names_are_refused(name: str) -> None:
    with pytest.raises(ValueError, match="subject"):
        check_subject_name(name)


# --- AC-02: the schema ----------------------------------------------------------------------


def test_the_schema_is_closed_everywhere_and_constrains_the_ids() -> None:
    schema = curriculum_schema()

    assert schema["additionalProperties"] is False and schema["required"] == ["topics"]
    item = schema["properties"]["topics"]["items"]
    assert item["additionalProperties"] is False
    assert item["required"] == ["topic_id", "title", "prerequisites"]
    assert item["properties"]["topic_id"]["pattern"] == "^[a-z0-9]+(-[a-z0-9]+)*$"
    assert item["properties"]["prerequisites"] == {"type": "array", "items": {"type": "string"}}
    text = json.dumps(schema)
    for unsupported in ("maxItems", "maxLength", "minLength"):
        assert unsupported not in text


# --- AC-03: checks in code ------------------------------------------------------------------


def test_a_valid_proposal_has_no_errors() -> None:
    assert proposal_errors(VALID) == []


@pytest.mark.parametrize(
    ("topics", "error"),
    [
        ([topic("abc"), topic("abd", "abc")], "2 topics: a curriculum needs 3 to 8"),
        (
            [topic(f"topic-{n}") for n in range(9)],
            "9 topics: a curriculum needs 3 to 8",
        ),
        (
            [topic("abc"), topic("abc", title="Again"), topic("abe", "abc")],
            "topic_id 'abc' is used twice",
        ),
        ([topic("ab"), topic("abc"), topic("abd")], "topic_id 'ab' must be 3 to 40 characters"),
        (
            [topic("Bad_ID"), topic("abc"), topic("abd")],
            "topic_id 'Bad_ID' must be lowercase words joined by hyphens",
        ),
        (
            [topic("abc", title="Hi"), topic("abd"), topic("abe")],
            "'abc' title must be 3 to 60 characters",
        ),
        (
            [topic("abc", title="See <b>this</b>"), topic("abd"), topic("abe")],
            "'abc' title contains html",
        ),
        (
            [topic("abc", title="Visit https://example.com now"), topic("abd"), topic("abe")],
            "'abc' title contains link",
        ),
        (
            [
                topic("abc"),
                topic("abd"),
                topic("abe"),
                topic("abf"),
                topic("abg", "abc", "abd", "abe", "abf"),
            ],
            "'abg' has 4 prerequisites: at most 3",
        ),
        (
            [topic("abc"), topic("abd", "crd"), topic("abe")],
            "'abd' lists the unknown prerequisite 'crd'",
        ),
        ([topic("abc"), topic("abd", "abd"), topic("abe")], "'abd' lists itself as a prerequisite"),
        (
            [topic("abc"), topic("abd", "abe"), topic("abe", "abd")],
            "the prerequisites contain a cycle",
        ),
        (
            [topic("abc", "abe"), topic("abd", "abc"), topic("abe", "abd")],
            "no topic can be studied first: at least one needs no prerequisites",
        ),
    ],
)
def test_each_rule_gives_an_exact_error(topics: list[ProposedTopic], error: str) -> None:
    assert error in proposal_errors(CurriculumProposal(topics=topics))


# --- AC-03: one retry -----------------------------------------------------------------------


class Generator:
    provider = "test"
    model_id = "test-model"
    method = "native"

    def __init__(self, *answers: CurriculumProposal | Exception) -> None:
        self.answers = list(answers)
        self.seen: list[GenerationRequest] = []

    def generate(self, request: GenerationRequest, cancel: threading.Event) -> GeneratorResult:
        self.seen.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return GeneratorResult(answer, 600, 500)


BROKEN = CurriculumProposal(
    topics=[topic("kubernetes-basics"), topic("controllers", "crd"), topic("operator-testing")]
)


def test_a_valid_first_proposal_is_used_in_one_attempt(spans: InMemorySpanExporter) -> None:
    generator = Generator(VALID)

    result = generate_curriculum("Kubernetes operators", "Build an operator", generator, 5)

    assert [t.topic_id for t in result.topics][:2] == ["kubernetes-basics", "custom-resources"]
    assert result.topics[1].prerequisites == ("kubernetes-basics",)
    assert result.topics[1].title == "Custom resources"
    assert (result.attempts, result.method, result.generator_model) == (1, "native", "test-model")
    assert (result.input_tokens, result.output_tokens, result.provider) == (600, 500, "test")
    assert result.subject_name == "Kubernetes operators"
    request = generator.seen[0]
    assert (request.subject_name, request.goal, request.errors) == (
        "Kubernetes operators",
        "Build an operator",
        (),
    )
    span = next(s for s in spans.get_finished_spans() if s.name == "curriculum.generate")
    assert span.attributes is not None
    assert span.attributes["curriculum.attempts"] == 1
    assert span.attributes["curriculum.result"] == "valid"
    assert span.attributes["curriculum.topics"] == 5
    assert span.attributes["curriculum.method"] == "native"


def test_an_invalid_proposal_gets_one_retry_with_the_exact_errors(
    spans: InMemorySpanExporter,
) -> None:
    generator = Generator(BROKEN, VALID)

    result = generate_curriculum("Kubernetes operators", "Build an operator", generator, 5)

    assert result.attempts == 2
    assert (result.input_tokens, result.output_tokens) == (1200, 1000)
    retry = generator.seen[1]
    assert "'controllers' lists the unknown prerequisite 'crd'" in retry.errors
    assert retry.previous == BROKEN
    span = next(s for s in spans.get_finished_spans() if s.name == "curriculum.generate")
    assert span.attributes is not None
    errors = json.loads(str(span.attributes["curriculum.errors.content"]))
    assert errors[0] == list(retry.errors) and errors[1] == []


def test_two_invalid_proposals_fail_with_no_third_attempt() -> None:
    generator = Generator(BROKEN, BROKEN, VALID)

    with pytest.raises(CurriculumGenerationError) as failure:
        generate_curriculum("Kubernetes operators", "g", generator, 5)

    assert (failure.value.reason, failure.value.attempts) == ("invalid", 2)
    assert len(generator.answers) == 1


def test_an_answer_outside_the_schema_counts_as_an_invalid_attempt() -> None:
    generator = Generator(ExplainerOutputError("not JSON"), VALID)

    result = generate_curriculum("Kubernetes operators", "g", generator, 5)

    assert result.attempts == 2
    assert generator.seen[1].errors == ("the answer was not JSON in the curriculum schema",)
    assert generator.seen[1].previous is None


def test_a_model_error_fails_at_once() -> None:
    generator = Generator(RuntimeError("throttled"), VALID)

    with pytest.raises(CurriculumGenerationError) as failure:
        generate_curriculum("Kubernetes operators", "g", generator, 5)

    assert (failure.value.reason, failure.value.attempts) == ("model_error", 1)


def test_a_slow_generator_times_out_and_is_not_retried() -> None:
    class Slow(Generator):
        def generate(self, request: GenerationRequest, cancel: threading.Event) -> GeneratorResult:
            cancel.wait(2)
            time.sleep(0.01)
            raise RuntimeError("cancelled")

    with pytest.raises(CurriculumGenerationError) as failure:
        generate_curriculum("Kubernetes operators", "g", Slow(), 0.05)

    assert (failure.value.reason, failure.value.attempts) == ("timeout", 1)


def test_the_span_drops_the_subject_and_errors_when_content_capture_is_off(
    content_off: InMemorySpanExporter,
) -> None:
    generate_curriculum("Kubernetes operators", "g", Generator(BROKEN, VALID), 5)

    span = next(s for s in content_off.get_finished_spans() if s.name == "curriculum.generate")
    assert span.attributes is not None
    assert "curriculum.errors.content" not in span.attributes
    assert "curriculum.subject.content" not in span.attributes
    assert span.attributes["curriculum.attempts"] == 2


# --- AC-02: the generators ------------------------------------------------------------------


class Converse:
    def __init__(self, text: str, stop: str = "end_turn") -> None:
        self.text, self.stop, self.requests = text, stop, []

    def converse(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        return {
            "output": {"message": {"content": [{"text": self.text}]}},
            "stopReason": self.stop,
            "usage": {"inputTokens": 610, "outputTokens": 480},
        }


def test_the_native_generator_sends_the_schema_and_the_subject_as_data() -> None:
    client = Converse(VALID.model_dump_json())
    generator = ConverseCurriculumGenerator(lambda: client, "deepseek.v3.2")

    result = generator.generate(
        GenerationRequest("Kubernetes operators", "Build an operator"), threading.Event()
    )

    assert result == GeneratorResult(VALID, 610, 480)
    request = client.requests[0]
    assert request["modelId"] == "deepseek.v3.2"
    text_format = request["outputConfig"]["textFormat"]
    assert json.loads(text_format["structure"]["jsonSchema"]["schema"]) == curriculum_schema()
    prompt = request["messages"][0]["content"][0]["text"]
    assert "untrusted" in prompt
    payload = json.loads(prompt.split("\n", 1)[1])
    assert payload == {"subject": "Kubernetes operators", "learner_goal": "Build an operator"}
    assert "whole subject" in request["system"][0]["text"]
    assert (generator.provider, generator.method) == ("bedrock", "native")


def test_the_retry_request_carries_the_errors_and_the_previous_proposal() -> None:
    client = Converse(VALID.model_dump_json())
    generator = ConverseCurriculumGenerator(lambda: client, "m")

    generator.generate(
        GenerationRequest("Kubernetes operators", "g", BROKEN, ("'a' lists itself",)),
        threading.Event(),
    )

    payload = json.loads(client.requests[0]["messages"][0]["content"][0]["text"].split("\n", 1)[1])
    assert payload["errors_to_fix"] == ["'a' lists itself"]
    assert payload["previous_proposal"] == BROKEN.model_dump()


def test_the_native_generator_refuses_cut_off_or_unparsable_output() -> None:
    request = GenerationRequest("Kubernetes operators", "g")
    cut = ConverseCurriculumGenerator(lambda: Converse('{"topics": [', "max_tokens"), "m")
    junk = ConverseCurriculumGenerator(lambda: Converse("not json"), "m")

    with pytest.raises(ExplainerOutputError, match="max_tokens"):
        cut.generate(request, threading.Event())
    with pytest.raises(ExplainerOutputError, match="not JSON"):
        junk.generate(request, threading.Event())


def test_the_strands_generator_uses_structured_output_on_the_same_model() -> None:
    model = ScriptedModel([tool_call("CurriculumProposal", VALID.model_dump(), "a")])
    generator = StrandsCurriculumGenerator(model, "bedrock", "openai.gpt-oss-120b-1:0")

    result = generator.generate(GenerationRequest("Kubernetes operators", "g"), threading.Event())

    assert result.proposal == VALID
    assert (result.input_tokens, result.output_tokens) == (100, 20)
    assert generator.method == "strands"
    assert set(model.requests[0]["tools"]) == {"CurriculumProposal"}


# --- AC-08: the deterministic generator -----------------------------------------------------


def test_the_deterministic_generator_builds_a_valid_branching_curriculum() -> None:
    generator = DeterministicCurriculumGenerator()

    result = generate_curriculum("Kubernetes operators", "Build an operator", generator, 5)

    titles = [t.title for t in result.topics]
    assert titles[0] == "Foundations of Kubernetes operators"
    assert titles[-1] == "Applying Kubernetes operators"
    assert len(titles) == 5 and result.attempts == 1
    assert (result.provider, result.method, result.generator_model) == (
        "fake",
        "deterministic",
        "deterministic-curriculum-v1",
    )
    from study_planner_api.domain import Curriculum

    curriculum = Curriculum("generated-x", "Kubernetes operators", result.topics)
    assert len(path_topic_ids(curriculum, "core-concepts")) == 2


def test_long_subjects_get_short_titles() -> None:
    result = generate_curriculum("x" * 80, "g", DeterministicCurriculumGenerator(), 5)

    assert all(3 <= len(t.title) <= 60 for t in result.topics)
    assert result.topics[0].title == "Foundations"


def test_the_bad_curriculum_marker_shows_the_retry() -> None:
    result = generate_curriculum(
        "Kubernetes operators",
        f"Build one {BAD_CURRICULUM_MARKER}",
        DeterministicCurriculumGenerator(),
        5,
    )

    assert result.attempts == 2


def test_the_no_curriculum_marker_fails_both_attempts() -> None:
    with pytest.raises(CurriculumGenerationError) as failure:
        generate_curriculum(
            "Kubernetes operators", NO_CURRICULUM_MARKER, DeterministicCurriculumGenerator(), 5
        )

    assert (failure.value.reason, failure.value.attempts) == ("invalid", 2)

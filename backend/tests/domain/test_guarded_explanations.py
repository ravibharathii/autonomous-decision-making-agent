"""Slice 6b: explanations are checked before they are stored or shown; grounding is scored in
shadow against the cited passages (AC-03, D4)."""

from typing import Any

from study_planner_api.explainer import ActivityExplanation, PlanExplanation, explain_plan
from study_planner_api.guardrail import Assessment, Guard
from tests.domain.test_agentic_explainer import CURRICULUM, SearchingExplainer, baseline
from tests.doubles import FakeRetriever, chunk, material_service


class Checker:
    """Answers per explanation text; records what it was asked."""

    def __init__(self, answers: dict[str, Assessment]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str, str | None, str | None]] = []

    def assess(
        self, source: str, text: str, grounding_source: str | None = None, query: str | None = None
    ) -> Assessment:
        self.calls.append((source, text, grounding_source, query))
        return self.answers.get(text, Assessment(grounding=0.8, relevance=0.9, text_units=1))


def explained(checker: Checker, mode: str = "enforce") -> Any:
    answer = PlanExplanation(
        activities=[
            ActivityExplanation(
                topic_id="basics", explanation="Basics first.", weight=1, citations=["c1", "c2"]
            ),
            ActivityExplanation(topic_id="advanced", explanation="Then advanced.", weight=1),
        ]
    )
    material = material_service(FakeRetriever([chunk("c1"), chunk("c2", "Gateway")]))
    return explain_plan(
        baseline(),
        CURRICULUM,
        SearchingExplainer(answer),
        timeout_seconds=1,
        material=material,
        guard=Guard(checker, mode),
    )


def test_each_explanation_is_checked_with_its_cited_passages_and_the_goal() -> None:
    checker = Checker({})

    plan = explained(checker)

    assert plan.generation.source == "agent"
    assert sorted(checker.calls) == [
        ("OUTPUT", "Basics first.", "Text of c1.\n\nText of c2.", "Pass the exam"),
        ("OUTPUT", "Then advanced.", None, None),  # no passages: nothing to ground against
    ]


def test_a_blocked_explanation_turns_the_plan_into_the_labelled_baseline() -> None:
    plan = explained(Checker({"Then advanced.": Assessment(blocked=True, categories=("hate",))}))

    assert plan.generation.source == "baseline"
    assert plan.generation.fallback_reason == "guardrail_blocked"
    assert all(activity.explanation is None for activity in plan.activities)
    assert plan.generation.input_tokens == 30  # the model's work is still counted


def test_a_masked_explanation_is_kept_masked() -> None:
    masked = Assessment(masked_text="Basics, mail {EMAIL}.", categories=("email",))

    plan = explained(Checker({"Basics first.": masked}))

    assert plan.activities[0].explanation == "Basics, mail {EMAIL}."
    assert plan.activities[1].explanation == "Then advanced."


def test_detect_mode_keeps_the_agent_answer() -> None:
    plan = explained(Checker({"Basics first.": Assessment(blocked=True)}), mode="detect")

    assert plan.generation.source == "agent"
    assert plan.activities[0].explanation == "Basics first."


def test_a_fallback_plan_is_never_checked() -> None:
    checker = Checker({})
    material = material_service(FakeRetriever([chunk("c1")]))

    explain_plan(
        baseline(),
        CURRICULUM,
        SearchingExplainer(RuntimeError("down")),
        timeout_seconds=1,
        material=material,
        guard=Guard(checker, "enforce"),
    )

    assert checker.calls == []

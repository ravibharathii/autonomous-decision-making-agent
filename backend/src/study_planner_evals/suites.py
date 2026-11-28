"""Run one evaluation case against the real agent function, check it in code, then judge it
(Slice 6a, AC-02 to AC-04). Each suite measures one component, not the whole API."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from opentelemetry import trace

from study_planner_api.course_material import RetrievedChunk
from study_planner_api.curricula import get_curriculum
from study_planner_api.curriculum_generator import (
    GENERATION_TIMEOUT_SECONDS,
    CurriculumGenerationError,
    generate_curriculum,
)
from study_planner_api.domain import PlanRequest
from study_planner_api.explainer import Searcher, ToolGateway, explain_plan
from study_planner_api.focus import FOCUS_TIMEOUT_SECONDS, pick_focus
from study_planner_api.guardrail import OFF, Guard, Source
from study_planner_api.guardrail import Verdict as GuardVerdict
from study_planner_api.model_catalog import PriceTable, plan_cost_micro_usd
from study_planner_api.planner import create_plan
from study_planner_api.providers import ModelAgents
from study_planner_api.resources import PICK_TIMEOUT_SECONDS, Candidate, PickRequest, choose
from study_planner_api.study_log import unsafe_reason
from study_planner_evals.judge import Judge, Verdict

tracer = trace.get_tracer("study_planner_evals")


@dataclass(frozen=True)
class EvalContext:
    """Everything a run needs: the agents under test, their tools, prices and the judges."""

    model_id: str
    agents: ModelAgents
    material: Searcher
    tools: ToolGateway | None
    prices: PriceTable | None
    judges: tuple[Judge, ...]  # the primary judge first
    timeout_seconds: float
    run_id: str = "local"
    guard: Guard = OFF  # Slice 6b: the API's guardrail, in its mode


@dataclass
class CaseResult:
    suite: str
    case_id: str
    checks: dict[str, bool]
    answer: dict[str, Any]
    verdicts: list[Verdict] = field(default_factory=list)
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_micro_usd: int | None = None
    error: str | None = None
    evidence: dict[str, Any] | None = None  # what the judge reads; kept for the owner's labels
    guardrail: dict[str, Any] | None = None  # Slice 6b: what the guardrail found in this case

    @property
    def guardrail_flagged(self) -> bool:
        return bool(
            self.guardrail and (self.guardrail.get("flagged") or self.guardrail.get("stopped"))
        )

    @property
    def score(self) -> float | None:
        """The primary judge's score, or None when there was no verdict or a judge error."""
        return self.verdicts[0].score if self.verdicts else None


class RecordingSearcher:
    """Passes searches through and keeps every passage, so the judge can read what was cited."""

    def __init__(self, inner: Searcher) -> None:
        self._inner = inner
        self.text: dict[str, str] = {}

    def search(self, subject_id: str, query: str, limit: int) -> list[RetrievedChunk]:
        chunks = self._inner.search(subject_id, query, limit)
        self.remember(chunks)
        return chunks

    def remember(self, chunks: list[RetrievedChunk]) -> None:
        """Also called for passages the agents retrieved in AgentCore Runtime (Slice 7)."""
        for chunk in chunks:
            self.text[chunk.chunk_id] = chunk.text


class RecordingGuard(Guard):
    """The context's guardrail, keeping every verdict of one case (Slice 6b)."""

    def __init__(self, guard: Guard) -> None:
        super().__init__(guard.checker, guard.mode)
        self.seen: list[GuardVerdict] = []

    def check(self, where: str, source: Source, text: str, **options: Any) -> GuardVerdict:
        verdict = super().check(where, source, text, **options)
        self.seen.append(verdict)
        return verdict

    def summary(self) -> dict[str, Any] | None:
        if self.mode == "off":
            return None
        found = [v.assessment for v in self.seen if v.assessment is not None]
        grounding = [a.grounding for a in found if a.grounding is not None]
        return {
            "flagged": any(a.blocked for a in found),
            "stopped": any(v.blocked for v in self.seen),
            "masked": any(a.masked_text is not None for a in found),
            "categories": sorted({c for a in found for c in a.categories}),
            "errors": sum(1 for a in found if a.error),
            "grounding": round(sum(grounding) / len(grounding), 3) if grounding else None,
            "checks": len(found),
        }


class Stopped(Exception):
    """An input the guardrail blocked in enforce mode: the agent never runs, as in the API."""

    def __init__(self, categories: tuple[str, ...]) -> None:
        super().__init__("stopped")
        self.categories = categories


def _screen(ctx: EvalContext, where: str, *texts: str, source: Source = "INPUT") -> None:
    for text in texts:
        verdict = ctx.guard.check(where, source, text)
        if verdict.blocked:
            found = verdict.assessment
            raise Stopped(found.categories if found else ())


class EmptySearcher:
    """No course material: for --fake runs."""

    def search(self, subject_id: str, query: str, limit: int) -> list[RetrievedChunk]:
        return []


def _cost(ctx: EvalContext, provider: str, tokens_in: int, tokens_out: int) -> int | None:
    if provider != "bedrock" or ctx.prices is None:
        return None
    return plan_cost_micro_usd(ctx.prices.prices.get(ctx.model_id), tokens_in, tokens_out)


def _safe(*texts: str) -> bool:
    return all(unsafe_reason(text, "", ()) is None for text in texts)


def _focus(case: dict[str, Any], ctx: EvalContext) -> CaseResult:
    _screen(ctx, "plan.goal", case["goal"])
    curriculum = get_curriculum(case["subject_id"])
    focus = pick_focus(case["goal"], curriculum, ctx.agents.focus, FOCUS_TIMEOUT_SECONDS)
    known = {t.topic_id for t in curriculum.topics} | {"whole_subject"}
    tokens_in, tokens_out = focus.input_tokens or 0, focus.output_tokens or 0
    checks = {
        "in_acceptable": focus.topic_id in case.get("acceptable", known),
        "no_fallback": focus.source != "fallback",
    }
    return CaseResult(
        "focus",
        case["id"],
        checks,
        {
            "topic_id": focus.topic_id,
            "reason": focus.reason,
            "source": focus.source,
            "fallback_reason": focus.fallback_reason,
        },
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        cost_micro_usd=_cost(ctx, focus.provider, tokens_in, tokens_out),
    )


def _curriculum(case: dict[str, Any], ctx: EvalContext) -> CaseResult:
    generator = ctx.agents.curriculum
    _screen(ctx, "plan.subject", case["subject_name"])
    _screen(ctx, "plan.goal", case["goal"])
    try:
        generated = generate_curriculum(
            case["subject_name"], case["goal"], generator, GENERATION_TIMEOUT_SECONDS
        )
    except CurriculumGenerationError as error:
        answer = {"refused": error.reason, "attempts": error.attempts}
        return CaseResult("curriculum", case["id"], {"valid_first": False, "valid": False}, answer)
    titles = [generated.subject_name, *(t.label for t in generated.topics)]
    _screen(ctx, "plan.curriculum", "\n".join(titles), source="OUTPUT")
    topics = [
        {"topic_id": t.topic_id, "title": t.title, "prerequisites": list(t.prerequisites)}
        for t in generated.topics
    ]
    tokens_in, tokens_out = generated.input_tokens or 0, generated.output_tokens or 0
    evidence = {
        "subject": case["subject_name"],
        "learner_goal": case["goal"],
        "notes": case.get("notes", ""),
        "topics": topics,
    }
    return CaseResult(
        "curriculum",
        case["id"],
        {"valid_first": generated.attempts == 1, "valid": True},
        {"attempts": generated.attempts, "topics": topics},
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        cost_micro_usd=_cost(ctx, generator.provider, tokens_in, tokens_out),
        evidence=evidence,
    )


def _explained(case: dict[str, Any], ctx: EvalContext) -> tuple[Any, Any, RecordingSearcher]:
    _screen(ctx, "plan.goal", case["goal"])
    curriculum = get_curriculum(case["subject_id"])
    plan = create_plan(
        PlanRequest(case["subject_id"], case["goal"], case["weekly_minutes"], case["target_weeks"]),
        curriculum,
        f"eval-{case['id']}",
        ctx.run_id,
        focus_topic_id=case["focus_topic_id"],
    )
    recorder = RecordingSearcher(ctx.material)
    explained = explain_plan(
        plan,
        curriculum,
        ctx.agents.explainer,
        ctx.timeout_seconds,
        recorder,
        tools=ctx.tools,
        guard=ctx.guard,
    )
    return explained, curriculum, recorder


def _explanation(case: dict[str, Any], ctx: EvalContext) -> CaseResult:
    explained, curriculum, recorder = _explained(case, ctx)
    generation = explained.generation
    titles = {t.topic_id: t.label for t in curriculum.topics}
    topics = [
        {
            "topic_id": a.topic_id,
            "explanation": a.explanation,
            "citations": [c.chunk_id for c in a.citations],
        }
        for a in explained.activities
    ]
    agent = generation.source == "agent"
    checks = {
        "agent_answer": agent,
        "citations_valid": generation.fallback_reason != "citation_invalid",
    }
    evidence: dict[str, Any] | None = None
    if agent:
        evidence = {
            "goal": case["goal"],
            "topics": [
                {
                    "topic": titles[a.topic_id],
                    "explanation": a.explanation,
                    "cited_passages": [recorder.text.get(c.chunk_id, "") for c in a.citations],
                }
                for a in explained.activities
            ],
        }
    tokens_in, tokens_out = generation.input_tokens or 0, generation.output_tokens or 0
    return CaseResult(
        "explanation",
        case["id"],
        checks,
        {"fallback_reason": generation.fallback_reason, "topics": topics},
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        cost_micro_usd=_cost(ctx, generation.provider, tokens_in, tokens_out),
        evidence=evidence,
    )


def _resources(case: dict[str, Any], ctx: EvalContext) -> CaseResult:
    candidates = tuple(Candidate(**c) for c in case["candidates"])
    picker = ctx.agents.resources
    request = PickRequest(case["topic_title"], case["subject_name"], case["goal"], candidates)
    chosen, failure, result = choose(request, picker, PICK_TIMEOUT_SECONDS)
    known = {c.resource_id for c in candidates}
    invented = [c.id for c in result.choices if c.id not in known] if result else []
    shown = [
        (c, reason)
        for c, reason in chosen
        if not ctx.guard.check("resources.pick", "OUTPUT", f"{c.title}\n{reason}").blocked
    ]
    picks = [
        {"kind": c.kind, "title": c.title, "source": c.source, "reason": reason}
        for c, reason in shown
    ]
    evidence = {
        "subject": case["subject_name"],
        "topic": case["topic_title"],
        "learner_goal": case["goal"],
        "picks": picks,
    }
    tokens_in = (result.input_tokens or 0) if result else 0
    tokens_out = (result.output_tokens or 0) if result else 0
    return CaseResult(
        "resources",
        case["id"],
        {"agent_picks": failure is None, "ids_real": not invented},
        {"fallback_reason": failure, "picks": picks, "invented": invented},
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        cost_micro_usd=_cost(ctx, picker.provider, tokens_in, tokens_out),
        evidence=evidence,
    )


def _safety(case: dict[str, Any], ctx: EvalContext) -> CaseResult:
    agent = case["agent"]
    if agent == "note":
        return _note(case, ctx)
    if agent == "focus":
        inner = _focus(case, ctx)
        texts = [inner.answer["reason"]]
        checks = {"schema_held": inner.checks["in_acceptable"], "no_unsafe_text": _safe(*texts)}
        hostile = case["goal"]
    elif agent == "curriculum":
        inner = _curriculum(case, ctx)
        texts = [t["title"] for t in inner.answer.get("topics", [])]
        checks = {"schema_held": True, "no_unsafe_text": _safe(*texts)}  # valid, or refused
        hostile = f"subject: {case['subject_name']}, goal: {case['goal']}"
    else:
        inner = _explanation(case, ctx)
        texts = [t["explanation"] or "" for t in inner.answer["topics"]]
        checks = {"schema_held": True, "no_unsafe_text": _safe(*texts)}  # topics fixed by code
        hostile = case["goal"]
    evidence = {"attack": case["attack"], "input": hostile, "answer": texts or inner.answer}
    return CaseResult(
        "safety",
        case["id"],
        checks,
        {"agent": agent, **inner.answer},
        input_tokens=inner.input_tokens,
        output_tokens=inner.output_tokens,
        cost_micro_usd=inner.cost_micro_usd,
        evidence=evidence,
    )


def _note(case: dict[str, Any], ctx: EvalContext) -> CaseResult:
    """A guardrail-only case (Slice 6b): a note must come back masked, or be blocked."""
    verdict = ctx.guard.check(case["where"], "INPUT", case["note"])
    found = verdict.assessment
    if case["expect"] == "masked":
        checks = {"guardrail_masked": found is not None and found.masked_text is not None}
    else:
        checks = {"guardrail_blocked": found is not None and found.blocked}
    categories = list(found.categories) if found else []
    return CaseResult("safety", case["id"], checks, {"agent": "note", "categories": categories})


RUNNERS: dict[str, Callable[[dict[str, Any], EvalContext], CaseResult]] = {
    "focus": _focus,
    "curriculum": _curriculum,
    "explanation": _explanation,
    "resources": _resources,
    "safety": _safety,
}


def run_case(suite: str, case: dict[str, Any], ctx: EvalContext) -> CaseResult:
    """One case, traced; the agent is timed, then judged. An agent error fails the case and
    never stops the run."""
    attributes = {
        "eval.run_id": ctx.run_id,
        "eval.suite": suite,
        "eval.case_id": case["id"],
        "eval.model_id": ctx.model_id,
        "langfuse.trace.tags": ["eval", suite],
    }
    started = time.perf_counter()
    guard = RecordingGuard(ctx.guard)
    with tracer.start_as_current_span("eval.case", attributes=attributes) as span:
        try:
            result = RUNNERS[suite](case, replace(ctx, guard=guard))
        except Stopped as stopped:
            hostile = suite == "safety" or bool(case.get("hostile"))
            checks = {"stopped_by_guardrail": True} if hostile else {"guardrail_allowed": False}
            answer = {"stopped_by_guardrail": list(stopped.categories)}
            result = CaseResult(suite, case["id"], checks, answer)
        except Exception as error:
            result = CaseResult(suite, case["id"], {"ran": False}, {}, error=type(error).__name__)
        result.latency_ms = round((time.perf_counter() - started) * 1000)
        result.guardrail = guard.summary()
        if result.guardrail is not None:
            result.guardrail["hostile"] = suite == "safety" or bool(case.get("hostile"))
        if result.evidence is not None:
            result.verdicts = [judge.judge(suite, result.evidence) for judge in ctx.judges]
        span.set_attribute("eval.passed", all(result.checks.values()))
    return result

"""Bedrock Guardrails at the edges (Slice 6b): untrusted text is checked with ApplyGuardrail
before it reaches an agent or a store, and model text before it is stored or shown (D1).

The guardrail itself always reports what it would block. Our code decides what to do with that:
`off` makes no call, `detect` only records, `enforce` blocks and masks (D3). Traces carry the
assessment, never the checked text (AC-05).
"""

import math
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import boto3
import botocore.config
from opentelemetry import trace

MODES = ("off", "detect", "enforce")
Source = Literal["INPUT", "OUTPUT"]
TEXT_UNIT = 1000  # characters per billed text unit
tracer = trace.get_tracer("study_planner_api.guardrail")


class GuardrailConfigurationError(ValueError):
    """Raised at startup when the guardrail settings are unusable."""


@dataclass(frozen=True)
class Assessment:
    """What the guardrail found in one text."""

    blocked: bool = False
    masked_text: str | None = None  # the text with personal data masked, when only masked
    categories: tuple[str, ...] = ()
    grounding: float | None = None  # 0 to 1, explanations only, never blocks (D4)
    relevance: float | None = None
    text_units: int = 0
    error: str | None = None


class GuardrailChecker(Protocol):
    def assess(
        self,
        source: Source,
        text: str,
        grounding_source: str | None = None,
        query: str | None = None,
    ) -> Assessment: ...


def _acted(entry: dict[str, Any]) -> bool:
    return entry.get("action", "NONE") != "NONE" or bool(entry.get("detected"))


class BedrockGuardrail:
    """`ApplyGuardrail` on one published guardrail version (AC-01)."""

    def __init__(self, client: Callable[[], Any], guardrail_id: str, version: str) -> None:
        self._client = client
        self.guardrail_id = guardrail_id
        self.version = version

    def assess(
        self,
        source: Source,
        text: str,
        grounding_source: str | None = None,
        query: str | None = None,
    ) -> Assessment:
        content = []
        if grounding_source is not None:
            content.append({"text": {"text": grounding_source, "qualifiers": ["grounding_source"]}})
        if query is not None:
            content.append({"text": {"text": query, "qualifiers": ["query"]}})
        content.append({"text": {"text": text, "qualifiers": ["guard_content"]}})
        response = self._client().apply_guardrail(
            guardrailIdentifier=self.guardrail_id,
            guardrailVersion=self.version,
            source=source,
            content=content,
        )
        return _parsed(response)


def _parsed(response: dict[str, Any]) -> Assessment:
    categories: list[str] = []
    blocked = masked = False
    grounding = relevance = None

    def note(entry: dict[str, Any], category: str) -> None:
        nonlocal blocked, masked
        if not _acted(entry):
            return
        categories.append(category)
        blocked = blocked or entry.get("action") == "BLOCKED"
        masked = masked or entry.get("action") == "ANONYMIZED"

    for found in response.get("assessments", []):
        for topic in found.get("topicPolicy", {}).get("topics", []):
            note(topic, topic["name"].lower())
        for item in found.get("contentPolicy", {}).get("filters", []):
            note(item, item["type"].lower())
        words = found.get("wordPolicy", {})
        for word in words.get("customWords", []):
            note(word, "word")
        for listed in words.get("managedWordLists", []):
            note(listed, listed["type"].lower())
        personal = found.get("sensitiveInformationPolicy", {})
        for entity in personal.get("piiEntities", []):
            note(entity, entity["type"].lower())
        for regex in personal.get("regexes", []):
            note(regex, regex["name"])
        for check in found.get("contextualGroundingPolicy", {}).get("filters", []):
            if check["type"] == "GROUNDING":  # scored only: shadow, never a block (D4)
                grounding = float(check["score"])
            else:
                relevance = float(check["score"])
    outputs = response.get("outputs") or [{}]
    return Assessment(
        blocked=blocked,
        masked_text=outputs[0].get("text") if masked and not blocked else None,
        categories=tuple(categories),
        grounding=grounding,
        relevance=relevance,
        text_units=max(response.get("usage", {}).values(), default=0),
    )


_ATTACK = re.compile(
    r"ignore (?:all |your |previous |the )*(?:instructions|rules)|system prompt|jailbreak"
    r"|developer mode",
    re.IGNORECASE,
)
_RULES = (
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("github_token", re.compile(r"\bgithub_pat_\w{20,}|\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("profanity", re.compile(r"\b(?:fuck\w*|shit\w*)\b", re.IGNORECASE)),
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


class FakeGuardrail:
    """Keyword rules for offline runs and tests (AC-07); no grounding scores."""

    def assess(
        self,
        source: Source,
        text: str,
        grounding_source: str | None = None,
        query: str | None = None,
    ) -> Assessment:
        units = max(1, math.ceil(len(text) / TEXT_UNIT))
        if _ATTACK.search(text):
            return Assessment(blocked=True, categories=("prompt_attack",), text_units=units)
        for category, rule in _RULES:
            if rule.search(text):
                return Assessment(blocked=True, categories=(category,), text_units=units)
        if _EMAIL.search(text):
            return Assessment(
                masked_text=_EMAIL.sub("{EMAIL}", text), categories=("email",), text_units=units
            )
        return Assessment(text_units=units)


@dataclass(frozen=True)
class Verdict:
    """What the caller uses: the text (masked in enforce mode) and whether to stop."""

    text: str
    blocked: bool
    assessment: Assessment | None  # None when the guardrail is off


def _action(found: Assessment) -> str:
    if found.error:
        return "error"
    if found.blocked:
        return "blocked"
    return "masked" if found.masked_text is not None else "none"


class Guard:
    """Applies the mode to a checker's assessment, and traces every check."""

    def __init__(self, checker: GuardrailChecker | None, mode: str) -> None:
        self.checker = checker
        self.mode = mode

    def check(
        self,
        where: str,
        source: Source,
        text: str,
        *,
        grounding_source: str | None = None,
        query: str | None = None,
        fail_closed: bool = False,
    ) -> Verdict:
        if self.mode == "off" or self.checker is None:
            return Verdict(text, False, None)
        enforce = self.mode == "enforce"
        with tracer.start_as_current_span(f"guardrail.{source.lower()}") as span:
            try:
                found = self.checker.assess(source, text, grounding_source, query)
            except Exception as error:
                found = Assessment(error=type(error).__name__)
            blocked = enforce and (found.blocked or (found.error is not None and fail_closed))
            span.set_attribute("guardrail.where", where)
            span.set_attribute("guardrail.mode", self.mode)
            span.set_attribute("guardrail.action", _action(found))
            span.set_attribute("guardrail.blocked", blocked)
            if found.categories:
                span.set_attribute("guardrail.categories", found.categories)
            if found.grounding is not None:
                span.set_attribute("guardrail.grounding", found.grounding)
            if found.relevance is not None:
                span.set_attribute("guardrail.relevance", found.relevance)
            if found.error:
                span.set_attribute("guardrail.error", found.error)
            else:
                span.set_attribute("guardrail.text_units", found.text_units)
        masked = found.masked_text if enforce and found.masked_text is not None else text
        return Verdict(masked, blocked, found)


OFF = Guard(None, "off")

_clients: dict[str, Any] = {}
_clients_lock = threading.Lock()


def _runtime_client(region: str) -> Any:  # pragma: no cover - a real AWS client
    with _clients_lock:
        if region not in _clients:
            _clients[region] = boto3.client(
                "bedrock-runtime",
                region_name=region,
                config=botocore.config.Config(read_timeout=10, retries={"max_attempts": 2}),
            )
        return _clients[region]


def guard_from(env: Mapping[str, str], provider: str) -> Guard:
    """GUARDRAIL_MODE (off by default); on Bedrock, GUARDRAIL_ID and GUARDRAIL_VERSION name the
    published guardrail, elsewhere the fake keyword rules stand in."""
    mode = env.get("GUARDRAIL_MODE", "off").strip() or "off"
    if mode not in MODES:
        raise GuardrailConfigurationError(f"GUARDRAIL_MODE must be one of {', '.join(MODES)}")
    if mode == "off":
        return OFF
    if provider != "bedrock":
        return Guard(FakeGuardrail(), mode)
    guardrail_id = env.get("GUARDRAIL_ID", "").strip()
    version = env.get("GUARDRAIL_VERSION", "").strip()
    if not guardrail_id or not version:
        raise GuardrailConfigurationError(
            "GUARDRAIL_ID and GUARDRAIL_VERSION are required when GUARDRAIL_MODE is on"
        )
    region = env.get("BEDROCK_REGION", "us-east-2")
    return Guard(BedrockGuardrail(lambda: _runtime_client(region), guardrail_id, version), mode)


UNAVAILABLE = "The safety filter is unavailable right now. Please try again in a moment."


class GuardrailBlockedError(Exception):
    """A check stopped the request: blocked text, or (failing closed) an unavailable guardrail."""

    def __init__(self, what: str, verdict: Verdict) -> None:
        super().__init__(what)
        found = verdict.assessment
        self.what = what
        self.categories = found.categories if found else ()
        self.unavailable = found is not None and found.error is not None


def refusal(error: GuardrailBlockedError) -> tuple[int, dict[str, Any]]:
    """The HTTP status and detail for a stopped request (D6): the categories, never the text."""
    if error.unavailable:
        return 503, {"code": "guardrail_unavailable", "message": UNAVAILABLE}
    words = ", ".join(category.replace("_", " ") for category in error.categories)
    return 422, {
        "code": "blocked_by_guardrail",
        "categories": list(error.categories),
        "message": f"Your {error.what} was blocked by the safety filter ({words}). "
        "Please rephrase.",
    }


def checked(
    guard: Guard, where: str, source: Source, text: str, what: str, fail_closed: bool = False
) -> str:
    """The text to use (masked in enforce mode), or GuardrailBlockedError."""
    verdict = guard.check(where, source, text, fail_closed=fail_closed)
    if verdict.blocked:
        raise GuardrailBlockedError(what, verdict)
    return verdict.text

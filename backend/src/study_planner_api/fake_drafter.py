"""Deterministic study log drafter for tests and cost-free local runs (Slice 5b)."""

import threading

from study_planner_api.study_log import DrafterResult, DraftRequest, StudyLogText

FAILURE_MARKER = "#fail-agent"
UNSAFE_MARKER = "#unsafe-draft"  # in the note: the fake writes a mention, to show the checks


class FakeStudyLogDrafter:
    """Writes the same log for the same plan; the note's markers simulate failures."""

    provider = "fake"
    model_id = "fake-drafter-v1"

    def draft(self, request: DraftRequest, cancel: threading.Event) -> DrafterResult:
        note = request.note or ""
        if FAILURE_MARKER in note:
            raise RuntimeError("simulated model failure")
        done = ", ".join(request.done) or "nothing yet"
        next_up = ", ".join(request.next_up) or "nothing, the plan is complete"
        title = f"Study log: {done} done, {next_up} next"[:80]
        body = f"Progress on {request.subject_name}: {len(request.done)} of "
        body += f"{request.total_topics} topics done.\n\n- Done: {done}\n- Next: {next_up}"
        if note:
            body += f"\n\nNote: {note}"
        if UNSAFE_MARKER in note:
            body += "\n\nThanks @octocat!"
        return DrafterResult(StudyLogText(title=title, body=body), 0, 0)

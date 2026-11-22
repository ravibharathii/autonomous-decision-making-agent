"use client";

import { useState } from "react";

import {
  decideStudyLog,
  draftStudyLog,
  listStudyLogs,
  retryStudyLog,
  StudyLogError,
  type StudyLog,
  type StudyLogEvent,
  type StudyLogStatus
} from "@/lib/api";

const STATUS_LABELS: Record<StudyLogStatus, string> = {
  awaiting_approval: "Waiting for your approval",
  rejected: "Discarded",
  expired: "Expired",
  sending: "Posting",
  sent: "Posted",
  failed: "Failed",
  unknown: "Not confirmed"
};

const REASONS: Record<string, string> = {
  credential_invalid: "GitHub rejected the token: it may have expired. The owner needs to rotate it.",
  not_permitted: "The token is not allowed to post to this repository.",
  rejected_by_github: "GitHub rejected the issue.",
  rate_limited: "GitHub is rate limiting requests. Try again in a few minutes."
};
const NOT_CONFIRMED =
  "We could not confirm whether GitHub created the issue. Try again: the app checks first, so it is never posted twice.";

type Busy = "" | "drafting" | "posting" | "discarding" | "retrying";

function canRetry(log: StudyLog): boolean {
  return log.status === "unknown" || (log.status === "failed" && log.retryable);
}

function eventWords(event: StudyLogEvent): string | null {
  switch (event.type) {
    case "drafted":
      return event.actor === "agent" ? "drafted by the agent" : "drafted from a template";
    case "approved":
      return "approved by you";
    case "rejected":
      return "discarded by you";
    case "sending":
      return null;
    case "failed":
      return `failed (${event.reason})`;
    case "unknown":
      return "not confirmed";
    case "reconciled":
      return "found on GitHub";
    default:
      return event.type;
  }
}

// Only real GitHub issue pages are links; anything else (the local fake) is plain text.
function IssueLink({ log }: { log: StudyLog }) {
  const url = log.issue_url ?? "";
  if (url.startsWith("https://github.com/")) {
    return (
      <a href={url} target="_blank" rel="noreferrer">
        issue #{log.issue_number}
      </a>
    );
  }
  return (
    <>
      <span>issue #{log.issue_number}</span> <span className="note">({url})</span>
    </>
  );
}

// "Draft study log": the agent drafts, you read the exact text, and only Approve posts it.
export function StudyLogPanel({ planId }: { planId: string }) {
  const [note, setNote] = useState("");
  const [log, setLog] = useState<StudyLog | null>(null);
  const [busy, setBusy] = useState<Busy>("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [history, setHistory] = useState<StudyLog[] | null>(null);
  const [historyError, setHistoryError] = useState("");

  function start(next: Busy) {
    setBusy(next);
    setError("");
    setInfo("");
  }

  function failedWith(failure: unknown, fallback: string) {
    if (!(failure instanceof StudyLogError)) {
      setError(fallback);
      return;
    }
    const failedLog = failure.log;
    if (failedLog && (failedLog.status === "failed" || failedLog.status === "unknown")) {
      setLog(failedLog);
      setError(REASONS[failedLog.failure_reason ?? ""] ?? NOT_CONFIRMED);
      if (failure.retryAfter) {
        setInfo(`Try again in ${failure.retryAfter} s: GitHub may still be catching up.`);
      }
      return;
    }
    if (failedLog?.status === "awaiting_approval") {
      setLog(failedLog);
      setInfo(failure.message);
      return;
    }
    if (failedLog) {
      setLog(null);
    }
    setError(failure.message);
  }

  function draft() {
    start("drafting");
    draftStudyLog(planId, note)
      .then((drafted) => setLog(drafted))
      .catch((failure: unknown) =>
        failedWith(failure, "The study log could not be drafted. Please try again.")
      )
      .finally(() => setBusy(""));
  }

  function decide(current: StudyLog, decision: "approve" | "reject") {
    start(decision === "approve" ? "posting" : "discarding");
    decideStudyLog(planId, current, decision)
      .then((decided) => {
        if (decided.status === "rejected") {
          setLog(null);
          setInfo("Discarded. Nothing was posted.");
        } else {
          setLog(decided);
        }
      })
      .catch((failure: unknown) => failedWith(failure, "The study log could not be posted."))
      .finally(() => setBusy(""));
  }

  function retry(current: StudyLog) {
    start("retrying");
    retryStudyLog(planId, current.log_id)
      .then((retried) => setLog(retried))
      .catch((failure: unknown) => failedWith(failure, "The study log could not be posted."))
      .finally(() => setBusy(""));
  }

  function toggleHistory() {
    if (history) {
      setHistory(null);
      return;
    }
    setHistoryError("");
    listStudyLogs(planId)
      .then(setHistory)
      .catch(() => setHistoryError("The study log history could not be loaded."));
  }

  const waiting = log?.status === "awaiting_approval" ? log : null;
  return (
    <section className="study-log" aria-labelledby="study-log-title">
      <h3 id="study-log-title">Study log on GitHub</h3>
      <p className="note">
        The agent drafts a log of your progress. Nothing is posted until you approve it.
      </p>
      <label>
        Note for the log (optional)
        <input
          type="text"
          maxLength={280}
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
      </label>
      <button type="button" onClick={draft} disabled={busy !== ""}>
        {busy === "drafting" ? "Drafting…" : "Draft study log"}
      </button>
      {info ? <p className="note">{info}</p> : null}
      {waiting ? (
        <section className="log-draft" aria-label="Study log draft">
          <p>
            Posts to <strong>{waiting.repository}</strong> on GitHub as a new issue.
          </p>
          {waiting.source === "template" ? (
            <p className="note">Written from a template ({waiting.fallback_reason}).</p>
          ) : null}
          <p>
            <strong>{waiting.title}</strong>
          </p>
          <pre className="log-body">{waiting.body}</pre>
          <p className="note">Expires {new Date(waiting.expires_at).toLocaleString()}</p>
          <div className="actions">
            <button type="button" onClick={() => decide(waiting, "approve")} disabled={busy !== ""}>
              {busy === "posting" ? "Posting…" : "Approve and post"}
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => decide(waiting, "reject")}
              disabled={busy !== ""}
            >
              Discard
            </button>
          </div>
        </section>
      ) : null}
      {log?.status === "sent" ? (
        <p className="log-sent">
          Posted to GitHub as <IssueLink log={log} />.
        </p>
      ) : null}
      {error ? <p role="alert" className="error">{error}</p> : null}
      {log && canRetry(log) ? (
        <button type="button" className="secondary" onClick={() => retry(log)} disabled={busy !== ""}>
          {busy === "retrying" ? "Checking…" : "Try again"}
        </button>
      ) : null}
      <div className="history">
        <button type="button" className="secondary" onClick={toggleHistory}>
          Study log history
        </button>
        {history ? (
          <ul aria-label="Study logs for this plan">
            {history.map((entry) => (
              <li key={entry.log_id}>
                <strong>{entry.title}</strong> · {STATUS_LABELS[entry.status]}
                {entry.issue_number ? (
                  <>
                    {" "}
                    · <IssueLink log={entry} />
                  </>
                ) : null}
                <p className="note">
                  {entry.events.map(eventWords).filter(Boolean).join(" · ")}
                </p>
              </li>
            ))}
          </ul>
        ) : null}
        {historyError ? <p role="alert" className="error">{historyError}</p> : null}
      </div>
    </section>
  );
}

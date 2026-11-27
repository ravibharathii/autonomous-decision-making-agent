"use client";

import { FormEvent, useState } from "react";

import {
  listVersions,
  PlanConflictError,
  PlanRefusedError,
  revisePlan,
  type ConstraintChange,
  type Plan,
  type PlanVersionSummary,
  type RevisionRequest
} from "@/lib/api";
import { topicLabel } from "@/lib/labels";

import { topicTitle } from "./focus";

const CONSTRAINT_LABELS: Record<ConstraintChange["field"], string> = {
  weekly_minutes: "Minutes per week",
  target_weeks: "Target weeks",
  goal: "Goal"
};

function minutes(value: number | null): string {
  return value === null ? "—" : String(value);
}

// "Revise this plan": sends only the values that changed, based on the version on screen.
export function RevisePanel({
  plan,
  onRevised,
  onReload
}: {
  plan: Plan;
  onRevised: (revised: Plan) => void;
  onReload: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [weeklyMinutes, setWeeklyMinutes] = useState(String(plan.weekly_minutes));
  const [targetWeeks, setTargetWeeks] = useState(String(plan.target_weeks));
  const [goal, setGoal] = useState(plan.goal);
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState("");

  if (!open) {
    return (
      <button type="button" className="secondary" onClick={() => setOpen(true)}>
        Revise this plan
      </button>
    );
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const request: RevisionRequest = { expected_version: plan.version };
    if (Number(weeklyMinutes) !== plan.weekly_minutes) {
      request.weekly_minutes = Number(weeklyMinutes);
    }
    if (Number(targetWeeks) !== plan.target_weeks) {
      request.target_weeks = Number(targetWeeks);
    }
    if (goal !== plan.goal) {
      request.goal = goal;
    }
    if (reason.trim()) {
      request.reason = reason.trim();
    }
    if (Object.keys(request).length === 1) {
      setError("Change at least one value or give a reason.");
      return;
    }
    setSaving(true);
    setError("");
    setConflict("");
    revisePlan(plan.plan_id, request)
      .then(onRevised)
      .catch((failure: unknown) => {
        if (failure instanceof PlanConflictError) {
          setConflict(failure.message);
        } else if (failure instanceof PlanRefusedError) {
          setError(failure.message);
        } else {
          setError("The plan could not be revised. Please try again.");
        }
      })
      .finally(() => setSaving(false));
  }

  return (
    <form className="revise" aria-label="Revise this plan" onSubmit={handleSubmit}>
      <div className="field-row">
        <label>
          New minutes per week
          <input
            type="number"
            min="1"
            value={weeklyMinutes}
            onChange={(event) => setWeeklyMinutes(event.target.value)}
            required
          />
        </label>
        <label>
          New target weeks
          <input
            type="number"
            min="1"
            value={targetWeeks}
            onChange={(event) => setTargetWeeks(event.target.value)}
            required
          />
        </label>
      </div>
      <label>
        New learning goal
        <textarea
          value={goal}
          onChange={(event) => setGoal(event.target.value)}
          maxLength={500}
          required
          rows={2}
        />
      </label>
      <label>
        Reason (optional)
        <input
          type="text"
          maxLength={280}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </label>
      <p className="note">Topics you have finished stay as they are; the rest is re-planned.</p>
      <div className="actions">
        <button type="submit" disabled={saving}>
          {saving ? "Saving…" : "Save new version"}
        </button>
        <button type="button" className="secondary" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
      {error ? <p role="alert" className="error">{error}</p> : null}
      {conflict ? (
        <p role="alert" className="error">
          {conflict}{" "}
          <button type="button" className="link" onClick={onReload}>
            Reload
          </button>
        </p>
      ) : null}
    </form>
  );
}

// What a revision changed, as computed by the server (never by the model).
export function WhatChangedPanel({ plan }: { plan: Plan }) {
  const changed = plan.what_changed;
  if (!changed) {
    return null;
  }
  const nothing = changed.constraints.length === 0 && changed.topics.length === 0;
  return (
    <section className="what-changed" aria-labelledby="what-changed-title">
      <h3 id="what-changed-title">What changed in version {plan.version}</h3>
      {plan.reason ? <p>Reason: {plan.reason}</p> : null}
      {nothing ? <p className="note">Re-planned with your reason; no minutes changed.</p> : null}
      <ul>
        {changed.constraints.map((change) => (
          <li key={change.field}>
            {CONSTRAINT_LABELS[change.field]}: {change.before} → {change.after}
          </li>
        ))}
        {changed.topics.map((change) => (
          <li key={change.topic_id}>
            {topicLabel(change.topic_id)}: {minutes(change.before)} → {minutes(change.after)} min
          </li>
        ))}
      </ul>
      {changed.topics_added?.length ? (
        <p className="note">
          Added to your path: {changed.topics_added.map((id) => topicTitle(plan, id)).join(", ")}
        </p>
      ) : null}
      {changed.topics_removed?.length ? (
        <p className="note">
          Removed from your path: {changed.topics_removed.map(topicLabel).join(", ")}
        </p>
      ) : null}
      {changed.frozen_topics.length > 0 ? (
        <p className="note">Kept as done: {changed.frozen_topics.map(topicLabel).join(", ")}</p>
      ) : null}
    </section>
  );
}

// Every version of the plan; the latest opens normally, older ones read-only.
export function VersionHistory({
  plan,
  shownVersion,
  onOpen,
  onLatest
}: {
  plan: Plan;
  shownVersion: number;
  onOpen: (version: number) => void;
  onLatest: () => void;
}) {
  const [versions, setVersions] = useState<PlanVersionSummary[] | null>(null);
  const [error, setError] = useState("");

  function toggle() {
    if (versions) {
      setVersions(null);
      return;
    }
    setError("");
    listVersions(plan.plan_id)
      .then(setVersions)
      .catch(() => setError("The version history could not be loaded."));
  }

  return (
    <div className="history">
      <button type="button" className="secondary" onClick={toggle}>
        Version history
      </button>
      {versions ? (
        <ul aria-label="Versions of this plan">
          {versions.map((entry) => (
            <li key={entry.version}>
              <button
                type="button"
                className="link"
                aria-current={entry.version === shownVersion ? "true" : undefined}
                onClick={() =>
                  entry.version === plan.latest_version ? onLatest() : onOpen(entry.version)
                }
              >
                Version {entry.version}
                {entry.created_at ? ` · ${new Date(entry.created_at).toLocaleDateString()}` : ""}
                {entry.reason ? ` · ${entry.reason}` : ""}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {error ? <p role="alert" className="error">{error}</p> : null}
    </div>
  );
}

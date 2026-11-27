"use client";

import { FormEvent, useEffect, useState } from "react";

import {
  createPlan,
  forgetMe,
  getPlan,
  getVersion,
  listPlans,
  listSubjects,
  PlanRefusedError,
  recordProgress,
  sendFeedback,
  suggestNextActivity,
  type AwsUpdate,
  type Citation,
  type Generation,
  type ModelList,
  type NextActivity,
  type Plan,
  type PlanActivity,
  type PlanSummary,
  type ProgressStatus,
  type Reaction,
  type Subject
} from "@/lib/api";

import { FocusLine, topicTitle } from "./focus";
import { defaultModelId, ModelLine, ModelPicker } from "./model-picker";
import { ResourcesPanel } from "./resources";
import {
  CurriculumLine,
  OTHER_SUBJECT,
  planSubjectName,
  subjectProblem,
  summarySubjectName
} from "./subject";
import { RevisePanel, VersionHistory, WhatChangedPanel } from "./revision";
import { StudyLogPanel } from "./study-log";

const PROGRESS_LABELS: Record<ProgressStatus, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  done: "Done"
};

// Only web links are rendered as links; anything else (for example javascript:) is plain text.
function isWebLink(url: string): boolean {
  return /^https?:\/\//i.test(url);
}

function Sources({ topic, citations }: { topic: string; citations: Citation[] }) {
  if (citations.length === 0) {
    return <p className="uncited">No course material cited</p>;
  }
  return (
    <ul className="sources" aria-label={`Sources for ${topic}`}>
      {citations.map((citation) => {
        const label = `${citation.title} (${citation.version})`;
        return (
          <li key={citation.chunk_id}>
            {isWebLink(citation.official_url) ? (
              <a href={citation.official_url} target="_blank" rel="noopener noreferrer">
                {label}
              </a>
            ) : (
              <span>{label}</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

// Announcement links only to AWS's own site over https; anything else is shown as plain text.
function isAwsLink(url: string): boolean {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" && parsed.hostname === "aws.amazon.com";
  } catch {
    return false;
  }
}

function RecentUpdates({ topic, updates }: { topic: string; updates: AwsUpdate[] }) {
  if (updates.length === 0) {
    return null;
  }
  return (
    <div className="updates">
      <p className="label">Recent AWS updates</p>
      <ul aria-label={`Recent AWS updates for ${topic}`}>
        {updates.map((update) => (
          <li key={update.update_id}>
            {isAwsLink(update.url) ? (
              <a href={update.url} target="_blank" rel="noopener noreferrer">
                {update.title}
              </a>
            ) : (
              <span>{update.title}</span>
            )}{" "}
            <small>{update.published}</small>
          </li>
        ))}
      </ul>
    </div>
  );
}

function summaryOf(plan: Plan): PlanSummary {
  return {
    plan_id: plan.plan_id,
    subject_id: plan.subject_id,
    goal: plan.goal,
    status: plan.status,
    created_at: plan.created_at ?? ""
  };
}

function withStatus(plan: Plan, topicId: string, status: ProgressStatus): Plan {
  return {
    ...plan,
    activities: plan.activities.map((activity) =>
      activity.topic_id === topicId ? { ...activity, progress_status: status } : activity
    )
  };
}

function GenerationLabel({ generation }: { generation: Generation | null }) {
  if (!generation) {
    return null;
  }
  if (generation.source === "agent") {
    return (
      <p className="generation">
        Explained by {generation.provider} · {generation.model_id}
      </p>
    );
  }
  return <p className="generation fallback">Baseline plan — agent unavailable</p>;
}

const REACTIONS: [Reaction, string][] = [
  ["good", "Good pick"],
  ["too_hard", "Too hard"],
  ["not_now", "Not now"]
];

// Asks the agent for one next activity and lets the learner react; keyed by plan, so opening
// another plan starts fresh.
function NextActivityPanel({ plan }: { plan: Plan }) {
  const [suggestion, setSuggestion] = useState<NextActivity | null>(null);
  const [thinking, setThinking] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [thanks, setThanks] = useState("");

  function ask() {
    setThinking(true);
    setError("");
    setThanks("");
    setNote("");
    suggestNextActivity(plan.plan_id)
      .then(setSuggestion)
      .catch(() => setError("A suggestion could not be made. Please try again."))
      .finally(() => setThinking(false));
  }

  function react(topicId: string, reaction: Reaction) {
    setSending(true);
    setError("");
    sendFeedback(plan.plan_id, topicId, reaction, note)
      .then(({ remembered }) =>
        setThanks(remembered ? "Thanks, I'll remember that." : "Thanks. That could not be saved right now.")
      )
      .catch((failure: unknown) =>
        setError(
          failure instanceof PlanRefusedError
            ? failure.message
            : "Your reaction could not be sent. Please try again."
        )
      )
      .finally(() => setSending(false));
  }

  return (
    <div className="next-activity">
      <button type="button" className="secondary" onClick={ask} disabled={thinking}>
        {thinking ? "Thinking…" : "What should I study next?"}
      </button>
      {suggestion ? (
        <section className="suggestion" aria-labelledby="suggestion-title">
          <h3 id="suggestion-title">Suggested next activity</h3>
          {suggestion.plan_complete || !suggestion.topic_id ? (
            <p>You have finished every topic in this plan.</p>
          ) : (
            <>
              <p className="suggested">
                <button
                  type="button"
                  className="link"
                  onClick={() =>
                    document.getElementById(`topic-${suggestion.topic_id}`)?.scrollIntoView({
                      behavior: "smooth"
                    })
                  }
                >
                  {suggestion.title}
                </button>
                <em className="minutes">{suggestion.minutes} min</em>
              </p>
              <p className="explanation">{suggestion.reason}</p>
              {suggestion.source === "fallback" ? (
                <p className="generation fallback">
                  Next in plan order: the agent&apos;s choice could not be used.
                </p>
              ) : null}
              {suggestion.memory_records_used > 0 ? (
                <p className="note">
                  Using {suggestion.memory_records_used} things remembered about you
                </p>
              ) : null}
              {thanks ? (
                <p className="note">{thanks}</p>
              ) : (
                <div className="reactions">
                  <label>
                    Note (optional)
                    <input
                      type="text"
                      maxLength={280}
                      value={note}
                      onChange={(event) => setNote(event.target.value)}
                    />
                  </label>
                  {REACTIONS.map(([reaction, label]) => (
                    <button
                      key={reaction}
                      type="button"
                      className="secondary"
                      disabled={sending}
                      onClick={() => react(suggestion.topic_id as string, reaction)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
        </section>
      ) : null}
      {error ? <p role="alert" className="error">{error}</p> : null}
    </div>
  );
}

function ForgetMe() {
  const [confirming, setConfirming] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  function erase() {
    setConfirming(false);
    setError("");
    forgetMe()
      .then(() => setMessage("Done: what the agent remembered about you is erased."))
      .catch(() => setError("Your memory could not be erased. Please try again."));
  }

  return (
    <div className="forget">
      {confirming ? (
        <>
          <p className="note">
            This erases what the agent remembers about you in this browser. Plans and progress stay.
          </p>
          <button type="button" onClick={erase}>
            Yes, forget
          </button>
          <button type="button" className="secondary" onClick={() => setConfirming(false)}>
            Cancel
          </button>
        </>
      ) : (
        <button
          type="button"
          className="secondary"
          onClick={() => {
            setMessage("");
            setConfirming(true);
          }}
        >
          Forget what you know about me
        </button>
      )}
      {message ? <p className="note">{message}</p> : null}
      {error ? <p role="alert" className="error">{error}</p> : null}
    </div>
  );
}

export default function Page() {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectId, setSubjectId] = useState("");
  const [subjectsError, setSubjectsError] = useState("");
  const [typedSubject, setTypedSubject] = useState("");
  const [goal, setGoal] = useState("Build and deploy a working agent");
  const [weeklyMinutes, setWeeklyMinutes] = useState("300");
  const [targetWeeks, setTargetWeeks] = useState("8");
  const [modelId, setModelId] = useState("");
  const [models, setModels] = useState<ModelList | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [myPlans, setMyPlans] = useState<PlanSummary[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [plansError, setPlansError] = useState("");
  // An older version opened from the history: shown read-only until the learner goes back.
  const [viewing, setViewing] = useState<Plan | null>(null);

  const shown = viewing ?? plan;

  useEffect(() => {
    listSubjects()
      .then((configured) => {
        setSubjects(configured);
        // Only a default: the learner may already have chosen, for example Another subject.
        setSubjectId((current) => current || (configured[0]?.subject_id ?? ""));
      })
      .catch(() => setSubjectsError("Subjects could not be loaded. Refresh the page to try again."));
  }, []);

  useEffect(() => {
    const activePlanId = localStorage.getItem("activePlanId");
    if (!activePlanId) {
      return;
    }
    getPlan(activePlanId)
      .then(setPlan)
      .catch(() => setError("The saved plan could not be loaded. Create a new plan."));
  }, []);

  useEffect(() => {
    listPlans()
      .then((page) => {
        // Keep a plan created meanwhile: the index behind this list is eventually consistent.
        setMyPlans((current) => [
          ...current.filter((mine) => !page.plans.some((listed) => listed.plan_id === mine.plan_id)),
          ...page.plans
        ]);
        setNextCursor(page.next_cursor);
      })
      .catch(() => setPlansError("Your plans could not be loaded. Refresh the page to try again."));
  }, []);

  function loadMorePlans(cursor: string) {
    listPlans(cursor)
      .then((page) => {
        setMyPlans((current) => [...current, ...page.plans]);
        setNextCursor(page.next_cursor);
      })
      .catch(() => setPlansError("Your plans could not be loaded. Refresh the page to try again."));
  }

  function openPlan(planId: string) {
    setError("");
    getPlan(planId)
      .then((opened) => {
        localStorage.setItem("activePlanId", opened.plan_id);
        setViewing(null);
        setPlan(opened);
      })
      .catch(() => setError("That plan could not be opened."));
  }

  function changeProgress(current: Plan, activity: PlanActivity, status: ProgressStatus) {
    const previous = activity.progress_status;
    setError("");
    setPlan(withStatus(current, activity.topic_id, status));
    recordProgress(current.plan_id, activity.topic_id, status).catch(() => {
      // Put the old status back only if the learner is still looking at the same plan.
      setPlan((shown) =>
        shown?.plan_id === current.plan_id ? withStatus(shown, activity.topic_id, previous) : shown
      );
      setError("Your progress could not be saved. Please try again.");
    });
  }

  function openVersion(current: Plan, version: number) {
    setError("");
    getVersion(current.plan_id, version)
      .then(setViewing)
      .catch(() => setError("That version could not be opened."));
  }

  function handleSubjectChange(nextSubjectId: string) {
    setSubjectId(nextSubjectId);
    setPlan(null);
    setViewing(null);
    setError("");
    localStorage.removeItem("activePlanId");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const typed = subjectId === OTHER_SUBJECT;
    const problem = typed ? subjectProblem(typedSubject) : null;
    if (problem) {
      setError(problem);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const created = await createPlan({
        ...(typed ? { subject_name: typedSubject.trim() } : { subject_id: subjectId }),
        goal,
        weekly_minutes: Number(weeklyMinutes),
        target_weeks: Number(targetWeeks),
        ...(modelId ? { model_id: modelId } : {})
      });
      localStorage.setItem("activePlanId", created.plan_id);
      setViewing(null);
      setPlan(created);
      setMyPlans((current) =>
        current.some((mine) => mine.plan_id === created.plan_id)
          ? current
          : [summaryOf(created), ...current]
      );
    } catch (failure) {
      setError(
        failure instanceof PlanRefusedError
          ? failure.message
          : "The plan could not be created. Please try again."
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main>
      <header className="hero">
        <p className="eyebrow">Slice 1 · Deterministic baseline</p>
        <h1>Personalized Study Planner</h1>
        <p className="lede">
          Create a prerequisite-aware learning path for any configured subject.
        </p>
      </header>

      <div className="workspace">
        <div className="sidebar">
          <section className="panel" aria-labelledby="plan-form-title">
            <h2 id="plan-form-title">Create your plan</h2>
            <form onSubmit={handleSubmit}>
              <label>
                Subject
                <select
                  value={subjectId}
                  onChange={(event) => handleSubjectChange(event.target.value)}
                  disabled={loading}
                  required
                >
                  {subjects.map((subject) => (
                    <option key={subject.subject_id} value={subject.subject_id}>
                      {subject.display_name}
                    </option>
                  ))}
                  <option value={OTHER_SUBJECT}>Another subject…</option>
                </select>
              </label>

              {subjectId === OTHER_SUBJECT ? (
                <>
                  <label>
                    Your subject
                    <input
                      value={typedSubject}
                      onChange={(event) => setTypedSubject(event.target.value)}
                      maxLength={80}
                      placeholder="For example Kubernetes operators"
                      disabled={loading}
                      required
                    />
                  </label>
                  <p className="note">
                    Topics for another subject are generated by AI, with no approved course material.
                  </p>
                </>
              ) : null}

              <label>
                Learning goal
                <textarea
                  value={goal}
                  onChange={(event) => setGoal(event.target.value)}
                  maxLength={500}
                  required
                  rows={3}
                />
              </label>

              <div className="field-row">
                <label>
                  Minutes per week
                  <input
                    type="number"
                    min="1"
                    value={weeklyMinutes}
                    onChange={(event) => setWeeklyMinutes(event.target.value)}
                    required
                  />
                </label>
                <label>
                  Target weeks
                  <input
                    type="number"
                    min="1"
                    value={targetWeeks}
                    onChange={(event) => setTargetWeeks(event.target.value)}
                    required
                  />
                </label>
              </div>

              <ModelPicker
                value={modelId}
                onChange={setModelId}
                onLoaded={(loaded) => {
                  setModels(loaded);
                  setModelId((current) => current || defaultModelId(loaded));
                }}
                disabled={loading}
              />

              <button type="submit" disabled={loading || !subjectId}>
                {loading ? "Creating plan…" : "Create study plan"}
              </button>
            </form>
            {subjectsError ? <p role="alert" className="error">{subjectsError}</p> : null}
            {error ? <p role="alert" className="error">{error}</p> : null}
          </section>

          <section className="panel my-plans" aria-labelledby="my-plans-title">
            <h2 id="my-plans-title">My plans</h2>
            <p className="note">
              Plans made in this browser. This is not a sign-in: the list is tied to this browser only.
            </p>
            {myPlans.length > 0 ? (
              <ul aria-labelledby="my-plans-title">
                {myPlans.map((mine) => (
                  <li key={mine.plan_id}>
                    <button
                      type="button"
                      className={plan?.plan_id === mine.plan_id ? "current" : undefined}
                      onClick={() => openPlan(mine.plan_id)}
                    >
                      <strong>{mine.goal}</strong>
                      <small>
                        {summarySubjectName(subjects, mine.subject_id)}
                        {mine.created_at ? ` · ${new Date(mine.created_at).toLocaleDateString()}` : ""}
                      </small>
                    </button>
                  </li>
                ))}
              </ul>
            ) : plansError ? null : (
              <p className="note">No plans yet</p>
            )}
            {nextCursor ? (
              <button type="button" className="secondary" onClick={() => loadMorePlans(nextCursor)}>
                Show more plans
              </button>
            ) : null}
            {plansError ? <p role="alert" className="error">{plansError}</p> : null}
            <ForgetMe />
          </section>
        </div>

        <section className="panel plan" aria-live="polite">
          {plan && shown ? (
            <>
              <div className="plan-heading">
                <div>
                  <p className="eyebrow">Version {shown.version} · {shown.status}</p>
                  <h2>Your study plan</h2>
                </div>
                <span>{shown.target_weeks} weeks</span>
              </div>
              {viewing ? (
                <p className="read-only">
                  You are viewing version {viewing.version} of {viewing.latest_version} (read-only).{" "}
                  <button type="button" className="link" onClick={() => setViewing(null)}>
                    Back to the latest version
                  </button>
                </p>
              ) : null}
              <p className="subject">Subject: {planSubjectName(subjects, shown)}</p>
              <p className="goal">{shown.goal}</p>
              <CurriculumLine plan={shown} models={models} />
              <FocusLine plan={shown} subjectName={planSubjectName(subjects, shown)} />
              <GenerationLabel generation={shown.generation} />
              <ModelLine
                modelId={shown.model_id}
                costUsd={shown.generation?.cost_usd}
                models={models}
              />
              <WhatChangedPanel plan={shown} />
              <div className="plan-actions">
                {viewing ? null : (
                  <RevisePanel
                    key={`${plan.plan_id}-${plan.version}`}
                    plan={plan}
                    onRevised={(next) => {
                      setViewing(null);
                      setPlan(next);
                    }}
                    onReload={() => openPlan(plan.plan_id)}
                  />
                )}
                <VersionHistory
                  key={`history-${plan.plan_id}-${plan.version}`}
                  plan={plan}
                  shownVersion={shown.version}
                  onOpen={(version) => openVersion(plan, version)}
                  onLatest={() => setViewing(null)}
                />
              </div>
              <p className="progress-summary">
                {shown.activities.filter((a) => a.progress_status === "done").length} of{" "}
                {shown.activities.length} topics done
              </p>
              {viewing ? null : <NextActivityPanel key={plan.plan_id} plan={plan} />}
              {viewing ? null : <StudyLogPanel key={`log-${plan.plan_id}`} planId={plan.plan_id} />}
              <ol>
                {shown.activities.map((activity) => (
                  <li key={activity.topic_id} id={`topic-${activity.topic_id}`}>
                    <span>{activity.sequence}</span>
                    <div>
                      <strong>{topicTitle(shown, activity.topic_id)}</strong>
                      {viewing ? (
                        <span className="status">{PROGRESS_LABELS[activity.progress_status]}</span>
                      ) : (
                        <select
                          className="progress"
                          aria-label={`Progress for ${topicTitle(shown, activity.topic_id)}`}
                          value={activity.progress_status}
                          onChange={(event) =>
                            changeProgress(plan, activity, event.target.value as ProgressStatus)
                          }
                        >
                          {Object.entries(PROGRESS_LABELS).map(([value, label]) => (
                            <option key={value} value={value}>
                              {label}
                            </option>
                          ))}
                        </select>
                      )}
                      {activity.suggested_minutes ? (
                        <em className="minutes">{activity.suggested_minutes} min</em>
                      ) : null}
                      {activity.explanation ? (
                        <>
                          <p className="explanation">{activity.explanation}</p>
                          {shown.curriculum?.source === "generated" ? null : (
                            <Sources
                              topic={topicTitle(shown, activity.topic_id)}
                              citations={activity.citations}
                            />
                          )}
                          <RecentUpdates
                            topic={topicTitle(shown, activity.topic_id)}
                            updates={activity.updates}
                          />
                        </>
                      ) : null}
                      <ResourcesPanel
                        key={`resources-${shown.plan_id}-${shown.version}-${activity.topic_id}`}
                        planId={shown.plan_id}
                        topicId={activity.topic_id}
                        topic={topicTitle(shown, activity.topic_id)}
                        resources={activity.resources ?? null}
                        readOnly={viewing !== null}
                      />
                    </div>
                  </li>
                ))}
              </ol>
              <p className="correlation">Request reference: {shown.correlation_id}</p>
            </>
          ) : (
            <div className="empty-state">
              <span aria-hidden="true">01</span>
              <h2>Your plan will appear here</h2>
              <p>Complete the form to generate the prerequisite-aware baseline.</p>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}

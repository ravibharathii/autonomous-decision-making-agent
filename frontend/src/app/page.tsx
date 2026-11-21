"use client";

import { FormEvent, useEffect, useState } from "react";

import {
  createPlan,
  getPlan,
  listSubjects,
  type Citation,
  type Generation,
  type Plan,
  type Subject
} from "@/lib/api";


function topicLabel(topicId: string): string {
  return topicId
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

function subjectName(subjects: Subject[], subjectId: string): string {
  return subjects.find((subject) => subject.subject_id === subjectId)?.display_name ?? subjectId;
}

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

export default function Page() {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectId, setSubjectId] = useState("");
  const [subjectsError, setSubjectsError] = useState("");
  const [goal, setGoal] = useState("Build and deploy a working agent");
  const [weeklyMinutes, setWeeklyMinutes] = useState("300");
  const [targetWeeks, setTargetWeeks] = useState("8");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    listSubjects()
      .then((configured) => {
        setSubjects(configured);
        setSubjectId(configured[0]?.subject_id ?? "");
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

  function handleSubjectChange(nextSubjectId: string) {
    setSubjectId(nextSubjectId);
    setPlan(null);
    setError("");
    localStorage.removeItem("activePlanId");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const created = await createPlan({
        subject_id: subjectId,
        goal,
        weekly_minutes: Number(weeklyMinutes),
        target_weeks: Number(targetWeeks)
      });
      localStorage.setItem("activePlanId", created.plan_id);
      setPlan(created);
    } catch {
      setError("The plan could not be created. Please try again.");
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
              </select>
            </label>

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

            <button type="submit" disabled={loading || !subjectId}>
              {loading ? "Creating plan…" : "Create study plan"}
            </button>
          </form>
          {subjectsError ? <p role="alert" className="error">{subjectsError}</p> : null}
          {error ? <p role="alert" className="error">{error}</p> : null}
        </section>

        <section className="panel plan" aria-live="polite">
          {plan ? (
            <>
              <div className="plan-heading">
                <div>
                  <p className="eyebrow">Version {plan.version} · {plan.status}</p>
                  <h2>Your study plan</h2>
                </div>
                <span>{plan.target_weeks} weeks</span>
              </div>
              <p className="subject">Subject: {subjectName(subjects, plan.subject_id)}</p>
              <p className="goal">{plan.goal}</p>
              <GenerationLabel generation={plan.generation} />
              <ol>
                {plan.activities.map((activity) => (
                  <li key={activity.topic_id}>
                    <span>{activity.sequence}</span>
                    <div>
                      <strong>{topicLabel(activity.topic_id)}</strong>
                      {activity.suggested_minutes ? (
                        <em className="minutes">{activity.suggested_minutes} min</em>
                      ) : null}
                      {activity.explanation ? (
                        <>
                          <p className="explanation">{activity.explanation}</p>
                          <Sources
                            topic={topicLabel(activity.topic_id)}
                            citations={activity.citations}
                          />
                        </>
                      ) : null}
                    </div>
                  </li>
                ))}
              </ol>
              <p className="correlation">Request reference: {plan.correlation_id}</p>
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

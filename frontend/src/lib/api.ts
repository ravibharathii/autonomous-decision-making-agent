// A curated subject_id, or a typed subject_name (Slice 5e), never both.
export type CreatePlanRequest = {
  subject_id?: string;
  subject_name?: string;
  goal: string;
  weekly_minutes: number;
  target_weeks: number;
  model_id?: string;
};

export type Subject = {
  subject_id: string;
  display_name: string;
};

export type Citation = {
  chunk_id: string;
  source_id: string;
  title: string;
  official_url: string;
  version: string;
};

export type AwsUpdate = {
  update_id: string;
  title: string;
  url: string;
  published: string;
};

export type ProgressStatus = "not_started" | "in_progress" | "done";

// Slice 5f: free resources for a topic; every URL was built by the API from a search result.
export type ResourcePick = {
  kind: "video" | "book" | "article" | "course";
  title: string;
  source: string;
  url: string;
  reason: string;
};

export type TopicResources = {
  topic_id: string;
  picks: ResourcePick[];
  source: "agent" | "fallback";
  fallback_reason: string | null;
  missing: string[];
  videos: "ok" | "resting" | "unavailable";
  found_at: string;
  model_id: string;
  cost_usd: number | null;
};

export type PlanActivity = {
  sequence: number;
  topic_id: string;
  explanation: string | null;
  suggested_minutes: number | null;
  citations: Citation[];
  updates: AwsUpdate[];
  progress_status: ProgressStatus;
  resources?: TopicResources | null;
};

export type Generation = {
  source: "agent" | "baseline";
  provider: string;
  model_id: string;
  prompt_version: string;
  latency_ms: number;
  input_tokens: number | null;
  output_tokens: number | null;
  fallback_reason: string | null;
  searches: number | null;
  model_turns: number | null;
  cost_usd?: number | null;
  price_as_of?: string | null;
};

export type ConstraintChange = {
  field: "weekly_minutes" | "target_weeks" | "goal";
  before: string;
  after: string;
};

export type TopicMinutesChange = {
  topic_id: string;
  before: number | null;
  after: number | null;
};

export type WhatChanged = {
  constraints: ConstraintChange[];
  topics: TopicMinutesChange[];
  frozen_topics: string[];
  topics_added?: string[];
  topics_removed?: string[];
};

// Slice 5d: the version's own topics and the focus its goal picked.
export type PlanTopic = {
  topic_id: string;
  title: string;
  prerequisites: string[];
};

export type Focus = {
  topic_id: string;
  title: string;
  reason: string;
  source: "agent" | "fallback" | "keyword";
  method: "native" | "strands" | "keyword";
  fallback_reason: string | null;
  provider: string;
  model_id: string;
};

// Where the plan's topics came from (Slice 5e).
export type CurriculumInfo = {
  source: "curated" | "generated";
  subject_name: string | null;
  generator_model?: string | null;
  method?: string | null;
  attempts?: number | null;
};

export type Plan = Omit<CreatePlanRequest, "subject_id" | "subject_name"> & {
  subject_id: string;
  plan_id: string;
  correlation_id: string;
  version: number;
  status: string;
  activities: PlanActivity[];
  generation: Generation | null;
  created_at: string | null;
  latest_version: number;
  reason: string | null;
  what_changed: WhatChanged | null;
  model_id?: string | null;
  topics?: PlanTopic[];
  focus?: Focus | null;
  subject_topic_count?: number | null;
  curriculum?: CurriculumInfo | null;
};

export type RevisionRequest = {
  expected_version: number;
  weekly_minutes?: number;
  target_weeks?: number;
  goal?: string;
  reason?: string;
};

export type PlanVersionSummary = {
  version: number;
  created_at: string | null;
  reason: string | null;
  weekly_minutes: number;
  target_weeks: number;
  goal: string;
};

// The API refused the plan with a message meant for the learner (Slice 5e: no curriculum;
// Slice 6b: blocked by the safety filter, or the filter unavailable).
export class PlanRefusedError extends Error {}

// The learner-facing message of a 422 or 503 refusal, or null when there is none.
async function refusal(response: Response): Promise<string | null> {
  if (response.status !== 422 && response.status !== 503) {
    return null;
  }
  const body = (await response.json().catch(() => ({}))) as { detail?: unknown };
  if (typeof body.detail === "string") {
    return body.detail;
  }
  const message = (body.detail as { message?: unknown } | undefined)?.message;
  return typeof message === "string" ? message : null;
}

// Someone revised the plan first: the learner must reload before revising again.
export class PlanConflictError extends Error {
  constructor(
    message: string,
    readonly currentVersion: number
  ) {
    super(message);
  }
}

export type PlanSummary = {
  plan_id: string;
  subject_id: string;
  goal: string;
  status: string;
  created_at: string;
};

export type PlanPage = {
  plans: PlanSummary[];
  next_cursor: string | null;
};

export type TopicProgress = {
  topic_id: string;
  status: ProgressStatus;
  updated_at: string;
};

const API_URL = "http://localhost:8000";
const LEARNER_KEY = "learnerId";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

// An anonymous ID for this browser: it identifies the learner's plans, it is not a sign-in.
export function learnerId(): string {
  const stored = localStorage.getItem(LEARNER_KEY);
  if (stored && UUID.test(stored)) {
    return stored;
  }
  const created = crypto.randomUUID();
  localStorage.setItem(LEARNER_KEY, created);
  return created;
}

export async function createPlan(request: CreatePlanRequest): Promise<Plan> {
  const response = await fetch(`${API_URL}/plans`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId() },
    body: JSON.stringify(request)
  });
  const refused = await refusal(response);
  if (refused) {
    throw new PlanRefusedError(refused);
  }
  if (!response.ok) {
    throw new Error("Unable to create the study plan");
  }
  return response.json() as Promise<Plan>;
}

export async function getPlan(planId: string): Promise<Plan> {
  const response = await fetch(`${API_URL}/plans/${planId}`);
  if (!response.ok) {
    throw new Error("Unable to retrieve the study plan");
  }
  return response.json() as Promise<Plan>;
}

export async function listSubjects(): Promise<Subject[]> {
  const response = await fetch(`${API_URL}/subjects`);
  if (!response.ok) {
    throw new Error("Unable to load the subjects");
  }
  return response.json() as Promise<Subject[]>;
}

export async function listPlans(cursor?: string): Promise<PlanPage> {
  const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  const response = await fetch(`${API_URL}/plans${query}`, {
    headers: { "X-Learner-Id": learnerId() }
  });
  if (!response.ok) {
    throw new Error("Unable to load your plans");
  }
  return response.json() as Promise<PlanPage>;
}

export async function recordProgress(
  planId: string,
  topicId: string,
  status: ProgressStatus
): Promise<TopicProgress> {
  const response = await fetch(`${API_URL}/plans/${planId}/progress/${topicId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId() },
    body: JSON.stringify({ status })
  });
  if (!response.ok) {
    throw new Error("Unable to save your progress");
  }
  return response.json() as Promise<TopicProgress>;
}

export type Reaction = "good" | "too_hard" | "not_now";

export type NextActivity = {
  plan_complete: boolean;
  topic_id: string | null;
  title: string | null;
  reason: string | null;
  minutes: number | null;
  source: "agent" | "fallback" | "rules";
  fallback_reason: string | null;
  memory_records_used: number;
  memory_status: string;
  provider: string;
  model_id: string;
  prompt_version: string;
  latency_ms: number;
  input_tokens: number | null;
  output_tokens: number | null;
  model_turns: number | null;
};

export async function suggestNextActivity(planId: string): Promise<NextActivity> {
  const response = await fetch(`${API_URL}/plans/${planId}/next-activity`, {
    method: "POST",
    headers: { "X-Learner-Id": learnerId() }
  });
  if (!response.ok) {
    throw new Error("Unable to suggest an activity");
  }
  return response.json() as Promise<NextActivity>;
}

export async function sendFeedback(
  planId: string,
  topicId: string,
  reaction: Reaction,
  note?: string
): Promise<{ remembered: boolean }> {
  const trimmed = note?.trim();
  const response = await fetch(`${API_URL}/plans/${planId}/next-activity/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId() },
    body: JSON.stringify({ topic_id: topicId, reaction, ...(trimmed ? { note: trimmed } : {}) })
  });
  const refused = await refusal(response);
  if (refused) {
    throw new PlanRefusedError(refused);
  }
  if (!response.ok) {
    throw new Error("Unable to send your reaction");
  }
  return response.json() as Promise<{ remembered: boolean }>;
}

// Erases what the agent remembers about this browser's learner; plans and progress stay.
export async function forgetMe(): Promise<void> {
  const response = await fetch(`${API_URL}/learner/memory`, {
    method: "DELETE",
    headers: { "X-Learner-Id": learnerId() }
  });
  if (!response.ok) {
    throw new Error("Unable to forget what was remembered");
  }
}

export async function revisePlan(planId: string, request: RevisionRequest): Promise<Plan> {
  const response = await fetch(`${API_URL}/plans/${planId}/revisions`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId() },
    body: JSON.stringify(request)
  });
  if (response.status === 409) {
    const { detail } = (await response.json()) as {
      detail: { message: string; current_version: number };
    };
    throw new PlanConflictError(detail.message, detail.current_version);
  }
  const refused = await refusal(response);
  if (refused) {
    throw new PlanRefusedError(refused);
  }
  if (!response.ok) {
    throw new Error("Unable to revise the plan");
  }
  return response.json() as Promise<Plan>;
}

export async function listVersions(planId: string): Promise<PlanVersionSummary[]> {
  const response = await fetch(`${API_URL}/plans/${planId}/versions`);
  if (!response.ok) {
    throw new Error("Unable to load the version history");
  }
  return response.json() as Promise<PlanVersionSummary[]>;
}

export async function getVersion(planId: string, version: number): Promise<Plan> {
  const response = await fetch(`${API_URL}/plans/${planId}/versions/${version}`);
  if (!response.ok) {
    throw new Error("Unable to load that version");
  }
  return response.json() as Promise<Plan>;
}

// --- Slice 5b: the GitHub study log, posted only after the learner approves it ---------------

export type StudyLogStatus =
  | "awaiting_approval"
  | "rejected"
  | "expired"
  | "sending"
  | "sent"
  | "failed"
  | "unknown";

export type StudyLogEvent = {
  sequence: number;
  type: string;
  at: string;
  actor: string;
  content_sha256: string;
  github_status: number | null;
  issue_number: number | null;
  reason: string | null;
};

export type StudyLog = {
  log_id: string;
  plan_id: string;
  repository: string;
  status: StudyLogStatus;
  title: string;
  body: string;
  content_sha256: string;
  source: "agent" | "template";
  fallback_reason: string | null;
  provider: string;
  model_id: string;
  prompt_version: string;
  created_at: string;
  expires_at: string;
  sending_at: string | null;
  issue_number: number | null;
  issue_url: string | null;
  failure_reason: string | null;
  retryable: boolean;
  events: StudyLogEvent[];
};

// A refused or failed study log request; it may carry the log to show and how long to wait.
export class StudyLogError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly log: StudyLog | null,
    readonly retryAfter: number | null
  ) {
    super(message);
  }
}

async function studyLogRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_URL}/plans/${path}`, {
    ...init,
    headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), "X-Learner-Id": learnerId() }
  });
  if (response.ok) {
    return response.json() as Promise<T>;
  }
  const payload = (await response.json().catch(() => ({}))) as { detail?: unknown };
  const detail = payload.detail;
  if (typeof detail === "string") {
    throw new StudyLogError(detail, response.status, null, null);
  }
  const known = detail as { message?: string; log?: StudyLog; retry_after?: number } | undefined;
  const message = typeof known?.message === "string" ? known.message : "The study log request failed.";
  throw new StudyLogError(message, response.status, known?.log ?? null, known?.retry_after ?? null);
}

export function draftStudyLog(planId: string, note?: string): Promise<StudyLog> {
  const trimmed = note?.trim();
  return studyLogRequest(`${planId}/study-logs`, {
    method: "POST",
    body: JSON.stringify(trimmed ? { note: trimmed } : {})
  });
}

export function decideStudyLog(
  planId: string,
  log: StudyLog,
  decision: "approve" | "reject"
): Promise<StudyLog> {
  return studyLogRequest(`${planId}/study-logs/${log.log_id}/decision`, {
    method: "POST",
    body: JSON.stringify({ decision, content_sha256: log.content_sha256 })
  });
}

export function retryStudyLog(planId: string, logId: string): Promise<StudyLog> {
  return studyLogRequest(`${planId}/study-logs/${logId}/retry`, { method: "POST" });
}

export function listStudyLogs(planId: string): Promise<StudyLog[]> {
  return studyLogRequest(`${planId}/study-logs`);
}

// --- Slice 5c: the curated models, most expensive estimated plan first --------------------

export type CatalogModel = {
  model_id: string;
  label: string;
  provider: string;
  open_weights: boolean;
  default: boolean;
  input_per_million: number | null;
  output_per_million: number | null;
  estimated_plan_cost_usd: number | null;
};

export type ModelList = {
  models: CatalogModel[];
  prices_as_of: string | null;
  runs_on: "bedrock" | "fake" | "ollama";
};

export async function listModels(): Promise<ModelList> {
  const response = await fetch(`${API_URL}/models`);
  if (!response.ok) {
    throw new Error("Unable to load the models");
  }
  return response.json() as Promise<ModelList>;
}

export async function findResources(planId: string, topicId: string): Promise<TopicResources> {
  const response = await fetch(`${API_URL}/plans/${planId}/topics/${topicId}/resources`, {
    method: "POST",
    headers: { "X-Learner-Id": learnerId() }
  });
  if (!response.ok) {
    let detail = "Free resources could not be found.";
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // not JSON: keep the general message
    }
    throw new Error(detail);
  }
  return response.json() as Promise<TopicResources>;
}

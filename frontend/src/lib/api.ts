export type CreatePlanRequest = {
  subject_id: string;
  goal: string;
  weekly_minutes: number;
  target_weeks: number;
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

export type ProgressStatus = "not_started" | "in_progress" | "done";

export type PlanActivity = {
  sequence: number;
  topic_id: string;
  explanation: string | null;
  suggested_minutes: number | null;
  citations: Citation[];
  progress_status: ProgressStatus;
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
};

export type Plan = CreatePlanRequest & {
  plan_id: string;
  correlation_id: string;
  version: number;
  status: string;
  activities: PlanActivity[];
  generation: Generation | null;
  created_at: string | null;
};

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

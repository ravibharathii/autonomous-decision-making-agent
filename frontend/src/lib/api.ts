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

export type PlanActivity = {
  sequence: number;
  topic_id: string;
  explanation: string | null;
  suggested_minutes: number | null;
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
};

export type Plan = CreatePlanRequest & {
  plan_id: string;
  correlation_id: string;
  version: number;
  status: string;
  activities: PlanActivity[];
  generation: Generation | null;
};

const API_URL = "http://localhost:8000";

export async function createPlan(request: CreatePlanRequest): Promise<Plan> {
  const response = await fetch(`${API_URL}/plans`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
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

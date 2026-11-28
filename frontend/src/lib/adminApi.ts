// Admin API client (Slice 3b). The admin token is passed in by the caller on every request and
// is never stored by this module.

export type Source = {
  source_id: string;
  title: string;
  official_url: string;
  version: string;
  registered_at: string;
  current: boolean;
};

export type IngestionJob = {
  job_id: string;
  status: string;
  started_at: string;
  updated_at: string;
  statistics: Record<string, number>;
  failure_reasons: string[];
};

export type Chunk = {
  chunk_id: string;
  text: string;
  score: number;
  source_id: string;
  title: string;
  official_url: string;
  version: string;
};

export type SourceForm = {
  title: string;
  officialUrl: string;
  version: string;
  file: File;
};

export class AdminApiError extends Error {
  constructor(
    readonly status: number,
    message: string
  ) {
    super(message);
    this.name = "AdminApiError";
  }
}

const API_URL = "http://localhost:8000";

function auth(token: string) {
  return { Authorization: `Bearer ${token}` };
}

async function parse<T>(response: Response): Promise<T> {
  if (response.ok) {
    return response.json() as Promise<T>;
  }
  const body: unknown = await response.json().catch(() => null);
  const detail = (body as { detail?: unknown } | null)?.detail;
  throw new AdminApiError(
    response.status,
    typeof detail === "string" ? detail : `The request was rejected (${response.status})`
  );
}

export async function listSources(token: string, subjectId: string): Promise<Source[]> {
  const response = await fetch(`${API_URL}/admin/subjects/${subjectId}/sources`, {
    headers: auth(token)
  });
  return parse<Source[]>(response);
}

export async function uploadSource(
  token: string,
  subjectId: string,
  form: SourceForm
): Promise<Source> {
  const body = new FormData();
  body.append("title", form.title);
  body.append("official_url", form.officialUrl);
  body.append("version", form.version);
  body.append("file", form.file);
  const response = await fetch(`${API_URL}/admin/subjects/${subjectId}/sources`, {
    method: "POST",
    headers: auth(token),
    body
  });
  return parse<Source>(response);
}

export async function startIngestion(token: string): Promise<IngestionJob> {
  const response = await fetch(`${API_URL}/admin/ingestions`, {
    method: "POST",
    headers: auth(token)
  });
  return parse<IngestionJob>(response);
}

export async function listIngestions(token: string): Promise<IngestionJob[]> {
  const response = await fetch(`${API_URL}/admin/ingestions`, { headers: auth(token) });
  return parse<IngestionJob[]>(response);
}

export async function searchMaterial(
  token: string,
  subjectId: string,
  query: string,
  limit: number
): Promise<Chunk[]> {
  const response = await fetch(`${API_URL}/admin/subjects/${subjectId}/search`, {
    method: "POST",
    headers: { ...auth(token), "Content-Type": "application/json" },
    body: JSON.stringify({ query, limit })
  });
  return parse<Chunk[]>(response);
}

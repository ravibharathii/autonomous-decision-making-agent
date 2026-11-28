import { afterEach, describe, expect, it, vi } from "vitest";

import {
  AdminApiError,
  listIngestions,
  listSources,
  searchMaterial,
  startIngestion,
  uploadSource,
  type IngestionJob,
  type Source
} from "@/lib/adminApi";

const TOKEN = "admin-token-for-tests-0123456789";
const source: Source = {
  source_id: "abc",
  title: "Runtime",
  official_url: "https://docs.aws.amazon.com/runtime",
  version: "2026-11",
  registered_at: "2026-11-16T10:00:00.000Z",
  current: true
};
const job: IngestionJob = {
  job_id: "job-1",
  status: "STARTING",
  started_at: "2026-11-16T10:00:00Z",
  updated_at: "2026-11-16T10:00:00Z",
  statistics: {},
  failure_reasons: []
};

function respond(body: unknown, status = 200) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("admin API client", () => {
  it("lists a subject's sources with the admin token", async () => {
    const fetchMock = respond([source]);

    await expect(listSources(TOKEN, "aws-bedrock-agentcore")).resolves.toEqual([source]);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/admin/subjects/aws-bedrock-agentcore/sources",
      { headers: { Authorization: `Bearer ${TOKEN}` } }
    );
  });

  it("uploads a document as a multipart form", async () => {
    const fetchMock = respond(source, 201);
    const file = new File(["# Runtime"], "runtime.md", { type: "text/markdown" });

    await expect(
      uploadSource(TOKEN, "aws-bedrock-agentcore", {
        title: "Runtime",
        officialUrl: "https://docs.aws.amazon.com/runtime",
        version: "2026-11",
        file
      })
    ).resolves.toEqual(source);

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://localhost:8000/admin/subjects/aws-bedrock-agentcore/sources");
    expect(init.method).toBe("POST");
    expect(init.headers).toEqual({ Authorization: `Bearer ${TOKEN}` });
    const form = init.body as FormData;
    expect(form.get("title")).toBe("Runtime");
    expect(form.get("official_url")).toBe("https://docs.aws.amazon.com/runtime");
    expect(form.get("version")).toBe("2026-11");
    expect((form.get("file") as File).name).toBe("runtime.md");
  });

  it("starts and lists ingestion jobs", async () => {
    let fetchMock = respond(job, 202);
    await expect(startIngestion(TOKEN)).resolves.toEqual(job);
    expect(fetchMock).toHaveBeenCalledWith("http://localhost:8000/admin/ingestions", {
      method: "POST",
      headers: { Authorization: `Bearer ${TOKEN}` }
    });

    fetchMock = respond([job]);
    await expect(listIngestions(TOKEN)).resolves.toEqual([job]);
    expect(fetchMock).toHaveBeenCalledWith("http://localhost:8000/admin/ingestions", {
      headers: { Authorization: `Bearer ${TOKEN}` }
    });
  });

  it("searches a subject's material", async () => {
    const chunk = { chunk_id: "c1", text: "Runtime hosts agents.", score: 0.8, ...source };
    const fetchMock = respond([chunk]);

    await expect(searchMaterial(TOKEN, "aws-bedrock-agentcore", "runtime", 5)).resolves.toEqual([
      chunk
    ]);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/admin/subjects/aws-bedrock-agentcore/search",
      {
        method: "POST",
        headers: { Authorization: `Bearer ${TOKEN}`, "Content-Type": "application/json" },
        body: JSON.stringify({ query: "runtime", limit: 5 })
      }
    );
  });

  it("reports the API's message and status on failure", async () => {
    respond({ detail: "Admin token required" }, 401);

    const error = await listSources(TOKEN, "x").catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(AdminApiError);
    expect(error).toMatchObject({ status: 401, message: "Admin token required" });
  });

  it("reports validation errors that have no simple message", async () => {
    respond({ detail: [{ msg: "Field required" }] }, 422);

    await expect(listIngestions(TOKEN)).rejects.toMatchObject({
      status: 422,
      message: "The request was rejected (422)"
    });
  });

  it("reports an unreadable error response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("oops", { status: 500 })));

    await expect(startIngestion(TOKEN)).rejects.toMatchObject({
      status: 500,
      message: "The request was rejected (500)"
    });
  });
});

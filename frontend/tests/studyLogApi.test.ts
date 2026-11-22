import { afterEach, describe, expect, it, vi } from "vitest";

import {
  decideStudyLog,
  draftStudyLog,
  learnerId,
  listStudyLogs,
  retryStudyLog,
  StudyLogError
} from "@/lib/api";

import { draft } from "./studyLogFixtures";

function respond(body: unknown, status: number) {
  const fetchMock = vi.fn().mockImplementation(
    async () => new Response(JSON.stringify(body), { status })
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("study log API client", () => {
  it("drafts with an optional trimmed note", async () => {
    const fetchMock = respond(draft, 201);

    await expect(draftStudyLog("plan-1", "  Felt good ")).resolves.toEqual(draft);
    await draftStudyLog("plan-1", "   ");

    expect(fetchMock).toHaveBeenNthCalledWith(1, "http://localhost:8000/plans/plan-1/study-logs", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId() },
      body: JSON.stringify({ note: "Felt good" })
    });
    expect(fetchMock.mock.calls[1][1].body).toBe("{}");
  });

  it("sends the decision with the hash of the text the learner saw", async () => {
    const fetchMock = respond({ ...draft, status: "sent" }, 200);

    await expect(decideStudyLog("plan-1", draft, "approve")).resolves.toMatchObject({
      status: "sent"
    });

    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/plans/plan-1/study-logs/log-1/decision",
      {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId() },
        body: JSON.stringify({ decision: "approve", content_sha256: draft.content_sha256 })
      }
    );
  });

  it("retries and lists", async () => {
    const fetchMock = respond([draft], 200);

    await expect(listStudyLogs("plan-1")).resolves.toEqual([draft]);
    respond(draft, 200);
    await expect(retryStudyLog("plan-1", "log-1")).resolves.toEqual(draft);

    expect(fetchMock).toHaveBeenCalledWith("http://localhost:8000/plans/plan-1/study-logs", {
      headers: { "X-Learner-Id": learnerId() }
    });
  });

  it("turns a refusal into an error carrying the log and the wait", async () => {
    respond({ detail: { message: "Try again shortly.", log: draft, retry_after: 60 } }, 409);

    const failure = (await retryStudyLog("plan-1", "log-1").catch((e: unknown) => e)) as StudyLogError;

    expect(failure).toBeInstanceOf(StudyLogError);
    expect(failure.status).toBe(409);
    expect(failure.message).toBe("Try again shortly.");
    expect(failure.log).toEqual(draft);
    expect(failure.retryAfter).toBe(60);
  });

  it("reads a plain-text detail and a missing one", async () => {
    respond({ detail: "Your note can't include a link." }, 422);
    const note = (await draftStudyLog("plan-1", "x").catch((e: unknown) => e)) as StudyLogError;
    expect(note.message).toBe("Your note can't include a link.");
    expect(note.log).toBeNull();
    expect(note.retryAfter).toBeNull();

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("oops", { status: 500 })));
    const broken = (await listStudyLogs("plan-1").catch((e: unknown) => e)) as StudyLogError;
    expect(broken.message).toBe("The study log request failed.");
    expect(broken.status).toBe(500);

    respond({ detail: [{ msg: "bad" }] }, 422);
    const invalid = (await decideStudyLog("plan-1", draft, "reject").catch((e: unknown) => e)) as StudyLogError;
    expect(invalid.message).toBe("The study log request failed.");
  });
});

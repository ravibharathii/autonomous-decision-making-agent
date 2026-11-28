import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StudyLogPanel } from "@/app/study-log";
import * as api from "@/lib/api";

import { draft } from "./studyLogFixtures";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    draftStudyLog: vi.fn(),
    decideStudyLog: vi.fn(),
    retryStudyLog: vi.fn(),
    listStudyLogs: vi.fn()
  };
});

const sent: api.StudyLog = {
  ...draft,
  status: "sent",
  issue_number: 4,
  issue_url: "https://github.com/o/study-log-sandbox/issues/4",
  events: [
    ...draft.events,
    { ...draft.events[0], sequence: 2, type: "approved", actor: "learner-uuid" },
    { ...draft.events[0], sequence: 3, type: "sent", actor: "system", issue_number: 4 }
  ]
};

function failed(changes: Partial<api.StudyLog>): api.StudyLogError {
  return new api.StudyLogError("GitHub refused the study log.", 502, { ...draft, ...changes }, null);
}

async function openDraft(user: ReturnType<typeof userEvent.setup>, log = draft) {
  vi.mocked(api.draftStudyLog).mockResolvedValue(log);
  render(<StudyLogPanel planId="plan-1" />);
  await user.type(screen.getByLabelText("Note for the log (optional)"), "Felt good");
  await user.click(screen.getByRole("button", { name: "Draft study log" }));
  return screen.findByRole("region", { name: "Study log draft" });
}

beforeEach(() => {
  vi.mocked(api.draftStudyLog).mockReset();
  vi.mocked(api.decideStudyLog).mockReset();
  vi.mocked(api.retryStudyLog).mockReset();
  vi.mocked(api.listStudyLogs).mockReset();
});

describe("study log panel", () => {
  it("shows exactly what will be posted, and where, before anything is sent", async () => {
    const user = userEvent.setup();

    const preview = await openDraft(user);

    expect(api.draftStudyLog).toHaveBeenCalledWith("plan-1", "Felt good");
    expect(within(preview).getByText(/o\/study-log-sandbox/)).toBeInTheDocument();
    expect(within(preview).getByText(draft.title)).toBeInTheDocument();
    expect(within(preview).getByText(/study-log-id: log-1/)).toBeInTheDocument();
    expect(within(preview).getByText(/Expires/)).toBeInTheDocument();
    expect(within(preview).queryByText(/template/i)).not.toBeInTheDocument();
    expect(api.decideStudyLog).not.toHaveBeenCalled();
  });

  it("labels a template draft with why the agent's draft was not used", async () => {
    const user = userEvent.setup();

    const preview = await openDraft(user, {
      ...draft,
      source: "template",
      fallback_reason: "unsafe_draft"
    });

    expect(within(preview).getByText(/Written from a template/)).toHaveTextContent("unsafe_draft");
  });

  it("approves, disables the buttons while posting, then links the issue", async () => {
    const user = userEvent.setup();
    let finish: (log: api.StudyLog) => void = () => undefined;
    vi.mocked(api.decideStudyLog).mockReturnValue(new Promise((resolve) => (finish = resolve)));
    const preview = await openDraft(user);

    await user.click(within(preview).getByRole("button", { name: "Approve and post" }));

    expect(within(preview).getByRole("button", { name: "Posting…" })).toBeDisabled();
    expect(within(preview).getByRole("button", { name: "Discard" })).toBeDisabled();
    expect(api.decideStudyLog).toHaveBeenCalledWith("plan-1", draft, "approve");
    finish(sent);
    const link = await screen.findByRole("link", { name: "issue #4" });
    expect(link).toHaveAttribute("href", sent.issue_url);
  });

  it("never links a URL that is not on github.com", async () => {
    const user = userEvent.setup();
    vi.mocked(api.decideStudyLog).mockResolvedValue({
      ...sent,
      issue_url: "https://example.invalid/local/study-log-sandbox/issues/4"
    });
    const preview = await openDraft(user);

    await user.click(within(preview).getByRole("button", { name: "Approve and post" }));

    expect(await screen.findByText(/issue #4/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "issue #4" })).not.toBeInTheDocument();
    expect(screen.getByText(/example\.invalid/)).toBeInTheDocument();
  });

  it("discards a draft so it can never be posted", async () => {
    const user = userEvent.setup();
    vi.mocked(api.decideStudyLog).mockResolvedValue({ ...draft, status: "rejected" });
    const preview = await openDraft(user);

    await user.click(within(preview).getByRole("button", { name: "Discard" }));

    expect(api.decideStudyLog).toHaveBeenCalledWith("plan-1", draft, "reject");
    expect(await screen.findByText("Discarded. Nothing was posted.")).toBeInTheDocument();
  });

  it("explains a failure and offers Try again only when it can help", async () => {
    const user = userEvent.setup();
    vi.mocked(api.decideStudyLog).mockRejectedValue(
      failed({ status: "failed", failure_reason: "credential_invalid", retryable: false })
    );
    const preview = await openDraft(user);

    await user.click(within(preview).getByRole("button", { name: "Approve and post" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/token/);
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  });

  it("retries an unknown outcome, and says when to try again", async () => {
    const user = userEvent.setup();
    const unknown = { status: "unknown" as const, failure_reason: "no_answer" };
    vi.mocked(api.decideStudyLog).mockRejectedValue(failed(unknown));
    vi.mocked(api.retryStudyLog)
      .mockRejectedValueOnce(
        new api.StudyLogError("Try again shortly.", 409, { ...draft, ...unknown }, 60)
      )
      .mockResolvedValueOnce(sent);
    const preview = await openDraft(user);
    await user.click(within(preview).getByRole("button", { name: "Approve and post" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/checks first/);

    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/Try again in 60 s/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("link", { name: "issue #4" })).toBeInTheDocument();
    expect(api.retryStudyLog).toHaveBeenCalledWith("plan-1", "log-1");
  });

  it("offers Try again for a retryable failure", async () => {
    const user = userEvent.setup();
    vi.mocked(api.decideStudyLog).mockRejectedValue(
      failed({ status: "failed", failure_reason: "rate_limited", retryable: true })
    );
    const preview = await openDraft(user);

    await user.click(within(preview).getByRole("button", { name: "Approve and post" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/rate limiting/);
    expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
  });

  it("shows a draft already waiting instead of making a second one", async () => {
    const user = userEvent.setup();
    vi.mocked(api.draftStudyLog).mockRejectedValue(
      new api.StudyLogError("A study log is already waiting for your approval", 409, draft, null)
    );
    render(<StudyLogPanel planId="plan-1" />);

    await user.click(screen.getByRole("button", { name: "Draft study log" }));

    const preview = await screen.findByRole("region", { name: "Study log draft" });
    expect(within(preview).getByText(draft.title)).toBeInTheDocument();
    expect(screen.getByText(/already waiting/)).toBeInTheDocument();
  });

  it("reports a refused note or an unavailable service", async () => {
    const user = userEvent.setup();
    vi.mocked(api.draftStudyLog).mockRejectedValue(
      new api.StudyLogError("Your note can't include a link.", 422, null, null)
    );
    render(<StudyLogPanel planId="plan-1" />);
    await user.click(screen.getByRole("button", { name: "Draft study log" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your note can't include a link.");

    vi.mocked(api.draftStudyLog).mockRejectedValue(new Error("network"));
    await user.click(screen.getByRole("button", { name: "Draft study log" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be drafted");
  });

  it("reports an approval that could not be sent at all", async () => {
    const user = userEvent.setup();
    vi.mocked(api.decideStudyLog).mockRejectedValue(
      new api.StudyLogError("Posting to GitHub is not available right now", 503, null, null)
    );
    const preview = await openDraft(user);

    await user.click(within(preview).getByRole("button", { name: "Approve and post" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("not available right now");
    expect(within(preview).getByRole("button", { name: "Approve and post" })).toBeEnabled();
  });

  it("lists the history with each log's status and audit trail", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listStudyLogs)
      .mockResolvedValueOnce([sent, { ...draft, log_id: "log-2", status: "expired" }])
      .mockRejectedValueOnce(new Error("down"));
    render(<StudyLogPanel planId="plan-1" />);

    await user.click(screen.getByRole("button", { name: "Study log history" }));
    const history = await screen.findByRole("list", { name: "Study logs for this plan" });
    expect(within(history).getByText(/Posted/)).toBeInTheDocument();
    expect(within(history).getByText(/Expired/)).toBeInTheDocument();
    expect(within(history).getByText(/drafted by the agent · approved by you · sent/)).toBeInTheDocument();
    expect(within(history).getByRole("link", { name: "issue #4" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Study log history" }));
    expect(screen.queryByRole("list", { name: "Study logs for this plan" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Study log history" }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("history could not be loaded")
    );
  });

  it("words every kind of audit event", async () => {
    const user = userEvent.setup();
    const at = draft.events[0];
    const events = ["rejected", "sending", "failed", "unknown", "reconciled", "expired"].map(
      (type, index) => ({ ...at, sequence: index + 2, type, actor: "system", reason: "rate_limited" })
    );
    vi.mocked(api.listStudyLogs).mockResolvedValue([
      { ...draft, events: [{ ...at, actor: "system" }, ...events] }
    ]);
    render(<StudyLogPanel planId="plan-1" />);

    await user.click(screen.getByRole("button", { name: "Study log history" }));

    expect(
      await screen.findByText(
        "drafted from a template · discarded by you · failed (rate_limited) · not confirmed · found on GitHub · expired"
      )
    ).toBeInTheDocument();
  });

  it("drops an expired draft and says so", async () => {
    const user = userEvent.setup();
    vi.mocked(api.decideStudyLog).mockRejectedValue(
      new api.StudyLogError(
        "This draft has expired. Draft a new one.",
        410,
        { ...draft, status: "expired" },
        null
      )
    );
    const preview = await openDraft(user);

    await user.click(within(preview).getByRole("button", { name: "Approve and post" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("expired");
    expect(screen.queryByRole("region", { name: "Study log draft" })).not.toBeInTheDocument();
  });

  it("falls back safely when GitHub gave no link or no reason", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listStudyLogs).mockResolvedValue([{ ...sent, issue_url: null }]);
    vi.mocked(api.decideStudyLog).mockRejectedValue(
      failed({ status: "unknown", failure_reason: null })
    );
    const preview = await openDraft(user);

    await user.click(within(preview).getByRole("button", { name: "Approve and post" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/checks first/);
    await user.click(screen.getByRole("button", { name: "Study log history" }));

    expect(await screen.findByText("issue #4")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "issue #4" })).not.toBeInTheDocument();
  });
});


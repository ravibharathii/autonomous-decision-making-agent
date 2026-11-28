import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminPage from "@/app/admin/page";
import * as adminApi from "@/lib/adminApi";
import * as api from "@/lib/api";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, listSubjects: vi.fn() };
});
vi.mock("@/lib/adminApi", async () => {
  const actual = await vi.importActual<typeof import("@/lib/adminApi")>("@/lib/adminApi");
  return {
    ...actual,
    listSources: vi.fn(),
    uploadSource: vi.fn(),
    startIngestion: vi.fn(),
    listIngestions: vi.fn(),
    searchMaterial: vi.fn()
  };
});

const TOKEN = "admin-token-for-tests-0123456789";
const subjects: api.Subject[] = [
  { subject_id: "aws-bedrock-agentcore", display_name: "AWS Bedrock AgentCore" },
  { subject_id: "azure-ai-foundry", display_name: "Azure AI Foundry" }
];
const current: adminApi.Source = {
  source_id: "abc",
  title: "Runtime",
  official_url: "https://docs.aws.amazon.com/runtime",
  version: "2026-12",
  registered_at: "2026-11-16T11:00:00.000Z",
  current: true
};
const previous: adminApi.Source = { ...current, version: "2026-11", current: false };
const job: adminApi.IngestionJob = {
  job_id: "job-1",
  status: "COMPLETE",
  started_at: "2026-11-16T10:00:00Z",
  updated_at: "2026-11-16T10:05:00Z",
  statistics: { documents_scanned: 2, documents_indexed: 2, documents_failed: 0 },
  failure_reasons: []
};

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.mocked(api.listSubjects).mockReset().mockResolvedValue(subjects);
  vi.mocked(adminApi.listSources).mockReset().mockResolvedValue([current, previous]);
  vi.mocked(adminApi.listIngestions).mockReset().mockResolvedValue([job]);
  vi.mocked(adminApi.uploadSource).mockReset();
  vi.mocked(adminApi.startIngestion).mockReset();
  vi.mocked(adminApi.searchMaterial).mockReset();
});

async function unlock() {
  const user = userEvent.setup();
  render(<AdminPage />);
  await screen.findByRole("option", { name: "Azure AI Foundry" });
  await user.type(screen.getByLabelText("Admin token"), TOKEN);
  await user.click(screen.getByRole("button", { name: "Unlock" }));
  await screen.findByRole("heading", { name: "Sources" });
  return user;
}

describe("admin page", () => {
  it("asks for the admin token before showing anything", async () => {
    render(<AdminPage />);

    expect(screen.getByLabelText("Admin token")).toHaveAttribute("type", "password");
    expect(screen.queryByRole("heading", { name: "Sources" })).toBeNull();
    expect(adminApi.listSources).not.toHaveBeenCalled();
    await screen.findByRole("option", { name: "AWS Bedrock AgentCore" });
  });

  it("shows sources with their versions and the ingestion jobs after unlocking", async () => {
    await unlock();

    expect(adminApi.listSources).toHaveBeenCalledWith(TOKEN, "aws-bedrock-agentcore");
    const rows = within(screen.getByRole("table", { name: "Sources" })).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Runtime2026-12Current");
    expect(rows[2]).toHaveTextContent("Runtime2026-11Previous");
    expect(within(rows[1]).getByRole("link", { name: "Runtime" })).toHaveAttribute(
      "rel",
      "noopener noreferrer"
    );
    expect(screen.getByText("COMPLETE")).toBeVisible();
    expect(screen.getByText("2 scanned · 2 indexed · 0 failed")).toBeVisible();
  });

  it("accepts a token pasted with spaces or the ADMIN_TOKEN= prefix from .env.admin", async () => {
    const user = userEvent.setup();
    render(<AdminPage />);
    await screen.findByRole("option", { name: "Azure AI Foundry" });

    await user.type(screen.getByLabelText("Admin token"), `  ADMIN_TOKEN=${TOKEN} `);
    await user.click(screen.getByRole("button", { name: "Unlock" }));

    await screen.findByRole("heading", { name: "Sources" });
    expect(adminApi.listSources).toHaveBeenCalledWith(TOKEN, "aws-bedrock-agentcore");
  });

  it("keeps the token only in memory", async () => {
    await unlock();

    expect(JSON.stringify({ ...localStorage })).not.toContain(TOKEN);
    expect(JSON.stringify({ ...sessionStorage })).not.toContain(TOKEN);
  });

  it("stays locked and explains when the token is refused", async () => {
    vi.mocked(adminApi.listSources).mockRejectedValue(
      new adminApi.AdminApiError(401, "Admin token required")
    );
    const user = userEvent.setup();
    render(<AdminPage />);
    await screen.findByRole("option", { name: "Azure AI Foundry" });

    await user.type(screen.getByLabelText("Admin token"), "wrong-token");
    await user.click(screen.getByRole("button", { name: "Unlock" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The admin token was not accepted."
    );
    expect(screen.queryByRole("heading", { name: "Sources" })).toBeNull();
  });

  it("shows other unlock failures as they are", async () => {
    vi.mocked(adminApi.listSources).mockRejectedValue(
      new adminApi.AdminApiError(503, "Admin is disabled: set ADMIN_TOKEN (see .env.admin)")
    );
    const user = userEvent.setup();
    render(<AdminPage />);

    await user.type(screen.getByLabelText("Admin token"), TOKEN);
    await user.click(screen.getByRole("button", { name: "Unlock" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Admin is disabled");
  });

  it("reports a subject list that cannot be loaded", async () => {
    vi.mocked(api.listSubjects).mockRejectedValue(new Error("down"));

    render(<AdminPage />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Subjects could not be loaded. Refresh the page to try again."
    );
  });

  it("uploads a document and refreshes the sources", async () => {
    vi.mocked(adminApi.uploadSource).mockResolvedValue(current);
    const user = await unlock();
    const file = new File(["# Runtime"], "runtime.md", { type: "text/markdown" });

    await user.type(screen.getByLabelText("Title"), "Runtime");
    await user.type(screen.getByLabelText("Official URL"), "https://docs.aws.amazon.com/runtime");
    await user.type(screen.getByLabelText("Version"), "2026-12");
    await user.upload(screen.getByLabelText("Document"), file);
    await user.click(screen.getByRole("button", { name: "Upload" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Registered version 2026-12 of Runtime. Start an ingestion to index it."
    );
    expect(adminApi.uploadSource).toHaveBeenCalledWith(TOKEN, "aws-bedrock-agentcore", {
      title: "Runtime",
      officialUrl: "https://docs.aws.amazon.com/runtime",
      version: "2026-12",
      file
    });
    expect(adminApi.listSources).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText("Document")).toHaveAttribute("accept", ".md,.txt,.pdf");
  });

  it("shows why an upload was rejected", async () => {
    vi.mocked(adminApi.uploadSource).mockRejectedValue(
      new adminApi.AdminApiError(400, "The official URL must use https")
    );
    const user = await unlock();

    await user.type(screen.getByLabelText("Title"), "Runtime");
    await user.type(screen.getByLabelText("Official URL"), "http://x.example");
    await user.type(screen.getByLabelText("Version"), "1");
    await user.upload(screen.getByLabelText("Document"), new File(["x"], "a.md"));
    await user.click(screen.getByRole("button", { name: "Upload" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The official URL must use https");
  });

  it("does not upload without a document", async () => {
    await unlock();
    const document = screen.getByLabelText("Document");
    fireEvent.change(document, { target: { files: [] } });

    fireEvent.submit(document.closest("form") as HTMLFormElement);

    expect(adminApi.uploadSource).not.toHaveBeenCalled();
  });

  it("changing the subject while locked loads nothing", async () => {
    const user = userEvent.setup();
    render(<AdminPage />);
    await screen.findByRole("option", { name: "Azure AI Foundry" });

    await user.selectOptions(screen.getByLabelText("Subject"), "azure-ai-foundry");

    expect(adminApi.listSources).not.toHaveBeenCalled();
  });

  it("handles a configuration with no subjects", async () => {
    vi.mocked(api.listSubjects).mockResolvedValue([]);

    render(<AdminPage />);

    await waitFor(() => expect(api.listSubjects).toHaveBeenCalled());
    expect(screen.queryAllByRole("option")).toHaveLength(0);
  });

  it("loads the sources of the subject the administrator selects", async () => {
    const user = await unlock();

    await user.selectOptions(screen.getByLabelText("Subject"), "azure-ai-foundry");

    await waitFor(() =>
      expect(adminApi.listSources).toHaveBeenLastCalledWith(TOKEN, "azure-ai-foundry")
    );
  });

  it("starts an ingestion and refreshes job statuses", async () => {
    const started = { ...job, job_id: "job-2", status: "STARTING", statistics: {} };
    vi.mocked(adminApi.startIngestion).mockResolvedValue(started);
    const user = await unlock();
    vi.mocked(adminApi.listIngestions).mockResolvedValue([started, job]);

    await user.click(screen.getByRole("button", { name: "Start ingestion" }));

    expect(await screen.findByText("STARTING")).toBeVisible();
    expect(screen.getByText("0 scanned · 0 indexed · 0 failed")).toBeVisible();
    vi.mocked(adminApi.listIngestions).mockResolvedValue([{ ...started, status: "COMPLETE" }, job]);
    await user.click(screen.getByRole("button", { name: "Refresh status" }));
    await waitFor(() => expect(screen.queryByText("STARTING")).toBeNull());
  });

  it("shows ingestion failures and their reasons", async () => {
    vi.mocked(adminApi.listIngestions).mockResolvedValue([
      { ...job, status: "FAILED", failure_reasons: ["document too large"] }
    ]);
    await unlock();

    expect(screen.getByText("FAILED")).toBeVisible();
    expect(screen.getByText("document too large")).toBeVisible();
  });

  it("reports an ingestion that cannot start", async () => {
    vi.mocked(adminApi.startIngestion).mockRejectedValue(
      new adminApi.AdminApiError(502, "The course material service failed (AccessDeniedException)")
    );
    const user = await unlock();

    await user.click(screen.getByRole("button", { name: "Start ingestion" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("AccessDeniedException");
  });

  it("runs a test search and shows ranked chunks with their sources", async () => {
    vi.mocked(adminApi.searchMaterial).mockResolvedValue([
      {
        chunk_id: "c1",
        text: "AgentCore Runtime hosts agents.",
        score: 0.8123,
        source_id: "abc",
        title: "Runtime",
        official_url: "https://docs.aws.amazon.com/runtime",
        version: "2026-12"
      }
    ]);
    const user = await unlock();

    await user.type(screen.getByLabelText("Query"), "runtime");
    await user.click(screen.getByRole("button", { name: "Search" }));

    const results = await screen.findByRole("list", { name: "Search results" });
    expect(results).toHaveTextContent("AgentCore Runtime hosts agents.");
    expect(results).toHaveTextContent("score 0.81");
    expect(within(results).getByRole("link", { name: "Runtime (2026-12)" })).toHaveAttribute(
      "href",
      "https://docs.aws.amazon.com/runtime"
    );
    expect(adminApi.searchMaterial).toHaveBeenCalledWith(
      TOKEN,
      "aws-bedrock-agentcore",
      "runtime",
      5
    );
  });

  it("says when a search finds nothing", async () => {
    vi.mocked(adminApi.searchMaterial).mockResolvedValue([]);
    const user = await unlock();

    await user.type(screen.getByLabelText("Query"), "nothing");
    await user.click(screen.getByRole("button", { name: "Search" }));

    expect(
      await screen.findByText("No matching material. Has an ingestion completed?")
    ).toBeVisible();
  });

  it("reports a failed search", async () => {
    vi.mocked(adminApi.searchMaterial).mockRejectedValue(new Error("network down"));
    const user = await unlock();

    await user.type(screen.getByLabelText("Query"), "runtime");
    await user.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The request failed. Is the API running?"
    );
  });

  it("locks again and forgets the token", async () => {
    const user = await unlock();

    await user.click(screen.getByRole("button", { name: "Lock" }));

    expect(screen.queryByRole("heading", { name: "Sources" })).toBeNull();
    expect(screen.getByLabelText("Admin token")).toHaveValue("");
  });
});

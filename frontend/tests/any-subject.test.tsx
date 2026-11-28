import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import Page from "@/app/page";
import * as api from "@/lib/api";

import { models } from "./modelFixtures";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    createPlan: vi.fn(),
    getPlan: vi.fn(),
    listSubjects: vi.fn(),
    listPlans: vi.fn(),
    listModels: vi.fn()
  };
});

const generatedPlan: api.Plan = {
  plan_id: "plan-g",
  correlation_id: "c",
  version: 1,
  status: "active",
  subject_id: "generated-1",
  goal: "Do some practice projects",
  weekly_minutes: 300,
  target_weeks: 4,
  activities: [
    { sequence: 1, topic_id: "foundations", explanation: "Start here.", suggested_minutes: 600, citations: [], updates: [], progress_status: "not_started" }
  ],
  generation: null,
  created_at: "2026-11-22T10:00:00.000Z",
  latest_version: 1,
  reason: null,
  what_changed: null,
  topics: [{ topic_id: "foundations", title: "Foundations of Kubernetes operators", prerequisites: [] }],
  subject_topic_count: 5,
  curriculum: {
    source: "generated",
    subject_name: "Kubernetes operators",
    generator_model: "deterministic-curriculum-v1",
    method: "deterministic",
    attempts: 1
  }
};

beforeEach(() => {
  localStorage.clear();
  vi.mocked(api.listSubjects).mockResolvedValue([
    { subject_id: "aws-bedrock-agentcore", display_name: "AWS Bedrock AgentCore" }
  ]);
  vi.mocked(api.listPlans).mockResolvedValue({
    plans: [{ plan_id: "old", subject_id: "generated-9", goal: "Old goal", status: "active", created_at: "2026-11-21T10:00:00.000Z" }],
    next_cursor: null
  });
  vi.mocked(api.listModels).mockResolvedValue(models);
});

async function typeSubject(name: string) {
  const user = userEvent.setup();
  render(<Page />);
  await user.selectOptions(await screen.findByLabelText("Subject"), "Another subject…");
  await user.type(screen.getByLabelText("Your subject"), name);
  await user.clear(screen.getByLabelText("Learning goal"));
  await user.type(screen.getByLabelText("Learning goal"), "Do some practice projects");
  return user;
}

describe("another subject", () => {
  it("sends the typed subject and shows the generated label, with no sources", async () => {
    vi.mocked(api.createPlan).mockResolvedValue(generatedPlan);
    const user = await typeSubject("Kubernetes operators");

    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(await screen.findByText("AI-generated topics, no approved course material")).toBeVisible();
    expect(screen.getByText("Subject: Kubernetes operators")).toBeVisible();
    expect(screen.getByText("Foundations of Kubernetes operators")).toBeVisible();
    expect(screen.queryByText("No course material cited")).not.toBeInTheDocument();
    const call = vi.mocked(api.createPlan).mock.calls[0][0];
    expect(call.subject_name).toBe("Kubernetes operators");
    expect(call).not.toHaveProperty("subject_id");
    const list = screen.getByRole("list", { name: "My plans" });
    expect(within(list).getAllByText(/AI-generated subject/)).toHaveLength(2);
  });

  it("keeps the learner's choice when the subjects load after it", async () => {
    let loaded: (value: api.Subject[]) => void = () => undefined;
    vi.mocked(api.listSubjects).mockReturnValue(new Promise((resolve) => (loaded = resolve)));
    const user = userEvent.setup();
    render(<Page />);

    await user.selectOptions(screen.getByLabelText("Subject"), "Another subject…");
    loaded([{ subject_id: "aws-bedrock-agentcore", display_name: "AWS Bedrock AgentCore" }]);

    expect(await screen.findByRole("option", { name: "AWS Bedrock AgentCore" })).toBeInTheDocument();
    expect(screen.getByLabelText("Your subject")).toBeVisible();
  });

  it("checks the subject before sending it", async () => {
    const user = await typeSubject("a/b");

    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(screen.getByText(/letters, digits/)).toBeVisible();
    expect(api.createPlan).not.toHaveBeenCalled();
  });
});

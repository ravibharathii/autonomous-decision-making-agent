import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import Page from "@/app/page";
import * as api from "@/lib/api";


vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, createPlan: vi.fn(), getPlan: vi.fn(), listSubjects: vi.fn() };
});

const plan: api.Plan = {
  plan_id: "plan-1",
  correlation_id: "correlation-1",
  version: 1,
  status: "active",
  subject_id: "aws-bedrock-agentcore",
  goal: "Deploy a working AgentCore agent",
  weekly_minutes: 300,
  target_weeks: 8,
  activities: [
    { sequence: 1, topic_id: "agent-fundamentals", explanation: null, suggested_minutes: null, citations: [] },
    { sequence: 2, topic_id: "strands-fundamentals", explanation: null, suggested_minutes: null, citations: [] }
  ],
  generation: null
};

const generation: api.Generation = {
  source: "agent",
  provider: "fake",
  model_id: "fake-explainer-v1",
  prompt_version: "plan_explainer_v1",
  latency_ms: 3,
  input_tokens: 0,
  output_tokens: 0,
  fallback_reason: null,
  searches: 1,
  model_turns: null
};

const subjects: api.Subject[] = [
  { subject_id: "aws-bedrock-agentcore", display_name: "AWS Bedrock AgentCore" },
  { subject_id: "azure-ai-foundry", display_name: "Azure AI Foundry" }
];

beforeEach(() => {
  localStorage.clear();
  vi.mocked(api.createPlan).mockReset();
  vi.mocked(api.getPlan).mockReset();
  vi.mocked(api.listSubjects).mockReset().mockResolvedValue(subjects);
});

describe("study planner page", () => {
  it("submits the learner constraints and displays the created plan", async () => {
    vi.mocked(api.createPlan).mockResolvedValue(plan);
    const user = userEvent.setup();
    render(<Page />);

    await user.clear(screen.getByLabelText("Learning goal"));
    await user.type(screen.getByLabelText("Learning goal"), plan.goal);
    await user.clear(screen.getByLabelText("Minutes per week"));
    await user.type(screen.getByLabelText("Minutes per week"), "300");
    await user.clear(screen.getByLabelText("Target weeks"));
    await user.type(screen.getByLabelText("Target weeks"), "8");
    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(await screen.findByRole("heading", { name: "Your study plan" })).toBeVisible();
    expect(screen.getByText("Agent Fundamentals")).toBeVisible();
    expect(screen.getByText("Strands Fundamentals")).toBeVisible();
    expect(api.createPlan).toHaveBeenCalledWith({
      subject_id: "aws-bedrock-agentcore",
      goal: plan.goal,
      weekly_minutes: 300,
      target_weeks: 8
    });
    expect(localStorage.getItem("activePlanId")).toBe("plan-1");
  });

  it("shows a useful error when plan creation fails", async () => {
    vi.mocked(api.createPlan).mockRejectedValue(new Error("service unavailable"));
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByRole("option", { name: "AWS Bedrock AgentCore" });

    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The plan could not be created. Please try again."
    );
  });

  it("restores the active plan after a refresh", async () => {
    localStorage.setItem("activePlanId", "plan-1");
    vi.mocked(api.getPlan).mockResolvedValue(plan);

    render(<Page />);

    expect(await screen.findByRole("heading", { name: "Your study plan" })).toBeVisible();
    expect(api.getPlan).toHaveBeenCalledWith("plan-1");
    expect(screen.queryByText(/Explained by|Baseline plan/)).toBeNull();
  });

  it("shows a useful error when the saved plan cannot be restored", async () => {
    localStorage.setItem("activePlanId", "missing");
    vi.mocked(api.getPlan).mockRejectedValue(new Error("not found"));

    render(<Page />);

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "The saved plan could not be loaded. Create a new plan."
      )
    );
  });

  it("offers every configured subject and plans the one the learner selects", async () => {
    const azurePlan: api.Plan = {
      ...plan,
      subject_id: "azure-ai-foundry",
      activities: [
        { sequence: 1, topic_id: "foundry-projects", explanation: null, suggested_minutes: null, citations: [] }
      ]
    };
    vi.mocked(api.createPlan).mockResolvedValue(azurePlan);
    const user = userEvent.setup();
    render(<Page />);

    const subject = screen.getByRole("combobox", { name: "Subject" });
    await screen.findByRole("option", { name: "Azure AI Foundry" });
    expect(subject).toBeEnabled();
    expect(subject).toHaveValue("aws-bedrock-agentcore");
    await user.selectOptions(subject, "azure-ai-foundry");
    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(await screen.findByText("Foundry Projects")).toBeVisible();
    expect(screen.getByText("Subject: Azure AI Foundry")).toBeVisible();
    expect(api.createPlan).toHaveBeenCalledWith(
      expect.objectContaining({ subject_id: "azure-ai-foundry" })
    );
  });

  it("resets the displayed plan when the learner changes the subject", async () => {
    vi.mocked(api.createPlan).mockResolvedValue(plan);
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByRole("option", { name: "Azure AI Foundry" });
    await user.click(screen.getByRole("button", { name: "Create study plan" }));
    expect(await screen.findByRole("heading", { name: "Your study plan" })).toBeVisible();

    await user.selectOptions(screen.getByRole("combobox", { name: "Subject" }), "azure-ai-foundry");

    expect(screen.queryByRole("heading", { name: "Your study plan" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Your plan will appear here" })).toBeVisible();
    expect(localStorage.getItem("activePlanId")).toBeNull();
  });

  it("clears a previous error when the learner changes the subject", async () => {
    vi.mocked(api.createPlan).mockRejectedValue(new Error("service unavailable"));
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByRole("option", { name: "Azure AI Foundry" });
    await user.click(screen.getByRole("button", { name: "Create study plan" }));
    expect(await screen.findByRole("alert")).toBeVisible();

    await user.selectOptions(screen.getByRole("combobox", { name: "Subject" }), "azure-ai-foundry");

    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("locks the subject while a plan is being created", async () => {
    let finish: (created: api.Plan) => void = () => undefined;
    vi.mocked(api.createPlan).mockReturnValue(
      new Promise<api.Plan>((resolve) => {
        finish = resolve;
      })
    );
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByRole("option", { name: "Azure AI Foundry" });

    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(screen.getByRole("combobox", { name: "Subject" })).toBeDisabled();
    finish(plan);
    expect(await screen.findByRole("heading", { name: "Your study plan" })).toBeVisible();
    expect(screen.getByRole("combobox", { name: "Subject" })).toBeEnabled();
  });

  it("shows the stored subject identifier when it is not a listed subject", async () => {
    localStorage.setItem("activePlanId", "plan-1");
    vi.mocked(api.getPlan).mockResolvedValue({ ...plan, subject_id: "retired-subject" });

    render(<Page />);

    expect(await screen.findByText("Subject: retired-subject")).toBeVisible();
  });

  it("blocks plan creation when the subjects cannot be loaded", async () => {
    vi.mocked(api.listSubjects).mockRejectedValue(new Error("unavailable"));

    render(<Page />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Subjects could not be loaded. Refresh the page to try again."
    );
    expect(screen.getByRole("button", { name: "Create study plan" })).toBeDisabled();
  });

  it("keeps plan creation disabled when no subjects are configured", async () => {
    vi.mocked(api.listSubjects).mockResolvedValue([]);

    render(<Page />);

    await waitFor(() => expect(api.listSubjects).toHaveBeenCalled());
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Create study plan" })).toBeDisabled();
  });

  it("shows agent explanations, suggested minutes, and which model produced them", async () => {
    localStorage.setItem("activePlanId", "plan-1");
    vi.mocked(api.getPlan).mockResolvedValue({
      ...plan,
      activities: [
        {
          sequence: 1,
          topic_id: "agent-fundamentals",
          explanation: "Start here to learn how agents decide.",
          suggested_minutes: 480,
          citations: []
        }
      ],
      generation
    });

    render(<Page />);

    expect(await screen.findByText("Start here to learn how agents decide.")).toBeVisible();
    expect(screen.getByText("480 min")).toBeVisible();
    expect(screen.getByText("Explained by fake · fake-explainer-v1")).toBeVisible();
  });

  it("shows each activity's cited sources as safe links to the official page", async () => {
    localStorage.setItem("activePlanId", "plan-1");
    vi.mocked(api.getPlan).mockResolvedValue({
      ...plan,
      activities: [
        {
          sequence: 1,
          topic_id: "agent-fundamentals",
          explanation: "Start with the runtime.",
          suggested_minutes: 300,
          citations: [
            {
              chunk_id: "c1",
              source_id: "s1",
              title: "AgentCore Runtime",
              official_url: "https://docs.aws.amazon.com/runtime",
              version: "2026-11"
            },
            {
              chunk_id: "c2",
              source_id: "s2",
              title: "Unsafe link",
              official_url: "javascript:alert(1)",
              version: "1"
            }
          ]
        },
        {
          sequence: 2,
          topic_id: "strands-fundamentals",
          explanation: "Then learn Strands.",
          suggested_minutes: 180,
          citations: []
        }
      ],
      generation
    });

    render(<Page />);

    const sources = await screen.findByRole("list", { name: "Sources for Agent Fundamentals" });
    const link = within(sources).getByRole("link", { name: "AgentCore Runtime (2026-11)" });
    expect(link).toHaveAttribute("href", "https://docs.aws.amazon.com/runtime");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(within(sources).queryByRole("link", { name: /Unsafe link/ })).toBeNull();
    expect(within(sources).getByText("Unsafe link (1)")).toBeVisible();
    expect(screen.getByText("No course material cited")).toBeVisible();
  });

  it("labels a baseline plan when the agent was unavailable", async () => {
    localStorage.setItem("activePlanId", "plan-1");
    vi.mocked(api.getPlan).mockResolvedValue({
      ...plan,
      generation: { ...generation, source: "baseline", fallback_reason: "timeout" }
    });

    render(<Page />);

    expect(await screen.findByText("Baseline plan — agent unavailable")).toBeVisible();
    expect(screen.queryByText(/ min$/)).toBeNull();
  });

  it("renders model text as plain text, never as markup", async () => {
    localStorage.setItem("activePlanId", "plan-1");
    const markup = '<img src="x" onerror="alert(1)">';
    vi.mocked(api.getPlan).mockResolvedValue({
      ...plan,
      activities: [
        { sequence: 1, topic_id: "agent-fundamentals", explanation: markup, suggested_minutes: 5, citations: [] }
      ],
      generation
    });

    const { container } = render(<Page />);

    expect(await screen.findByText(markup)).toBeVisible();
    expect(container.querySelector("img")).toBeNull();
  });

  it("limits the learning goal to 500 characters", () => {
    render(<Page />);

    expect(screen.getByLabelText("Learning goal")).toHaveAttribute("maxLength", "500");
  });
});

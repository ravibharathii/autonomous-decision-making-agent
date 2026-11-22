import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import Page from "@/app/page";
import * as api from "@/lib/api";


vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    createPlan: vi.fn(),
    getPlan: vi.fn(),
    listSubjects: vi.fn(),
    listPlans: vi.fn(),
    recordProgress: vi.fn()
  };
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
    { sequence: 1, topic_id: "agent-fundamentals", explanation: null, suggested_minutes: null, citations: [], progress_status: "not_started" },
    { sequence: 2, topic_id: "strands-fundamentals", explanation: null, suggested_minutes: null, citations: [], progress_status: "not_started" }
  ],
  generation: null,
  created_at: "2026-11-21T10:00:00.000Z"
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

const summary: api.PlanSummary = {
  plan_id: "plan-1",
  subject_id: "aws-bedrock-agentcore",
  goal: "Deploy a working AgentCore agent",
  status: "active",
  created_at: "2026-11-21T10:00:00.000Z"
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
  vi.mocked(api.listPlans).mockReset().mockResolvedValue({ plans: [], next_cursor: null });
  vi.mocked(api.recordProgress).mockReset();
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
        { sequence: 1, topic_id: "foundry-projects", explanation: null, suggested_minutes: null, citations: [], progress_status: "not_started" }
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
          citations: [],
          progress_status: "not_started"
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
          ],
          progress_status: "not_started"
        },
        {
          sequence: 2,
          topic_id: "strands-fundamentals",
          explanation: "Then learn Strands.",
          suggested_minutes: 180,
          citations: [],
          progress_status: "not_started"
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
        { sequence: 1, topic_id: "agent-fundamentals", explanation: markup, suggested_minutes: 5, citations: [], progress_status: "not_started" }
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

  it("lists this browser's plans and opens one", async () => {
    vi.mocked(api.listPlans).mockResolvedValue({
      plans: [
        { ...summary, plan_id: "plan-2", goal: "Newer goal" },
        { ...summary, subject_id: "azure-ai-foundry" }
      ],
      next_cursor: null
    });
    vi.mocked(api.getPlan).mockResolvedValue(plan);
    const user = userEvent.setup();
    render(<Page />);

    const list = await screen.findByRole("list", { name: "My plans" });
    const entries = within(list).getAllByRole("button");
    expect(entries.map((entry) => entry.textContent)).toEqual([
      expect.stringContaining("Newer goal"),
      expect.stringContaining("Azure AI Foundry")
    ]);
    expect(screen.getByText(/not a sign-in/)).toBeVisible();

    await user.click(entries[1]);

    expect(await screen.findByRole("heading", { name: "Your study plan" })).toBeVisible();
    expect(api.getPlan).toHaveBeenCalledWith("plan-1");
    expect(localStorage.getItem("activePlanId")).toBe("plan-1");
  });

  it("says when there are no plans yet", async () => {
    render(<Page />);

    expect(await screen.findByText("No plans yet")).toBeVisible();
  });

  it("shows a plan just created in My plans before the list catches up", async () => {
    vi.mocked(api.createPlan).mockResolvedValue(plan);
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByText("No plans yet");

    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    const list = await screen.findByRole("list", { name: "My plans" });
    expect(within(list).getByRole("button", { name: /Deploy a working AgentCore agent/ })).toBeVisible();
  });

  it("does not list a created plan twice", async () => {
    vi.mocked(api.listPlans).mockResolvedValue({ plans: [summary], next_cursor: null });
    vi.mocked(api.createPlan).mockResolvedValue(plan);
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByRole("list", { name: "My plans" });

    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    await screen.findByRole("heading", { name: "Your study plan" });
    const list = screen.getByRole("list", { name: "My plans" });
    expect(within(list).getAllByRole("button")).toHaveLength(1);
  });

  it("loads more plans with the cursor", async () => {
    vi.mocked(api.listPlans)
      .mockResolvedValueOnce({ plans: [summary], next_cursor: "next" })
      .mockResolvedValueOnce({ plans: [{ ...summary, plan_id: "plan-0", goal: "Oldest" }], next_cursor: null });
    const user = userEvent.setup();
    render(<Page />);

    await user.click(await screen.findByRole("button", { name: "Show more plans" }));

    expect(await screen.findByRole("button", { name: /Oldest/ })).toBeVisible();
    expect(api.listPlans).toHaveBeenLastCalledWith("next");
    expect(screen.queryByRole("button", { name: "Show more plans" })).toBeNull();
  });

  it("shows a useful error when the plans cannot be listed", async () => {
    vi.mocked(api.listPlans).mockRejectedValue(new Error("unavailable"));
    render(<Page />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your plans could not be loaded. Refresh the page to try again."
    );
  });

  it("shows a useful error when a listed plan cannot be opened", async () => {
    vi.mocked(api.listPlans).mockResolvedValue({ plans: [summary], next_cursor: null });
    vi.mocked(api.getPlan).mockRejectedValue(new Error("not found"));
    const user = userEvent.setup();
    render(<Page />);

    await user.click(await screen.findByRole("button", { name: /Deploy a working AgentCore agent/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That plan could not be opened.");
  });

  it("records progress per topic and shows how many topics are done", async () => {
    localStorage.setItem("activePlanId", "plan-1");
    vi.mocked(api.getPlan).mockResolvedValue({
      ...plan,
      activities: [
        { ...plan.activities[0], progress_status: "done" },
        plan.activities[1]
      ]
    });
    vi.mocked(api.recordProgress).mockResolvedValue({
      topic_id: "strands-fundamentals",
      status: "done",
      updated_at: "t"
    });
    const user = userEvent.setup();
    render(<Page />);

    expect(await screen.findByText("1 of 2 topics done")).toBeVisible();
    expect(screen.getByLabelText("Progress for Agent Fundamentals")).toHaveValue("done");

    await user.selectOptions(screen.getByLabelText("Progress for Strands Fundamentals"), "done");

    expect(api.recordProgress).toHaveBeenCalledWith("plan-1", "strands-fundamentals", "done");
    expect(await screen.findByText("2 of 2 topics done")).toBeVisible();
  });

  it("puts the status back and explains when progress cannot be saved", async () => {
    localStorage.setItem("activePlanId", "plan-1");
    vi.mocked(api.getPlan).mockResolvedValue(plan);
    vi.mocked(api.recordProgress).mockRejectedValue(new Error("unavailable"));
    const user = userEvent.setup();
    render(<Page />);
    const control = await screen.findByLabelText("Progress for Agent Fundamentals");

    await user.selectOptions(control, "in_progress");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your progress could not be saved. Please try again."
    );
    expect(control).toHaveValue("not_started");
    expect(screen.getByText("0 of 2 topics done")).toBeVisible();
  });

  it("keeps a plan created while the list was loading, without duplicating it", async () => {
    let resolveList: (page: api.PlanPage) => void = () => undefined;
    vi.mocked(api.listPlans).mockReturnValue(new Promise((resolve) => (resolveList = resolve)));
    vi.mocked(api.createPlan).mockResolvedValue(plan);
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByRole("option", { name: "AWS Bedrock AgentCore" });

    await user.click(screen.getByRole("button", { name: "Create study plan" }));
    await screen.findByRole("heading", { name: "Your study plan" });
    resolveList({ plans: [summary, { ...summary, plan_id: "plan-0", goal: "Older" }], next_cursor: null });

    const list = await screen.findByRole("list", { name: "My plans" });
    await waitFor(() => expect(within(list).getAllByRole("button")).toHaveLength(2));
  });

  it("shows a useful error when more plans cannot be loaded", async () => {
    vi.mocked(api.listPlans)
      .mockResolvedValueOnce({ plans: [summary], next_cursor: "next" })
      .mockRejectedValueOnce(new Error("unavailable"));
    const user = userEvent.setup();
    render(<Page />);

    await user.click(await screen.findByRole("button", { name: "Show more plans" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Your plans could not be loaded.");
  });

  it("lists a plan without a creation time without a date", async () => {
    vi.mocked(api.createPlan).mockResolvedValue({ ...plan, created_at: null });
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByText("No plans yet");

    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    const list = await screen.findByRole("list", { name: "My plans" });
    expect(within(list).getByRole("button").textContent).toBe(
      "Deploy a working AgentCore agentAWS Bedrock AgentCore"
    );
  });

  it("leaves the screen alone when a failed save returns after the learner moved on", async () => {
    localStorage.setItem("activePlanId", "plan-1");
    vi.mocked(api.getPlan).mockResolvedValue(plan);
    let rejectSave: (reason: Error) => void = () => undefined;
    vi.mocked(api.recordProgress).mockReturnValue(new Promise((_, reject) => (rejectSave = reject)));
    const user = userEvent.setup();
    render(<Page />);

    await user.selectOptions(await screen.findByLabelText("Progress for Agent Fundamentals"), "done");
    await user.selectOptions(screen.getByRole("combobox", { name: "Subject" }), "azure-ai-foundry");
    rejectSave(new Error("unavailable"));

    expect(await screen.findByRole("alert")).toHaveTextContent("Your progress could not be saved.");
    expect(screen.queryByRole("heading", { name: "Your study plan" })).toBeNull();
  });
});

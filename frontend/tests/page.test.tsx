import { StrictMode } from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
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
    recordProgress: vi.fn(),
    suggestNextActivity: vi.fn(),
    sendFeedback: vi.fn(),
    forgetMe: vi.fn(),
    revisePlan: vi.fn(),
    listVersions: vi.fn(),
    getVersion: vi.fn(),
    listModels: vi.fn()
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
    { sequence: 1, topic_id: "agent-fundamentals", explanation: null, suggested_minutes: null, citations: [], updates: [], progress_status: "not_started" },
    { sequence: 2, topic_id: "strands-fundamentals", explanation: null, suggested_minutes: null, citations: [], updates: [], progress_status: "not_started" }
  ],
  generation: null,
  created_at: "2026-11-21T10:00:00.000Z",
  latest_version: 1,
  reason: null,
  what_changed: null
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

const next: api.NextActivity = {
  plan_complete: false,
  topic_id: "strands-fundamentals",
  title: "Strands Fundamentals",
  reason: "Agent Fundamentals is done, so this is your next step.",
  minutes: 45,
  source: "agent",
  fallback_reason: null,
  memory_records_used: 0,
  memory_status: "ok",
  provider: "fake",
  model_id: "fake-chooser-v1",
  prompt_version: "next_activity_v1",
  latency_ms: 2,
  input_tokens: 0,
  output_tokens: 0,
  model_turns: null
};

const revised: api.Plan = {
  ...plan,
  version: 2,
  latest_version: 2,
  weekly_minutes: 120,
  reason: "Less time now",
  correlation_id: "correlation-2",
  activities: plan.activities.map((a) => ({ ...a, suggested_minutes: 480 })),
  what_changed: {
    constraints: [{ field: "weekly_minutes", before: "300", after: "120" }],
    topics: [{ topic_id: "strands-fundamentals", before: 1200, after: 480 }],
    frozen_topics: ["agent-fundamentals"]
  }
};

const history: api.PlanVersionSummary[] = [
  // A plan from before Slice 4a has no creation time.
  { version: 1, created_at: null, reason: null, weekly_minutes: 300, target_weeks: 8, goal: plan.goal },
  { version: 2, created_at: "2026-11-21T11:00:00.000Z", reason: "Less time now", weekly_minutes: 120, target_weeks: 8, goal: plan.goal }
];

async function openWithPlan() {
  localStorage.setItem("activePlanId", plan.plan_id);
  vi.mocked(api.getPlan).mockResolvedValue(plan);
  const user = userEvent.setup();
  render(<Page />);
  await screen.findByText("Your study plan");
  return user;
}

async function askForNext(user: ReturnType<typeof userEvent.setup>, answer: api.NextActivity = next) {
  vi.mocked(api.suggestNextActivity).mockResolvedValue(answer);
  await user.click(screen.getByRole("button", { name: "What should I study next?" }));
  return screen.findByRole("region", { name: "Suggested next activity" });
}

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
  vi.mocked(api.suggestNextActivity).mockReset();
  vi.mocked(api.sendFeedback).mockReset();
  vi.mocked(api.forgetMe).mockReset();
  vi.mocked(api.revisePlan).mockReset();
  vi.mocked(api.listVersions).mockReset();
  vi.mocked(api.getVersion).mockReset();
  vi.mocked(api.listModels).mockReset().mockResolvedValue(models);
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
      target_weeks: 8,
      model_id: "us.anthropic.claude-haiku-4-5-20251001-v1:0"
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
        { sequence: 1, topic_id: "foundry-projects", explanation: null, suggested_minutes: null, citations: [], updates: [], progress_status: "not_started" }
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

  it("offers only another subject, and waits for a choice, when none are configured", async () => {
    vi.mocked(api.listSubjects).mockResolvedValue([]);

    render(<Page />);

    await waitFor(() => expect(api.listSubjects).toHaveBeenCalled());
    const options = within(screen.getByLabelText("Subject")).queryAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual(["Another subject…"]);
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
          updates: [],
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
          updates: [],
          progress_status: "not_started"
        },
        {
          sequence: 2,
          topic_id: "strands-fundamentals",
          explanation: "Then learn Strands.",
          suggested_minutes: 180,
          citations: [],
          updates: [],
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
        { sequence: 1, topic_id: "agent-fundamentals", explanation: markup, suggested_minutes: 5, citations: [], updates: [], progress_status: "not_started" }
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

  it("suggests one next activity with its reason and time", async () => {
    const user = await openWithPlan();
    let finish: (value: api.NextActivity) => void = () => undefined;
    vi.mocked(api.suggestNextActivity).mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      })
    );

    await user.click(screen.getByRole("button", { name: "What should I study next?" }));
    expect(screen.getByRole("button", { name: "Thinking…" })).toBeDisabled();
    finish(next);

    const card = await screen.findByRole("region", { name: "Suggested next activity" });
    expect(api.suggestNextActivity).toHaveBeenCalledWith("plan-1");
    expect(within(card).getByRole("button", { name: "Strands Fundamentals" })).toBeInTheDocument();
    expect(within(card).getByText("45 min")).toBeInTheDocument();
    expect(within(card).getByText(next.reason as string)).toBeInTheDocument();
    expect(within(card).queryByText(/plan order/)).not.toBeInTheDocument();
    expect(within(card).queryByText(/remembered/)).not.toBeInTheDocument();
  });

  it("labels a fallback and says when memory was used", async () => {
    const user = await openWithPlan();

    const card = await askForNext(user, {
      ...next,
      source: "fallback",
      fallback_reason: "rule_violation",
      memory_records_used: 2
    });

    expect(within(card).getByText("Next in plan order: the agent's choice could not be used.")).toBeInTheDocument();
    expect(within(card).getByText("Using 2 things remembered about you")).toBeInTheDocument();
  });

  it("says when every topic is done", async () => {
    const user = await openWithPlan();

    const card = await askForNext(user, {
      ...next,
      plan_complete: true,
      topic_id: null,
      title: null,
      reason: null,
      minutes: null,
      source: "rules"
    });

    expect(within(card).getByText("You have finished every topic in this plan.")).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "Good pick" })).not.toBeInTheDocument();
  });

  it("explains when no suggestion could be made", async () => {
    const user = await openWithPlan();
    vi.mocked(api.suggestNextActivity).mockRejectedValue(new Error("down"));

    await user.click(screen.getByRole("button", { name: "What should I study next?" }));

    expect(await screen.findByText("A suggestion could not be made. Please try again.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "What should I study next?" })).toBeEnabled();
  });

  it("scrolls to the suggested activity in the plan", async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    const user = await openWithPlan();
    const card = await askForNext(user);

    await user.click(within(card).getByRole("button", { name: "Strands Fundamentals" }));

    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll.mock.contexts[0]).toBe(document.getElementById("topic-strands-fundamentals"));
  });

  it("sends a reaction with a note and thanks the learner", async () => {
    const user = await openWithPlan();
    const card = await askForNext(user);
    vi.mocked(api.sendFeedback).mockResolvedValue({ remembered: true });

    await user.type(within(card).getByLabelText("Note (optional)"), "Too much theory");
    await user.click(within(card).getByRole("button", { name: "Too hard" }));

    expect(api.sendFeedback).toHaveBeenCalledWith(
      "plan-1",
      "strands-fundamentals",
      "too_hard",
      "Too much theory"
    );
    expect(await within(card).findByText("Thanks, I'll remember that.")).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "Good pick" })).not.toBeInTheDocument();
  });

  it("shows the safety filter's message for a blocked note", async () => {
    const user = await openWithPlan();
    const card = await askForNext(user);
    vi.mocked(api.sendFeedback).mockRejectedValue(
      new api.PlanRefusedError("Your note was blocked by the safety filter (aws access key). Please rephrase.")
    );

    await user.click(within(card).getByRole("button", { name: "Good pick" }));

    expect(
      await screen.findByText("Your note was blocked by the safety filter (aws access key). Please rephrase.")
    ).toBeInTheDocument();
  });

  it("is honest when a reaction could not be remembered or sent", async () => {
    const user = await openWithPlan();
    let card = await askForNext(user);
    vi.mocked(api.sendFeedback).mockResolvedValue({ remembered: false });

    await user.click(within(card).getByRole("button", { name: "Good pick" }));
    expect(await within(card).findByText("Thanks. That could not be saved right now.")).toBeInTheDocument();

    card = await askForNext(user);
    vi.mocked(api.sendFeedback).mockRejectedValue(new Error("down"));
    await user.click(within(card).getByRole("button", { name: "Not now" }));
    expect(await screen.findByText("Your reaction could not be sent. Please try again.")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Not now" })).toBeEnabled();
  });

  it("clears the suggestion when another plan is opened", async () => {
    vi.mocked(api.listPlans).mockResolvedValue({
      plans: [{ ...summary, plan_id: "plan-2", goal: "Second goal" }, summary],
      next_cursor: null
    });
    const user = await openWithPlan();
    await askForNext(user);
    vi.mocked(api.getPlan).mockResolvedValue({ ...plan, plan_id: "plan-2", goal: "Second goal" });

    await user.click(await screen.findByRole("button", { name: /Second goal/ }));

    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Suggested next activity" })).not.toBeInTheDocument()
    );
  });

  it("forgets what the agent remembers, after a confirmation", async () => {
    const user = userEvent.setup();
    render(<Page />);
    vi.mocked(api.forgetMe).mockResolvedValue(undefined);

    await user.click(screen.getByRole("button", { name: "Forget what you know about me" }));
    expect(screen.getByText(/Plans and progress stay/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.forgetMe).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Forget what you know about me" }));
    await user.click(screen.getByRole("button", { name: "Yes, forget" }));

    expect(api.forgetMe).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Done: what the agent remembered about you is erased.")).toBeInTheDocument();
  });

  it("explains when forgetting failed", async () => {
    const user = userEvent.setup();
    render(<Page />);
    vi.mocked(api.forgetMe).mockRejectedValue(new Error("down"));

    await user.click(screen.getByRole("button", { name: "Forget what you know about me" }));
    await user.click(screen.getByRole("button", { name: "Yes, forget" }));

    expect(await screen.findByText("Your memory could not be erased. Please try again.")).toBeInTheDocument();
  });

  it("revises a plan, sending only what changed, and shows what changed", async () => {
    const user = await openWithPlan();
    let finish: (value: api.Plan) => void = () => undefined;
    vi.mocked(api.revisePlan).mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      })
    );

    await user.click(screen.getByRole("button", { name: "Revise this plan" }));
    const form = screen.getByRole("form", { name: "Revise this plan" });
    expect(within(form).getByLabelText("New minutes per week")).toHaveValue(300);
    expect(within(form).getByLabelText("New target weeks")).toHaveValue(8);
    expect(within(form).getByLabelText("New learning goal")).toHaveValue(plan.goal);
    await user.clear(within(form).getByLabelText("New minutes per week"));
    await user.type(within(form).getByLabelText("New minutes per week"), "120");
    await user.type(within(form).getByLabelText("Reason (optional)"), "Less time now");
    await user.click(within(form).getByRole("button", { name: "Save new version" }));

    expect(within(form).getByRole("button", { name: "Saving…" })).toBeDisabled();
    expect(api.revisePlan).toHaveBeenCalledWith("plan-1", {
      expected_version: 1,
      weekly_minutes: 120,
      reason: "Less time now"
    });
    finish(revised);

    const changes = await screen.findByRole("region", { name: "What changed in version 2" });
    expect(within(changes).getByText("Reason: Less time now")).toBeInTheDocument();
    expect(within(changes).getByText("Minutes per week: 300 → 120")).toBeInTheDocument();
    expect(within(changes).getByText("Strands Fundamentals: 1200 → 480 min")).toBeInTheDocument();
    expect(within(changes).getByText("Kept as done: Agent Fundamentals")).toBeInTheDocument();
    expect(screen.getByText("Version 2 · active")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Revise this plan" })).not.toBeInTheDocument();
  });

  it("asks for a change before sending a revision, and can be cancelled", async () => {
    const user = await openWithPlan();

    await user.click(screen.getByRole("button", { name: "Revise this plan" }));
    const form = screen.getByRole("form", { name: "Revise this plan" });
    await user.click(within(form).getByRole("button", { name: "Save new version" }));

    expect(within(form).getByText("Change at least one value or give a reason.")).toBeInTheDocument();
    expect(api.revisePlan).not.toHaveBeenCalled();
    await user.click(within(form).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("form", { name: "Revise this plan" })).not.toBeInTheDocument();
  });

  it("sends a new goal and weeks when they change", async () => {
    const user = await openWithPlan();
    vi.mocked(api.revisePlan).mockResolvedValue(revised);

    await user.click(screen.getByRole("button", { name: "Revise this plan" }));
    const form = screen.getByRole("form", { name: "Revise this plan" });
    await user.clear(within(form).getByLabelText("New target weeks"));
    await user.type(within(form).getByLabelText("New target weeks"), "6");
    await user.clear(within(form).getByLabelText("New learning goal"));
    await user.type(within(form).getByLabelText("New learning goal"), "Deploy to Runtime");
    await user.click(within(form).getByRole("button", { name: "Save new version" }));

    expect(api.revisePlan).toHaveBeenCalledWith("plan-1", {
      expected_version: 1,
      target_weeks: 6,
      goal: "Deploy to Runtime"
    });
  });

  it("explains a conflict and reloads the latest version", async () => {
    const user = await openWithPlan();
    vi.mocked(api.revisePlan).mockRejectedValue(
      new api.PlanConflictError("This plan changed. Reload to see the latest version.", 2)
    );

    await user.click(screen.getByRole("button", { name: "Revise this plan" }));
    await user.type(screen.getByLabelText("Reason (optional)"), "x");
    await user.click(screen.getByRole("button", { name: "Save new version" }));

    expect(await screen.findByText("This plan changed. Reload to see the latest version.")).toBeInTheDocument();
    vi.mocked(api.getPlan).mockResolvedValue(revised);
    await user.click(screen.getByRole("button", { name: "Reload" }));
    expect(await screen.findByText("Version 2 · active")).toBeInTheDocument();
  });

  it("shows the safety filter's message for a blocked revision", async () => {
    const user = await openWithPlan();
    vi.mocked(api.revisePlan).mockRejectedValue(
      new api.PlanRefusedError("Your reason was blocked by the safety filter (insults). Please rephrase.")
    );

    await user.click(screen.getByRole("button", { name: "Revise this plan" }));
    await user.type(screen.getByLabelText("Reason (optional)"), "x");
    await user.click(screen.getByRole("button", { name: "Save new version" }));

    expect(
      await screen.findByText("Your reason was blocked by the safety filter (insults). Please rephrase.")
    ).toBeInTheDocument();
  });

  it("explains any other revision failure", async () => {
    const user = await openWithPlan();
    vi.mocked(api.revisePlan).mockRejectedValue(new Error("down"));

    await user.click(screen.getByRole("button", { name: "Revise this plan" }));
    await user.type(screen.getByLabelText("Reason (optional)"), "x");
    await user.click(screen.getByRole("button", { name: "Save new version" }));

    expect(await screen.findByText("The plan could not be revised. Please try again.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save new version" })).toBeEnabled();
  });

  it("shows goal changes, unknown minutes and a reason-only revision", async () => {
    localStorage.setItem("activePlanId", plan.plan_id);
    vi.mocked(api.getPlan).mockResolvedValue({
      ...revised,
      reason: null,
      what_changed: {
        constraints: [
          { field: "goal", before: "A", after: "B" },
          { field: "target_weeks", before: "8", after: "6" }
        ],
        topics: [{ topic_id: "bedrock-models", before: 480, after: null }],
        frozen_topics: []
      }
    });
    render(<Page />);

    const changes = await screen.findByRole("region", { name: "What changed in version 2" });
    expect(within(changes).getByText("Goal: A → B")).toBeInTheDocument();
    expect(within(changes).getByText("Target weeks: 8 → 6")).toBeInTheDocument();
    expect(within(changes).getByText("Bedrock Models: 480 → — min")).toBeInTheDocument();
    expect(within(changes).queryByText(/Reason:/)).not.toBeInTheDocument();
    expect(within(changes).queryByText(/Kept as done/)).not.toBeInTheDocument();
  });

  it("says when a revision changed no minutes", async () => {
    localStorage.setItem("activePlanId", plan.plan_id);
    vi.mocked(api.getPlan).mockResolvedValue({
      ...revised,
      what_changed: { constraints: [], topics: [], frozen_topics: [] }
    });
    render(<Page />);

    expect(await screen.findByText("Re-planned with your reason; no minutes changed.")).toBeInTheDocument();
  });

  it("opens an older version read-only and goes back to the latest", async () => {
    localStorage.setItem("activePlanId", plan.plan_id);
    vi.mocked(api.getPlan).mockResolvedValue(revised);
    vi.mocked(api.listVersions).mockResolvedValue(history);
    vi.mocked(api.getVersion).mockResolvedValue({ ...plan, latest_version: 2 });
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByText("Version 2 · active");

    await user.click(screen.getByRole("button", { name: "Version history" }));
    const list = await screen.findByRole("list", { name: "Versions of this plan" });
    expect(api.listVersions).toHaveBeenCalledWith("plan-1");
    expect(within(list).getByRole("button", { name: /Version 2 .* Less time now/ })).toHaveAttribute(
      "aria-current",
      "true"
    );
    await user.click(within(list).getByRole("button", { name: /Version 1/ }));

    expect(api.getVersion).toHaveBeenCalledWith("plan-1", 1);
    expect(await screen.findByText("You are viewing version 1 of 2 (read-only).")).toBeInTheDocument();
    expect(screen.queryByLabelText("Progress for Agent Fundamentals")).not.toBeInTheDocument();
    expect(screen.getAllByText("Not started").length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Revise this plan" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "What should I study next?" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Draft study log" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Back to the latest version" }));
    expect(await screen.findByText("Version 2 · active")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Revise this plan" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Draft study log" })).toBeInTheDocument();
  });

  it("picking the latest version in history leaves the read-only view", async () => {
    localStorage.setItem("activePlanId", plan.plan_id);
    vi.mocked(api.getPlan).mockResolvedValue(revised);
    vi.mocked(api.listVersions).mockResolvedValue(history);
    vi.mocked(api.getVersion).mockResolvedValue({ ...plan, latest_version: 2 });
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByText("Version 2 · active");
    await user.click(screen.getByRole("button", { name: "Version history" }));
    const list = await screen.findByRole("list", { name: "Versions of this plan" });
    await user.click(within(list).getByRole("button", { name: /Version 1/ }));
    await screen.findByText("You are viewing version 1 of 2 (read-only).");

    await user.click(within(screen.getByRole("list", { name: "Versions of this plan" })).getByRole("button", { name: /Version 2/ }));

    await waitFor(() => expect(screen.queryByText(/read-only/)).not.toBeInTheDocument());
    expect(api.getVersion).toHaveBeenCalledTimes(1);
  });

  it("explains when the history or a version cannot be loaded", async () => {
    localStorage.setItem("activePlanId", plan.plan_id);
    vi.mocked(api.getPlan).mockResolvedValue(revised);
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByText("Version 2 · active");
    vi.mocked(api.listVersions).mockRejectedValueOnce(new Error("down"));

    await user.click(screen.getByRole("button", { name: "Version history" }));
    expect(await screen.findByText("The version history could not be loaded.")).toBeInTheDocument();

    vi.mocked(api.listVersions).mockResolvedValue(history);
    vi.mocked(api.getVersion).mockRejectedValue(new Error("down"));
    await user.click(screen.getByRole("button", { name: "Version history" }));
    const list = await screen.findByRole("list", { name: "Versions of this plan" });
    expect(screen.queryByText("The version history could not be loaded.")).not.toBeInTheDocument();
    await user.click(within(list).getByRole("button", { name: /Version 1/ }));
    expect(await screen.findByText("That version could not be opened.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Version history" }));
    expect(screen.queryByRole("list", { name: "Versions of this plan" })).not.toBeInTheDocument();
  });

  it("shows recent AWS updates as safe links on the topics they belong to", async () => {
    localStorage.setItem("activePlanId", plan.plan_id);
    vi.mocked(api.getPlan).mockResolvedValue({
      ...plan,
      activities: [
        {
          ...plan.activities[0],
          explanation: "Start with agent fundamentals.",
          suggested_minutes: 300,
          updates: [
            {
              update_id: "upd-1",
              title: "AgentCore Memory adds metadata",
              url: "https://aws.amazon.com/about-aws/whats-new/2026/11/memory/",
              published: "2026-11-20"
            },
            { update_id: "upd-2", title: "Lookalike", url: "https://aws.amazon.com.evil.example/x", published: "2026-11-19" },
            { update_id: "upd-3", title: "Plain http", url: "http://aws.amazon.com/x", published: "2026-11-18" },
            { update_id: "upd-4", title: "Not a URL", url: "not a url", published: "2026-11-17" }
          ]
        },
        plan.activities[1]
      ]
    });
    render(<Page />);

    const updates = await screen.findByRole("list", { name: "Recent AWS updates for Agent Fundamentals" });
    const link = within(updates).getByRole("link", { name: "AgentCore Memory adds metadata" });
    expect(link).toHaveAttribute("href", "https://aws.amazon.com/about-aws/whats-new/2026/11/memory/");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(within(updates).getByText("2026-11-20")).toBeInTheDocument();
    expect(within(updates).queryByRole("link", { name: "Lookalike" })).toBeNull();
    expect(within(updates).getByText("Lookalike")).toBeInTheDocument();
    expect(within(updates).queryByRole("link", { name: "Plain http" })).toBeNull();
    expect(within(updates).getByText("Not a URL")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Recent AWS updates for Strands Fundamentals" })).toBeNull();
  });

  it("creates the plan on the chosen model and names it with its cost", async () => {
    vi.mocked(api.createPlan).mockResolvedValue({
      ...plan,
      model_id: "deepseek.v3.2",
      generation: {
        source: "agent",
        provider: "bedrock",
        model_id: "deepseek.v3.2",
        prompt_version: "plan_explainer_v5",
        latency_ms: 900,
        input_tokens: 7700,
        output_tokens: 1000,
        fallback_reason: null,
        searches: 2,
        model_turns: 3,
        cost_usd: 0.006624,
        price_as_of: "2026-11-22"
      }
    });
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByRole("option", { name: /DeepSeek v3.2/ });

    await user.selectOptions(screen.getByLabelText("Model"), "deepseek.v3.2");
    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(api.createPlan).toHaveBeenCalledWith(expect.objectContaining({ model_id: "deepseek.v3.2" }));
    expect(await screen.findByText("Model: DeepSeek v3.2 (open weights) · $0.0066")).toBeVisible();
  });

  it("sends no model when the models could not be loaded", async () => {
    vi.mocked(api.listModels).mockReset().mockReturnValue(new Promise(() => undefined));
    vi.mocked(api.createPlan).mockResolvedValue(plan);
    const user = userEvent.setup();
    render(<Page />);
    await screen.findByRole("option", { name: "AWS Bedrock AgentCore" });

    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(api.createPlan).toHaveBeenCalledWith(expect.not.objectContaining({ model_id: expect.anything() }));
  });

  it("keeps the learner's choice when the models load a second time (StrictMode)", async () => {
    let second: (list: api.ModelList) => void = () => undefined;
    vi.mocked(api.listModels)
      .mockReset()
      .mockResolvedValueOnce(models)
      .mockReturnValueOnce(new Promise((resolve) => (second = resolve)));
    vi.mocked(api.createPlan).mockResolvedValue(plan);
    const user = userEvent.setup();
    render(
      <StrictMode>
        <Page />
      </StrictMode>
    );
    await screen.findByRole("option", { name: /DeepSeek v3.2/ });
    await user.selectOptions(screen.getByLabelText("Model"), "deepseek.v3.2");

    second(models);
    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(api.listModels).toHaveBeenCalledTimes(2);
    expect(api.createPlan).toHaveBeenCalledWith(expect.objectContaining({ model_id: "deepseek.v3.2" }));
  });


  it("shows the goal's focus, the plan's own titles and the topics a new goal moved", async () => {
    localStorage.setItem("activePlanId", plan.plan_id);
    vi.mocked(api.getPlan).mockResolvedValue({
      ...plan,
      version: 2,
      latest_version: 2,
      activities: [
        { ...plan.activities[0] },
        { sequence: 2, topic_id: "agentcore-memory", explanation: null, suggested_minutes: null, citations: [], updates: [], progress_status: "not_started" }
      ],
      topics: [
        { topic_id: "agent-fundamentals", title: "Agent Fundamentals", prerequisites: [] },
        { topic_id: "agentcore-memory", title: "AgentCore Memory", prerequisites: ["agent-fundamentals"] }
      ],
      focus: {
        topic_id: "agentcore-memory",
        title: "AgentCore Memory",
        reason: "Your goal is about remembering preferences.",
        source: "agent",
        method: "native",
        fallback_reason: null,
        provider: "bedrock",
        model_id: "deepseek.v3.2"
      },
      subject_topic_count: 9,
      reason: null,
      what_changed: {
        constraints: [{ field: "goal", before: "Gateway", after: "Memory" }],
        topics: [],
        frozen_topics: ["agent-fundamentals"],
        topics_added: ["agentcore-memory"],
        topics_removed: ["agentcore-gateway"]
      }
    });
    render(<Page />);

    expect(await screen.findByText("Focus: AgentCore Memory")).toBeVisible();
    expect(screen.getByText("2 of 9 topics in AWS Bedrock AgentCore")).toBeVisible();
    expect(screen.getByLabelText("Progress for AgentCore Memory")).toBeVisible();
    expect(screen.getByText("Added to your path: AgentCore Memory")).toBeVisible();
    expect(screen.getByText("Removed from your path: Agentcore Gateway")).toBeVisible();
  });
});


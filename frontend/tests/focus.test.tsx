import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { FocusLine, topicTitle } from "@/app/focus";
import type { Focus, Plan } from "@/lib/api";

const base = {
  topics: [
    { topic_id: "tools-and-mcp", title: "Tools and MCP", prerequisites: ["bedrock-models"] },
    { topic_id: "agentcore-gateway", title: "AgentCore Gateway", prerequisites: ["tools-and-mcp"] }
  ],
  subject_topic_count: 9,
  activities: [{}, {}, {}, {}, {}]
} as unknown as Plan;

const focus: Focus = {
  topic_id: "agentcore-gateway",
  title: "AgentCore Gateway",
  reason: "Your goal is about Gateway.",
  source: "agent",
  method: "native",
  fallback_reason: null,
  provider: "bedrock",
  model_id: "deepseek.v3.2"
};

describe("focus line", () => {
  it("names the focus, its reason and the path size", () => {
    render(<FocusLine plan={{ ...base, focus }} subjectName="AWS Bedrock AgentCore" />);

    expect(screen.getByText("Focus: AgentCore Gateway")).toBeVisible();
    expect(screen.getByText("Your goal is about Gateway.")).toBeVisible();
    expect(screen.getByText("5 of 9 topics in AWS Bedrock AgentCore")).toBeVisible();
  });

  it("says when the plan covers the whole subject", () => {
    render(
      <FocusLine
        plan={{ ...base, focus: { ...focus, topic_id: "whole_subject", title: "Whole subject" } }}
        subjectName="AWS Bedrock AgentCore"
      />
    );

    expect(screen.getByText("Focus: Whole subject")).toBeVisible();
  });

  it("says when the focus could not be picked", () => {
    render(
      <FocusLine
        plan={{ ...base, focus: { ...focus, topic_id: "whole_subject", source: "fallback", fallback_reason: "focus_error" } }}
        subjectName="S"
      />
    );

    expect(screen.getByText("Focus could not be picked; showing the whole subject")).toBeVisible();
  });

  it("shows nothing for plans from before goal shaping", () => {
    const { container } = render(
      <FocusLine plan={{ ...base, focus: null, subject_topic_count: null }} subjectName="S" />
    );

    expect(container).toBeEmptyDOMElement();
  });
});

describe("focus line without the subject's size", () => {
  it("leaves out the count when the subject is no longer configured", () => {
    render(<FocusLine plan={{ ...base, focus, subject_topic_count: null }} subjectName="S" />);
    expect(screen.getByText("Focus: AgentCore Gateway")).toBeVisible();
    expect(screen.queryByText(/topics in/)).not.toBeInTheDocument();
  });

  it("leaves out the count on a fallback too", () => {
    render(
      <FocusLine
        plan={{ ...base, subject_topic_count: null, focus: { ...focus, source: "fallback" } }}
        subjectName="S"
      />
    );
    expect(screen.getByText(/Focus could not be picked/)).toBeVisible();
    expect(screen.queryByText(/topics in/)).not.toBeInTheDocument();
  });
});

describe("topic titles", () => {
  it("come from the plan, else from the ID", () => {
    expect(topicTitle(base, "tools-and-mcp")).toBe("Tools and MCP");
    expect(topicTitle(base, "bedrock-models")).toBe("Bedrock Models");
    expect(topicTitle({ ...base, topics: undefined } as Plan, "tools-and-mcp")).toBe("Tools And Mcp");
  });
});

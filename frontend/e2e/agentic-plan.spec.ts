import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { E2E_ADMIN_TOKEN } from "./admin-token";

const API = "http://127.0.0.1:8000";
const sample = "../course-material/samples/aws-bedrock-agentcore/agentcore-runtime.md";

test("a plan cites ingested course material and keeps its sources after refresh", async ({
  page,
  request
}) => {
  const headers = { Authorization: `Bearer ${E2E_ADMIN_TOKEN}` };
  const upload = await request.post(`${API}/admin/subjects/aws-bedrock-agentcore/sources`, {
    headers,
    multipart: {
      title: "AgentCore Runtime",
      official_url:
        "https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agents-tools-runtime.html",
      version: `plan-e2e-${Date.now()}`,
      file: { name: "agentcore-runtime.md", mimeType: "text/markdown", buffer: readFileSync(sample) }
    }
  });
  expect(upload.status()).toBe(201);
  expect((await request.post(`${API}/admin/ingestions`, { headers })).status()).toBe(202);

  await page.goto("/");
  await page.getByLabel("Learning goal").fill("isolated session for each user in AgentCore Runtime");
  await page.getByRole("button", { name: "Create study plan" }).click();

  const sources = page.getByRole("list", { name: "Sources for Agent Fundamentals" });
  const link = sources.getByRole("link", { name: /^AgentCore Runtime \(/ });
  await expect(link).toBeVisible();
  await expect(link).toHaveAttribute("target", "_blank");
  await expect(link).toHaveAttribute("rel", "noopener noreferrer");

  await page.reload();
  await expect(
    page.getByRole("list", { name: "Sources for Agent Fundamentals" }).getByRole("link")
  ).toBeVisible();
});

import { expect, test } from "@playwright/test";

// Slice 5d: the real API picks the focus (keyword picker in fake mode) and builds the path.

test("a gateway goal gets the gateway path, and a new goal moves it", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Learning goal").fill("Learn AgentCore Gateway");
  await page.getByRole("button", { name: "Create study plan" }).click();

  await expect(page.getByText("Focus: AgentCore Gateway")).toBeVisible();
  await expect(page.getByText("5 of 9 topics in AWS Bedrock AgentCore")).toBeVisible();
  await expect(page.locator(".plan ol > li")).toHaveCount(5);
  await expect(page.getByLabel("Progress for Tools and MCP")).toBeVisible();

  await page.getByLabel("Progress for Agent Fundamentals").selectOption("done");
  await page.getByRole("button", { name: "Revise this plan" }).click();
  await page.getByLabel("New learning goal").fill("Now add memory to my agent");
  await page.getByRole("button", { name: "Save new version" }).click();

  await expect(page.getByText("Focus: AgentCore Memory")).toBeVisible();
  await expect(page.getByText("4 of 9 topics in AWS Bedrock AgentCore")).toBeVisible();
  await expect(page.getByText("Added to your path: AgentCore Memory")).toBeVisible();
  await expect(page.getByText(/Removed from your path: Tools And Mcp, Agentcore Gateway/)).toBeVisible();
});

import { expect, test } from "@playwright/test";

test("creates and restores a persisted study plan", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Learning goal").fill("Build an observable AgentCore portfolio project");
  await page.getByLabel("Minutes per week").fill("240");
  await page.getByLabel("Target weeks").fill("6");
  await page.getByRole("button", { name: "Create study plan" }).click();

  await expect(page.getByRole("heading", { name: "Your study plan" })).toBeVisible();
  await expect(page.getByText("Agent Fundamentals")).toBeVisible();
  const requestReference = await page.getByText(/^Request reference:/).textContent();

  await page.reload();

  await expect(page.getByRole("heading", { name: "Your study plan" })).toBeVisible();
  await expect(page.getByText(requestReference ?? "missing request reference")).toBeVisible();
  await expect(page.getByText("Build an observable AgentCore portfolio project")).toBeVisible();
});

test("blocks invalid time constraints in the browser", async ({ page }) => {
  await page.goto("/");
  const minutes = page.getByLabel("Minutes per week");
  await minutes.fill("0");
  await page.getByRole("button", { name: "Create study plan" }).click();

  await expect(minutes).toBeFocused();
  expect(await minutes.evaluate((element) => (element as HTMLInputElement).validity.valid)).toBe(
    false
  );
  await expect(page.getByRole("heading", { name: "Your plan will appear here" })).toBeVisible();
});

test("plans and restores a learner-selected second subject", async ({ page }) => {
  await page.goto("/");
  const subject = page.getByRole("combobox", { name: "Subject" });
  await expect(subject).toBeEnabled();
  await expect(subject.getByRole("option")).toHaveText([
    "AWS Bedrock AgentCore",
    "Azure AI Foundry"
  ]);

  await subject.selectOption({ label: "Azure AI Foundry" });
  await page.getByLabel("Learning goal").fill("Ship an evaluated Foundry agent");
  await page.getByLabel("Minutes per week").fill("180");
  await page.getByLabel("Target weeks").fill("6");
  await page.getByRole("button", { name: "Create study plan" }).click();

  const expectedOrder = [
    "Agent Fundamentals",
    "Foundry Projects",
    "Azure Openai Models",
    "Foundry Agent Service",
    "Tools And Connectors",
    "Evaluation And Tracing"
  ];
  await expect(page.getByText("Subject: Azure AI Foundry")).toBeVisible();
  await expect(page.locator(".plan ol li strong")).toHaveText(expectedOrder);
  const requestReference = await page.getByText(/^Request reference:/).textContent();

  await page.reload();

  await expect(page.getByText(requestReference ?? "missing request reference")).toBeVisible();
  await expect(page.getByText("Subject: Azure AI Foundry")).toBeVisible();
  await expect(page.locator(".plan ol li strong")).toHaveText(expectedOrder);
});

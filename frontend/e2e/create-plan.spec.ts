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
  await expect(page.locator(".plan .goal")).toHaveText("Build an observable AgentCore portfolio project");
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
    "Azure AI Foundry",
    "Another subject…" // Slice 5e: a typed subject
  ]);

  await subject.selectOption({ label: "Azure AI Foundry" });
  await page.getByLabel("Learning goal").fill("Ship an evaluated Foundry agent");
  await page.getByLabel("Minutes per week").fill("180");
  await page.getByLabel("Target weeks").fill("6");
  await page.getByRole("button", { name: "Create study plan" }).click();

  const expectedOrder = [
    "Agent Fundamentals",
    "Foundry Projects",
    "Azure OpenAI Models",  // Slice 5d: display titles
    "Foundry Agent Service",
    "Tools and Connectors",
    "Evaluation and Tracing"
  ];
  await expect(page.getByText("Subject: Azure AI Foundry")).toBeVisible();
  await expect(page.locator(".plan ol li strong")).toHaveText(expectedOrder);
  const requestReference = await page.getByText(/^Request reference:/).textContent();

  await page.reload();

  await expect(page.getByText(requestReference ?? "missing request reference")).toBeVisible();
  await expect(page.getByText("Subject: Azure AI Foundry")).toBeVisible();
  await expect(page.locator(".plan ol li strong")).toHaveText(expectedOrder);
});

test.describe("Slice 2 agent explanations (fake provider)", () => {
  test.skip(process.env.E2E_REAL_MODEL === "1", "fake-provider journeys only");

  test("shows and restores an agent-explained plan", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("Learning goal").fill("Explain my AgentCore Runtime path")  // Slice 5d: the five-topic path;
    await page.getByLabel("Minutes per week").fill("100");
    await page.getByLabel("Target weeks").fill("5");
    await page.getByRole("button", { name: "Create study plan" }).click();

    await expect(page.getByText("Explained by fake · fake-explainer-v1")).toBeVisible();
    await expect(page.locator(".plan .minutes")).toHaveText(Array(5).fill("100 min"));
    await expect(page.locator(".plan .explanation").first()).toContainText("Step 1 of 5");

    await page.reload();

    await expect(page.getByText("Explained by fake · fake-explainer-v1")).toBeVisible();
    await expect(page.locator(".plan .explanation")).toHaveCount(5);
  });

  test("falls back to a labelled baseline plan when the agent fails", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("Learning goal").fill("Trigger Runtime #fail-agent");
    await page.getByRole("button", { name: "Create study plan" }).click();

    await expect(page.getByText("Baseline plan — agent unavailable")).toBeVisible();
    await expect(page.locator(".plan ol li")).toHaveCount(5);
    await expect(page.locator(".plan .explanation")).toHaveCount(0);

    await page.reload();

    await expect(page.getByText("Baseline plan — agent unavailable")).toBeVisible();
  });
});

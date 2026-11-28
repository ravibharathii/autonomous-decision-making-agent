import { expect, test, type Page } from "@playwright/test";

// Slice 5b: real API, DynamoDB Local and the in-process fake GitHub (no token, no network).

async function createPlan(page: Page, goal: string) {
  await page.goto("/");
  await page.getByLabel("Learning goal").fill(goal);
  await page.getByRole("button", { name: "Create study plan" }).click();
  await expect(page.locator(".plan .goal")).toHaveText(goal);
}

async function draft(page: Page, note: string) {
  await page.getByLabel("Note for the log (optional)").fill(note);
  await page.getByRole("button", { name: "Draft study log" }).click();
  const preview = page.getByRole("region", { name: "Study log draft" });
  await expect(preview).toBeVisible();
  return preview;
}

test("a learner reads the exact draft, approves it, and gets the issue", async ({ page }) => {
  await createPlan(page, "Post my progress on AgentCore Runtime");
  await page.getByLabel("Progress for Agent Fundamentals").selectOption("done");
  await expect(page.getByText("1 of 5 topics done")).toBeVisible();

  const preview = await draft(page, "First week went well");
  await expect(preview.getByText("local/study-log-sandbox")).toBeVisible();
  await expect(preview.getByText("Study log: Agent Fundamentals done", { exact: false })).toBeVisible();
  await expect(preview.locator(".log-body")).toContainText("First week went well");
  await expect(preview.locator(".log-body")).toContainText("study-log-id: ");

  await preview.getByRole("button", { name: "Approve and post" }).click();
  await expect(page.getByText(/Posted to GitHub as/)).toBeVisible();
  await expect(page.getByText(/issue #\d+/).first()).toBeVisible();

  await page.getByRole("button", { name: "Study log history" }).click();
  const history = page.getByRole("list", { name: "Study logs for this plan" });
  await expect(history.getByText("drafted by the agent · approved by you · sent")).toBeVisible();
});

test("a discarded draft is never posted, and an unsafe agent draft is replaced", async ({
  page
}) => {
  await createPlan(page, "Keep my log private");

  let preview = await draft(page, "Just testing #unsafe-draft");
  await expect(preview.getByText(/Written from a template \(unsafe_draft\)/)).toBeVisible();
  await expect(preview.locator(".log-body")).not.toContainText("@octocat");
  await preview.getByRole("button", { name: "Discard" }).click();
  await expect(page.getByText("Discarded. Nothing was posted.")).toBeVisible();

  await page.getByLabel("Note for the log (optional)").fill("Ping @someone");
  await page.getByRole("button", { name: "Draft study log" }).click();
  await expect(page.locator(".study-log").getByRole("alert")).toHaveText(
    "Your note can't include an @mention."
  );

  preview = await draft(page, "Second try");
  await expect(preview).toBeVisible();
  await page.getByRole("button", { name: "Study log history" }).click();
  const history = page.getByRole("list", { name: "Study logs for this plan" });
  await expect(history.getByText(/Discarded/)).toBeVisible();
  await expect(history.getByText(/Waiting for your approval/)).toBeVisible();
});

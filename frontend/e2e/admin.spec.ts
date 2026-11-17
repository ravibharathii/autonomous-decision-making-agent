import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { E2E_ADMIN_TOKEN } from "./admin-token";

const sample = "../course-material/samples/aws-bedrock-agentcore/agentcore-runtime.md";

test("administrator uploads, ingests and searches course material", async ({ page }) => {
  const version = `e2e-${Date.now()}`;
  await page.goto("/admin");

  await page.getByLabel("Admin token").fill("wrong-token-wrong-token-wrong");
  await page.getByRole("button", { name: "Unlock" }).click();
  await expect(page.getByText("The admin token was not accepted.")).toBeVisible();

  await page.getByLabel("Admin token").fill(E2E_ADMIN_TOKEN);
  await page.getByRole("button", { name: "Unlock" }).click();
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();

  await page.getByLabel("Title").fill("AgentCore Runtime");
  await page
    .getByLabel("Official URL")
    .fill("https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agents-tools-runtime.html");
  await page.getByLabel("Version").fill(version);
  await page.getByLabel("Document").setInputFiles({
    name: "agentcore-runtime.md",
    mimeType: "text/markdown",
    buffer: readFileSync(sample)
  });
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByRole("status")).toContainText(`Registered version ${version}`);
  await expect(page.getByRole("table", { name: "Sources" })).toContainText(version);

  await page.getByRole("button", { name: "Start ingestion" }).click();
  await expect(page.getByText("COMPLETE").first()).toBeVisible();

  await page.getByLabel("Query").fill("isolated session for each user");
  await page.getByRole("button", { name: "Search" }).click();
  const results = page.getByRole("list", { name: "Search results" });
  await expect(results.getByRole("link", { name: `AgentCore Runtime (${version})` })).toBeVisible();

  const stored = await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }));
  expect(stored).not.toContain(E2E_ADMIN_TOKEN);
});

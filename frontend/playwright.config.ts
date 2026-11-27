import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { defineConfig, devices } from "@playwright/test";

import { E2E_ADMIN_TOKEN } from "./e2e/admin-token";

// The admin journey uses a throwaway token and a fresh local course material folder per run.
const courseMaterialDir = mkdtempSync(join(tmpdir(), "study-planner-e2e-"));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: true,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://127.0.0.1:3000",
    screenshot: "only-on-failure",
    trace: "retain-on-failure"
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "uv run uvicorn study_planner_api.main:app --host 127.0.0.1 --port 8000",
      cwd: "../backend",
      url: "http://127.0.0.1:8000/docs",
      reuseExistingServer: false,
      timeout: 30_000,
      // SIGTERM lets the API run its shutdown hook and flush pending traces (ADR 0003).
      gracefulShutdown: { signal: "SIGTERM", timeout: 5_000 },
      env: {
        ...(process.env as Record<string, string>),
        MODEL_PROVIDER: process.env.MODEL_PROVIDER ?? "fake",
        ADMIN_TOKEN: E2E_ADMIN_TOKEN,
        COURSE_MATERIAL_BACKEND: "local",
        COURSE_MATERIAL_DIR: courseMaterialDir,
        LEARNER_MEMORY_BACKEND: "local",
        TOOLS_BACKEND: "local",
        // Slice 6b: the fake guardrail's keyword rules, enforced, as the cloud app does.
        GUARDRAIL_MODE: process.env.GUARDRAIL_MODE ?? "enforce"
      }
    },
    {
      command: "npm run dev -- --hostname 127.0.0.1",
      cwd: ".",
      url: "http://127.0.0.1:3000",
      reuseExistingServer: false,
      timeout: 60_000
    }
  ]
});

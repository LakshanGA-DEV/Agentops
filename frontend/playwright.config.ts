import { existsSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "@playwright/test";

// A fresh database for every run. Workers load this file again, so the folder is passed on through the environment.
const data = (process.env.AGENTOPS_E2E_DATA ??= mkdtempSync(join(tmpdir(), "agentops-e2e-")));
// CI installs Playwright's own browser. A Chrome that is already installed can be named instead.
const chrome = process.env.PLAYWRIGHT_CHROME ?? (existsSync("/usr/bin/google-chrome") && !process.env.CI ? "/usr/bin/google-chrome" : undefined);

export default defineConfig({
  testDir: "tests/e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 2,
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: { baseURL: "http://127.0.0.1:3010", viewport: { width: 1440, height: 900 }, trace: "retain-on-failure", launchOptions: { executablePath: chrome, args: ["--no-proxy-server"] } },
  projects: [{ name: "setup", testMatch: "demo.setup.ts" }, { name: "e2e", testMatch: "*.spec.ts", dependencies: ["setup"] }],
  webServer: [
    {
      command: "../backend/.venv/bin/agentops-server serve --port 8010",
      url: "http://127.0.0.1:8010/api/v1/health",
      timeout: 60_000,
      env: { AGENTOPS_DATA_DIR: data, AGENTOPS_ALLOW_PRIVATE_ENDPOINTS: "true", AGENTOPS_LOGIN_RATE_PER_MINUTE: "1000", AGENTOPS_EXECUTE_RATE_PER_MINUTE: "1000", AGENTOPS_LOG_LEVEL: "WARNING" },
    },
    { command: "npm start", url: "http://127.0.0.1:3010/login", timeout: 60_000, env: { PORT: "3010" } },
  ],
});

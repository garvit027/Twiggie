import { defineConfig } from "@playwright/test";

const api = "http://127.0.0.1:18000";
const web = "http://127.0.0.1:15173";

export default defineConfig({
  testDir: "./e2e",
  use: { baseURL: web, trace: "retain-on-failure" },
  forbidOnly: !!process.env.CI,
  webServer: [
    {
      command: "uv run --locked python -m tests.web_server",
      cwd: "../backend",
      gracefulShutdown: { signal: "SIGTERM", timeout: 10000 },
      url: api + "/health/ready",
    },
    {
      command: "npm run preview -- --host 127.0.0.1 --port 15173 --strictPort",
      env: { API_PROXY_TARGET: api },
      url: web,
    },
  ],
});

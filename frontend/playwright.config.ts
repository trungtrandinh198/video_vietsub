import { defineConfig } from "@playwright/test";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dataDir = join(tmpdir(), "video-sub-e2e-data");

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:8000",
    acceptDownloads: true,
    // Tùy chọn: dùng Chromium có sẵn thay vì `npx playwright install`
    launchOptions: process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {},
  },
  webServer: {
    // Backend giả (fake ASR/dịch) phục vụ luôn frontend đã build trong frontend/dist
    command: `rm -rf "${dataDir}" && ../backend/.venv/bin/python -m uvicorn app.main:app_factory --factory --port 8000 --host 127.0.0.1`,
    cwd: "../backend",
    env: { DATA_DIR: dataDir, ASR_BACKEND: "fake", TRANSLATE_BACKEND: "fake" },
    url: "http://127.0.0.1:8000/api/health",
    reuseExistingServer: false,
    timeout: 30_000,
  },
});

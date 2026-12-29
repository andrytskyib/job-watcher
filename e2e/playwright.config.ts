import { defineConfig, devices } from '@playwright/test';

const CI = !!process.env.CI;
const BASE_URL = 'http://127.0.0.1:8100';

export default defineConfig({
  testDir: './specs',
  fullyParallel: true,
  forbidOnly: CI,
  retries: CI ? 1 : 0,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium-desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
    ...(CI
      ? [
          { name: 'firefox', use: { ...devices['Desktop Firefox'] } },
          { name: 'webkit', use: { ...devices['Desktop Safari'] } },
        ]
      : []),
  ],
  webServer: {
    command: 'bash ./utils/start-server.sh', // `bash`: Windows can't run a .sh path
    url: `${BASE_URL}/api/health`,
    // Never reuse an unknown server on :8100: it could be a non-e2e or stale backend.
    reuseExistingServer: false,
    timeout: 180_000,
    stdout: 'pipe',
    env: {
      APP_ENV: 'e2e',
      FAKE_NOW: '2026-12-01T10:00:00Z',
      SOURCES_FILE: '../config/sources.e2e.yaml',
      TELEGRAM_BOT_TOKEN: 'e2e-never-sent', // shows the UI; e2e mode sends nothing
      FRONTEND_DIST: '../frontend/dist/frontend/browser',
    },
  },
});

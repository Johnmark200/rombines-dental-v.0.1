import { defineConfig, devices } from '@playwright/test'

// Requires: Django running with CORS allowing the origin below, and E2E_USER / E2E_PASS exported
// for a seeded TEST patient account (never point this at production data).
export default defineConfig({
  testDir: './e2e',
  timeout: 45_000,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173',
    trace: 'retain-on-failure',
    channel: 'msedge',
  },
  projects: [
    { name: 'phone-portrait', use: { ...devices['Pixel 5'], channel: 'msedge' } },
    { name: 'phone-landscape', use: { ...devices['Pixel 5 landscape'], channel: 'msedge' } },
    { name: 'desktop', use: { ...devices['Desktop Chrome'], channel: 'msedge' } },
  ],
})

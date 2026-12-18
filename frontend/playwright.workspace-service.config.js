import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  testMatch: 'v2-course-service.spec.js',
  outputDir: 'test-results-workspace-service',
  workers: 1,
  use: { baseURL: 'http://127.0.0.1:5191', browserName: 'chromium', timezoneId: 'America/Los_Angeles' },
  webServer: {
    command: 'node tests/fixtures/course-service-server.mjs',
    url: 'http://127.0.0.1:5191/app/courses',
  },
})

import { defineConfig } from '@playwright/test'

const baseURL = 'http://127.0.0.1:5287'
export default defineConfig({
  testDir: './tests',
  testMatch: ['workspace-service.spec.js','assistant-workspace.spec.js'],
  use: { baseURL },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 5287 --strictPort',
    url: baseURL,
    env: {
      VITE_APP_MODE:'workspace', VITE_SMARTCAMPUS_WORKSPACE_SERVICE:'1', VITE_RELEASE_MODE:'',
      VITE_SUPABASE_URL:baseURL, VITE_WORKSPACE_ORIGIN:baseURL, VITE_API_BASE_URL:'',
      VITE_SUPABASE_PUBLISHABLE_KEY:'sb_publishable_browser_test_fixture',
    },
  },
})

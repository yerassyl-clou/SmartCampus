import {defineConfig} from '@playwright/test'

const baseURL='http://127.0.0.1:5299'
export default defineConfig({
  testDir:'./tests',testMatch:'privacy-ai-budget.spec.js',
  use:{baseURL,...(process.env.SMARTCAMPUS_TEST_CHROMIUM?{launchOptions:{executablePath:process.env.SMARTCAMPUS_TEST_CHROMIUM,args:['--no-sandbox','--disable-dev-shm-usage']}}:{})},
  webServer:{command:'npm run dev -- --host 127.0.0.1 --port 5299 --strictPort',url:baseURL,
    env:{VITE_APP_MODE:'workspace',VITE_SMARTCAMPUS_WORKSPACE_SERVICE:'1',VITE_RELEASE_MODE:'',
      VITE_SMARTCAMPUS_AUTO_TURNS:'1',VITE_SUPABASE_URL:baseURL,VITE_WORKSPACE_ORIGIN:baseURL,
      VITE_API_BASE_URL:'',VITE_SUPABASE_PUBLISHABLE_KEY:'sb_publishable_browser_test_fixture'}},
})

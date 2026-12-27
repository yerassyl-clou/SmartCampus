import {defineConfig} from '@playwright/test'

// Local-only opt-in feature test. Browser can be supplied by the host; no
// credentials, connected backend, provider access or cloud pipeline is needed.
const baseURL='http://127.0.0.1:5476'
const enabled=process.env.SC_GRADES_TEST_FLAG!=='0'
export default defineConfig({
  testDir:'./tests',testMatch:'course-grades.spec.js',workers:1,fullyParallel:false,
  use:{baseURL,browserName:'chromium',launchOptions:process.env.SC_GRADES_CHROMIUM
    ?{executablePath:process.env.SC_GRADES_CHROMIUM}:{}},
  webServer:{command:'npm run dev -- --host 127.0.0.1 --port 5476 --strictPort',url:baseURL,reuseExistingServer:false,
    env:{VITE_APP_MODE:'workspace',VITE_SMARTCAMPUS_WORKSPACE_SERVICE:'1',VITE_RELEASE_MODE:'',
      VITE_SUPABASE_URL:baseURL,VITE_WORKSPACE_ORIGIN:baseURL,VITE_API_BASE_URL:'',
      VITE_SUPABASE_PUBLISHABLE_KEY:'sb_publishable_browser_test_fixture',VITE_SMARTCAMPUS_COURSE_GRADES:enabled?'1':'0'}},
})

import { defineConfig } from '@playwright/test'
const baseURL='http://127.0.0.1:5298'
export default defineConfig({
  testDir:'./tests',testMatch:'protected-axforge-qa.spec.js',
  use:{baseURL,launchOptions:process.env.PHASE2_TEST_CHROME?{
    executablePath:process.env.PHASE2_TEST_CHROME,args:['--disable-background-networking']
  }:{}},
  webServer:{command:'npm run dev -- --host 127.0.0.1 --port 5298 --strictPort',url:baseURL,env:{
    VITE_APP_MODE:'workspace',VITE_SMARTCAMPUS_WORKSPACE_SERVICE:'1',VITE_RELEASE_MODE:'workspace',
    VITE_SUPABASE_URL:'https://tuzspnktaesibhpecrzo.supabase.co',VITE_WORKSPACE_ORIGIN:baseURL,
    VITE_SUPABASE_PUBLISHABLE_KEY:'sb_publishable_browser_test_fixture',VITE_API_BASE_URL:'',
    VITE_SMARTCAMPUS_PHASE2_AXFORGE_CANARY:'1',
  }},
})

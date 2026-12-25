import {defineConfig} from '@playwright/test'
const baseURL='http://127.0.0.1:5517'
export default defineConfig({
 testDir:'./tests',testMatch:'partial-ocr-lookup.spec.js',workers:2,use:{baseURL},
 webServer:{command:'npm run dev -- --host 127.0.0.1 --port 5517 --strictPort',url:baseURL,env:{
   VITE_APP_MODE:'workspace',VITE_SMARTCAMPUS_WORKSPACE_SERVICE:'1',VITE_RELEASE_MODE:'',
   VITE_SMARTCAMPUS_AUTO_TURNS:'1',VITE_SUPABASE_URL:baseURL,VITE_WORKSPACE_ORIGIN:baseURL,
   VITE_API_BASE_URL:'',VITE_SUPABASE_PUBLISHABLE_KEY:'sb_publishable_browser_test_fixture',
 }},
})

import {defineConfig} from '@playwright/test'
const baseURL='http://127.0.0.1:5617'
export default defineConfig({
 testDir:'./tests',testMatch:['gemini-readiness.spec.js'],workers:2,use:{baseURL},
 webServer:{command:'npm run dev -- --host 127.0.0.1 --port 5617 --strictPort',url:baseURL,env:{
  VITE_WORKSPACE_ORIGIN:'https://smartcampus.live',VITE_SUPABASE_URL:'https://xfixvobhhzdvxajjwjlj.supabase.co',
  VITE_SMARTCAMPUS_AUTO_TURNS:'1',VITE_SMARTCAMPUS_GEMINI_MAIN:'1',
 }}
})

import {defineConfig} from '@playwright/test'
const baseURL='http://127.0.0.1:5308'
export default defineConfig({
 testDir:'./tests',testMatch:['ai-privacy-center.spec.js','privacy-menu.spec.js'],workers:2,use:{baseURL,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{launchOptions:{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox']}}:{})},
 webServer:{command:'npm run dev -- --host 127.0.0.1 --port 5308 --strictPort',url:baseURL,env:{
  // These strings only exercise build gates in the local fixture; all
  // transport is in-memory and the test blocks non-local browser requests.
  VITE_WORKSPACE_ORIGIN:'https://smartcampus.live',VITE_SUPABASE_URL:'https://xfixvobhhzdvxajjwjlj.supabase.co',
  VITE_SMARTCAMPUS_PUBLIC_AXFORGE:'1',VITE_SMARTCAMPUS_AUTO_TURNS:'1',VITE_SMARTCAMPUS_GEMINI_MAIN:'1',
 }}
})

import {defineConfig} from '@playwright/test'
const baseURL='http://127.0.0.1:5297'
export default defineConfig({
 testDir:'./tests',testMatch:'gemini-privacy.spec.js',workers:1,use:{baseURL},
 webServer:{command:'npm run dev -- --host 127.0.0.1 --port 5297 --strictPort',url:baseURL},
})

import { devices } from '@playwright/test'
import workspace from '../playwright.workspace.config.js'
export default {
  ...workspace, testDir:'.', testMatch:'mobile-upload.spec.js', workers:1,
  projects:[
    {name:'Android Chromium (emulated)',use:{...devices['Pixel 7']}},
    {name:'Desktop Chromium',use:{...devices['Desktop Chrome']}},
    {name:'Mobile WebKit (emulated)',use:{...devices['iPhone 13']}},
  ],
}

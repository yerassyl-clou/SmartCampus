import workspace from '../playwright.workspace.config.js'
export default { ...workspace, testDir:'.', testMatch:'service-documents.spec.js' }

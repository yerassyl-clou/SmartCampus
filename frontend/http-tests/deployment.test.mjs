import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { runInNewContext } from 'node:vm'

// Evaluate the actual platform config with only the simulated build environment.
const source = readFileSync(new URL('../vercel.ts', import.meta.url), 'utf8')
const api = 'https://smartcampus-backend-example-yerassyl-clous-projects.vercel.app'
function config(overrides = {}) {
  const env = {
    VERCEL_ENV: 'preview', VITE_RELEASE_MODE: 'workspace', VITE_APP_MODE: 'workspace',
    VITE_SUPABASE_URL: 'https://example.supabase.co', WORKSPACE_API_ORIGIN: api,
    VITE_SMARTCAMPUS_WORKSPACE_SERVICE: '1', SMARTCAMPUS_DATABASE_URL: 'server-only',
    ...overrides,
  }
  return runInNewContext(source.replace('export const config =', ''), { process: { env } })
}

test('service Preview preserves the v2 path without redirecting browser credentials', () => {
  const preview = config()
  const external = preview.rewrites.filter(rule => rule.destination.startsWith('https:'))
  assert.equal(external.length, 1)
  assert.equal(external[0].source, '/api/v2/:path*')
  assert.equal(external[0].destination, api + '/api/v2/:path*')
  assert.doesNotMatch(JSON.stringify(preview), /server-only/)
  assert.match(preview.buildCommand, /VITE_WORKSPACE_ORIGIN="https:\/\/\$VERCEL_BRANCH_URL"/)
  const oauth = config({ VITE_SMARTCAMPUS_WORKSPACE_SERVICE: undefined })
  assert.equal(oauth.rewrites[0].source, '/api/v2/session')
})

test('main stays disabled and synthetic or production builds have no external rewrite', () => {
  for (const overrides of [{ VERCEL_ENV: 'production' }, { VITE_RELEASE_MODE: 'synthetic' }, {}]) {
    const preview = config(overrides)
    assert.equal(preview.git.deploymentEnabled.main, false)
    assert.match(preview.buildCommand, /^test "\$VERCEL_ENV" = preview &&/)
    if (Object.keys(overrides).length) assert.ok(preview.rewrites.every(r => r.destination === '/index.html'))
  }
  const backend = JSON.parse(readFileSync(new URL('../../backend/vercel.json', import.meta.url)))
  assert.equal(backend.git.deploymentEnabled.main, false)
})

test('rejects cross-origin client overrides and untrusted proxy targets', () => {
  for (const origin of ['', api + '.example.com', api + '/redirect', api + '@example.org']) {
    assert.throws(() => config({ WORKSPACE_API_ORIGIN: origin }), /Invalid workspace/)
  }
  assert.throws(() => config({ VITE_API_BASE_URL: api }), /Invalid workspace/)
})

import assert from 'node:assert/strict'
import test from 'node:test'
import { allowLocalWorkspaceService, readAuthConfig, authState } from '../src/features/auth/config.js'
import { verifySession } from '../src/features/auth/workspaceApi.js'

const origin = 'http://127.0.0.1:5218'
const env = {
  DEV: true, VITE_APP_MODE: 'workspace', VITE_WORKSPACE_SERVICE: 'true',
  VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_browser_test_fixture', VITE_SUPABASE_URL: origin,
}

test('local service requires opt-in, dev build, fixture key and three loopback origins', () => {
  const enabled = (overrides = {}, page = origin) => {
    const settings = { ...env, ...overrides }
    return allowLocalWorkspaceService(readAuthConfig(settings), settings, page)
  }
  assert.equal(enabled(), true)
  assert.equal(enabled({ VITE_API_BASE_URL: 'http://localhost:8000' }), true)
  for (const override of [
    { DEV: false }, { VITE_WORKSPACE_SERVICE: '' }, { VITE_RELEASE_MODE: 'synthetic' },
    { VITE_APP_MODE: 'public-demo' }, { VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_other' },
    { VITE_SUPABASE_URL: 'https://identity.example' }, { VITE_API_BASE_URL: 'https://api.example' },
  ]) assert.equal(enabled(override), false)
  assert.equal(enabled({}, 'https://preview.example'), false)
})

test('session verification denies unrecognized roles and non-workspace responses', async t => {
  for (const data of [
    { verified: true, allowed_mode: 'workspace', role: 'other' },
    { verified: true, allowed_mode: 'demo_only', role: 'student' },
    { verified: false, allowed_mode: 'workspace', role: 'admin' },
  ]) {
    const mock = t.mock.method(globalThis, 'fetch', async () => Response.json({ data }))
    try {
      const result = await verifySession(readAuthConfig(env), { access_token: 'synthetic' })
      assert.deepEqual(result, { state: authState.denied })
    } finally {
      mock.mock.restore()
    }
  }
})

test('Kazakh date-only labels remain readable without platform locale data', async () => {
  const { formatDemoDate } = await import('../src/features/demo/syntheticReplay.js')
  assert.equal(formatDemoDate('2026-11-30', 'kk'), '30 қараша 2026 ж.')
  assert.equal(formatDemoDate('2027-01-01', 'kk'), '1 қаңтар 2027 ж.')
})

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
    VITE_SUPABASE_URL: 'https://' + 's'.repeat(20) + '.supabase.co', WORKSPACE_API_ORIGIN: api,
    SMARTCAMPUS_PREVIEW_SUPABASE_REF: 's'.repeat(20),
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

test('main stays disabled and synthetic builds have no external rewrite', () => {
  assert.throws(() => config({ VERCEL_ENV: 'production' }), /Invalid production/)
  for (const overrides of [ { VITE_RELEASE_MODE: 'synthetic' }, {}]) {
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

const production = {
  VERCEL: '1', VERCEL_ENV: 'production', VERCEL_GIT_COMMIT_REF: 'rc/approved',
  SMARTCAMPUS_PRODUCTION_WORKSPACE: '1', SMARTCAMPUS_PRODUCTION_REF: 'rc/approved',
  SMARTCAMPUS_PRODUCTION_SUPABASE_REF: 'p'.repeat(20), SMARTCAMPUS_PREVIEW_SUPABASE_REF: 's'.repeat(20),
  VITE_SUPABASE_URL: 'https://' + 'p'.repeat(20) + '.supabase.co',
  VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_fixture',
  WORKSPACE_API_ORIGIN: api.replace('example', 'abc123456'),
}

test('production binds service and exact OAuth callback to smartcampus.live', () => {
  const live = config(production)
  assert.equal(live.git.deploymentEnabled.main, false)
  assert.match(live.buildCommand, /VITE_WORKSPACE_ORIGIN=https:\/\/smartcampus\.live npm run build$/)
  assert.doesNotMatch(live.buildCommand, /VERCEL_BRANCH_URL/)
  for (const rule of live.rewrites) {
    assert.equal(rule.has.length, 1)
    assert.equal(rule.has[0].type, 'host')
    assert.equal(rule.has[0].value, 'smartcampus.live')
  }
  assert.equal(live.rewrites.find(r => r.source === '/api/v2/:path*').destination,
    production.WORKSPACE_API_ORIGIN + '/api/v2/:path*')
  assert.equal(live.rewrites.find(r => r.source === '/auth/callback').destination, '/index.html')
  const csp = live.headers[0].headers.find(h => h.key === 'Content-Security-Policy')
  assert.ok(csp.value.includes("connect-src 'self' " + production.VITE_SUPABASE_URL + ";"))
  assert.doesNotMatch(JSON.stringify(live), /server-only|sb_publishable_fixture|ssssssssssssssssssss/)
})

test('production fails closed on incomplete flags, branch, tenant or origin mismatches', () => {
  for (const key of Object.keys(production).filter(k => k !== 'VERCEL_ENV')) {
    assert.throws(() => config({...production, [key]: ''}), /Invalid/, key)
  }
  for (const overrides of [
    { VITE_RELEASE_MODE: 'synthetic' }, { VITE_APP_MODE: 'legacy' },
    { VITE_SMARTCAMPUS_WORKSPACE_SERVICE: '0' }, { VITE_API_BASE_URL: api },
    { VERCEL_GIT_COMMIT_REF: 'rc/unapproved' }, { VITE_WORKSPACE_ORIGIN: 'https://www.smartcampus.live' },
    { VITE_SUPABASE_URL: 'https://example.supabase.co' },
    { SMARTCAMPUS_PREVIEW_SUPABASE_REF: production.SMARTCAMPUS_PRODUCTION_SUPABASE_REF },
    { WORKSPACE_API_ORIGIN: api.replace('example', 'git-main') },
    { WORKSPACE_API_ORIGIN: production.WORKSPACE_API_ORIGIN + '.invalid' },
  ]) assert.throws(() => config({...production, ...overrides}), /Invalid/)
})

test('Preview refuses production and missing tenant pins before building', () => {
  for (const override of [
    { SMARTCAMPUS_PREVIEW_SUPABASE_REF: undefined },
    { VITE_SUPABASE_URL: production.VITE_SUPABASE_URL },
    { SMARTCAMPUS_PRODUCTION_WORKSPACE: '1' },
    { SMARTCAMPUS_PRODUCTION_SUPABASE_REF: production.SMARTCAMPUS_PRODUCTION_SUPABASE_REF },
    { ...production, VERCEL_ENV: 'preview' },
  ]) assert.throws(() => config(override), /Invalid Preview tenant/)
})

test('assistant Preview requires an immutable API pin without changing existing Preview branches', () => {
  const candidate = {
    VERCEL: '1', VERCEL_GIT_COMMIT_REF: 'feature/full-syllabus-assistant',
    VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_fixture',
    WORKSPACE_API_ORIGIN: api.replace('example', 'abc123456'),
  }
  const integration = {...candidate, VERCEL_GIT_COMMIT_REF: 'integration/smartcampus-course-ai-v2'}
  assert.equal(config(integration).git.deploymentEnabled[integration.VERCEL_GIT_COMMIT_REF], false)
  assert.throws(() => config({...integration, WORKSPACE_API_ORIGIN: api}), /Invalid assistant Preview/)
  const combined = {...candidate, VERCEL_GIT_COMMIT_REF: 'integration/smartcampus-assistant-multi-v1'}
  assert.equal(config(combined).git.deploymentEnabled[combined.VERCEL_GIT_COMMIT_REF], false)
  assert.throws(() => config({...combined, WORKSPACE_API_ORIGIN: api}), /Invalid assistant Preview/)
  assert.throws(() => config({...combined, VITE_SUPABASE_PUBLISHABLE_KEY: undefined}), /Invalid assistant Preview/)
  const reliability = {...candidate, VERCEL_GIT_COMMIT_REF: 'integration/smartcampus-assistant-reliability',
    VERCEL_TARGET_ENV: 'preview'}
  const reviewed = config(reliability)
  for (const targetEnv of [undefined, 'custom', 'production']) {
    assert.throws(() => config({...reliability, VERCEL_TARGET_ENV: targetEnv}), /Invalid assistant Preview/)
  }
  const backend = JSON.parse(readFileSync(new URL('../../backend/vercel.json', import.meta.url)))
  assert.equal(reviewed.git.deploymentEnabled[reliability.VERCEL_GIT_COMMIT_REF], false)
  assert.equal(backend.git.deploymentEnabled[reliability.VERCEL_GIT_COMMIT_REF], false)
  assert.equal(reviewed.rewrites[0].destination, reliability.WORKSPACE_API_ORIGIN + '/api/v2/:path*')
  assert.throws(() => config({...reliability, WORKSPACE_API_ORIGIN: api.replace('example', 'git-main')}),
    /Invalid assistant Preview/)
  assert.throws(() => config({...reliability, VITE_SUPABASE_URL: production.VITE_SUPABASE_URL}),
    /Invalid Preview tenant/)
  assert.throws(() => config({...reliability, VITE_SMARTCAMPUS_PHASE2_AXFORGE_CANARY: '1'}),
    /Invalid Phase 2 canary/)
  const recovery = {...reliability, VERCEL_GIT_COMMIT_REF: 'integration/smartcampus-assistant-local-recovery',
    SMARTCAMPUS_PREVIEW_SUPABASE_REF:'tuzspnktaesibhpecrzo',
    VITE_SUPABASE_URL:'https://tuzspnktaesibhpecrzo.supabase.co'}
  const recovered = config(recovery)
  assert.equal(recovered.git.deploymentEnabled[recovery.VERCEL_GIT_COMMIT_REF], false)
  assert.equal(backend.git.deploymentEnabled[recovery.VERCEL_GIT_COMMIT_REF], false)
  assert.equal(recovered.rewrites[0].destination, recovery.WORKSPACE_API_ORIGIN + '/api/v2/:path*')
  assert.throws(() => config({...recovery, VERCEL_TARGET_ENV:'staging'}), /Invalid assistant Preview/)
  assert.throws(() => config({...recovery, WORKSPACE_API_ORIGIN:api}), /Invalid assistant Preview/)
  assert.throws(() => config({...recovery, SMARTCAMPUS_PREVIEW_SUPABASE_REF:'a'.repeat(20),
    VITE_SUPABASE_URL:'https://'+'a'.repeat(20)+'.supabase.co'}), /Invalid assistant Preview/)
  const verified = config(candidate)
  assert.equal(verified.git.deploymentEnabled[candidate.VERCEL_GIT_COMMIT_REF], false)
  assert.equal(verified.rewrites[0].destination, candidate.WORKSPACE_API_ORIGIN + '/api/v2/:path*')
  for (const override of [
    { WORKSPACE_API_ORIGIN: api.replace('example', 'git-main') },
    { VERCEL: undefined }, { VITE_RELEASE_MODE: 'synthetic' },
    { VITE_SMARTCAMPUS_WORKSPACE_SERVICE: undefined },
    { VITE_API_BASE_URL: '' }, { VITE_SUPABASE_PUBLISHABLE_KEY: 'service-role-fixture' },
  ]) assert.throws(() => config({...candidate, ...override}), /Invalid assistant Preview/)
  assert.equal(config({ VERCEL_GIT_COMMIT_REF: 'integration/smartcampus-release-candidate' })
    .rewrites[0].destination, api + '/api/v2/:path*')
})


test('local recovery CI-only branch has no automatic deployment in either project', () => {
  const branch = 'integration/smartcampus-assistant-local-recovery'
  const localRecovery = {VERCEL_GIT_COMMIT_REF: branch, VITE_RELEASE_MODE:'synthetic'}
  const preview = config(localRecovery)
  const backend = JSON.parse(readFileSync(new URL('../../backend/vercel.json', import.meta.url)))
  assert.equal(preview.git.deploymentEnabled[branch], false)
  assert.equal(backend.git.deploymentEnabled[branch], false)
  assert.ok(preview.rewrites.every(r => r.destination === '/index.html'))
  for (const flag of ['VITE_SMARTCAMPUS_PHASE2_GROQ_CANARY','VITE_SMARTCAMPUS_PHASE2_AXFORGE_CANARY']) {
    assert.throws(() => config({...localRecovery, [flag]:'1'}), /Invalid Phase 2 canary/)
  }
})

test('only content-hashed public Vite files can reuse a cached browser response', () => {
  for (const {headers} of [config(), config(production)]) {
    const headersAt = pathname => headers
      .filter(rule => new RegExp('^' + rule.source + '$').test(pathname))
      .flatMap(rule => rule.headers)
    for (const asset of [
      '/assets/index-CyOvfc7I.js', '/assets/ServicePage-C9vIPuI8.css', '/assets/campus-1Abcxy_1.webp',
    ]) {
      const actual = headersAt(asset)
      assert.deepEqual(Array.from(actual.filter(h => h.key === 'Cache-Control'), h => h.value),
        ['public, max-age=31536000, immutable'])
      assert.ok(actual.some(h => h.key === 'Content-Security-Policy'))
    }
    for (const pathname of [
      '/', '/signin', '/privacy', '/index.html', '/auth/callback', '/app/courses', '/app/settings',
      '/api/v2/session', '/api/v2/settings', '/api/v2/documents/hashed-CyOvfc7I.js',
      '/assets/dynamic.js', '/assets/subdir/private-CyOvfc7I.js', '/assets/big-CyOvfc7I.json',
      '/assets/index-CyOvfc7I.js.invalid', '/assets/index-CyOvfc7I.js/', '/campus.png',
    ]) {
      const actual = headersAt(pathname)
      assert.deepEqual(Array.from(actual.filter(h => h.key === 'Cache-Control'), h => h.value),
        ['private, no-store'], pathname)
      assert.ok(actual.some(h => h.key === 'Content-Security-Policy'), pathname)
    }
  }
})

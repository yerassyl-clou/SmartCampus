import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { createServer as createHttpServer } from 'node:http'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const { backend, phase, sessions, version, previousVersion, acceptanceEvidence, sourceHistory } =
  JSON.parse(readFileSync(0, 'utf8'))
const requireCandidate = createRequire(resolve('package.json'))
const { chromium, expect } = requireCandidate('@playwright/test')
const viteEntry = pathToFileURL(requireCandidate.resolve('vite/package.json'))
const { createServer } = await import(new URL('./dist/node/index.js', viteEntry))

assert.match(backend, /^http:\/\/127\.0\.0\.1:\d+$/)
Object.assign(process.env, {
  VITE_APP_MODE: 'workspace', VITE_RELEASE_MODE: '', VITE_WORKSPACE_SERVICE: 'true',
  VITE_WORKSPACE_FIXTURE: '', VITE_API_BASE_URL: '', VITE_SUPABASE_URL: backend,
  VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_browser_test_fixture',
})

const host = '127.0.0.1'
const server = createHttpServer()
const app = await createServer({
  root: process.cwd(), configFile: false, envDir: false,
  server: { host, middlewareMode: true, hmr: { server }, proxy: { '/api': backend } },
})
server.on('request', app.middlewares)

const api = '/api/v2'
const courses = '/app/courses'
const privacy = '/privacy'
const writeBody = { name: 'Synthetic consent check' }
const readPaths = ['/courses', '/deadlines', `/documents/${randomUUID()}/source`,
  `/threads/${randomUUID()}/messages`]
const acceptName = /^accept(?: (?:the )?(?:current )?(?:privacy )?(?:notice|consent))?(?: and continue)?$/i
const declineName = /^(?:decline|refuse)(?: (?:the )?(?:current )?(?:privacy )?(?:notice|consent))?$/i
const escapedVersion = version.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const displayedVersion = new RegExp(`\\b${escapedVersion}\\b`)
let failures = 0
let passes = 0
let blocked = 0

async function check(name, test) {
  try {
    await test()
    passes += 1
    console.log(`PASS ${name}`)
  } catch (error) {
    failures += 1
    console.error(`FAIL ${name}\n${error.message}`)
  }
}

async function requiresPriorAcceptance(name, test) {
  if (!existsSync(acceptanceEvidence)) {
    blocked += 1
    console.log(`BLOCKED ${name} because initial acceptance in the browser did not pass`)
    return
  }
  await check(name, test)
}

function sessionStorage(origin, { user, token }) {
  // Only the synthetic Auth SDK session is supplied. Consent must come from the application API.
  return { cookies: [], origins: [{ origin, localStorage: [{
    name: 'sb-127-auth-token',
    value: JSON.stringify({
      access_token: token, refresh_token: 'synthetic-consent-refresh', token_type: 'bearer',
      expires_at: Math.floor(Date.now() / 1000) + 3600, expires_in: 3600,
      user: { id: user, aud: 'authenticated' },
    }),
  }] }] }
}

async function withActor(browser, origin, identity, width, test) {
  const actor = sessions[identity]
  const context = await browser.newContext({
    baseURL: origin, serviceWorkers: 'block', storageState: sessionStorage(origin, actor),
    timezoneId: 'Asia/Almaty', viewport: { width, height: width === 375 ? 812 : 1000 },
  })
  const external = []
  try {
    await context.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin === origin) return route.continue()
      external.push(url.origin)
      return route.abort()
    })
    const page = await context.newPage()
    page.setDefaultTimeout(5000)
    const request = (path, method = 'GET', data) => context.request.fetch(api + path, {
      method, data, maxRedirects: 0,
      headers: {
        Authorization: `Bearer ${actor.token}`,
        ...(method !== 'GET' && { 'Idempotency-Key': randomUUID() }),
      },
    })
    await test(page, request)
    assert.deepEqual(external, [], 'Unexpected off-origin requests were blocked')
  } finally {
    await context.close()
  }
}

async function readSession(request) {
  const response = await request('/session')
  assert.equal(response.status(), 200, 'Verified actor must be able to read consent state')
  assert.equal(response.headers()['cache-control'], 'no-store')
  const { data } = await response.json()
  assert.equal(data.verified, true)
  return data
}

async function assertLocked(request) {
  for (const path of readPaths) {
    await expectConsentError(await request(path), 403, 'consent_required', `GET ${path}`)
  }
  await expectConsentError(await request('/courses', 'POST', writeBody), 403, 'consent_required', 'POST /courses')
}

async function expectConsentError(response, status, code, operation) {
  assert.equal(response.status(), status, operation)
  const payload = await response.json()
  assert.equal(payload.error?.code, code, operation)
  assert.equal(Object.hasOwn(payload, 'data'), false, operation)
}

async function openProtectedRoute(page) {
  const calls = []
  page.on('request', request => {
    const path = new URL(request.url()).pathname
    if (path.startsWith(`${api}/`) && ![`${api}/session`, `${api}/session/consent`].includes(path)) {
      calls.push(`${request.method()} ${path}`)
    }
  })
  const [session] = await Promise.all([
    page.waitForResponse(response => new URL(response.url()).pathname === `${api}/session`),
    page.goto(courses),
  ])
  assert.equal(session.status(), 200)
  const main = page.getByRole('main')
  const noticeLink = main.locator('a[href^="/privacy"]')
  const choice = main.getByRole('button', { name: acceptName })
  try {
    await expect(noticeLink.or(choice).first()).toBeVisible({ timeout: 5000 })
    if (!(await choice.isVisible())) {
      await noticeLink.first().click()
      await expect(page).toHaveURL(url => url.pathname === privacy)
    }
    await expect(choice).toBeVisible()
    await expect(main.getByRole('button', { name: 'New course', exact: true })).toHaveCount(0)
  } finally {
    assert.deepEqual(calls, [], 'The page requested protected data before consent')
  }
  return main
}

async function acceptNotice(page, request) {
  const button = page.getByRole('main').getByRole('button', { name: acceptName })
  await expect(button).toBeEnabled({ timeout: 5000 })
  const [response] = await Promise.all([
    page.waitForResponse(response => response.request().method() === 'POST' &&
      new URL(response.url()).pathname === `${api}/session/consent`),
    button.click(),
  ])
  assert.equal(response.status(), 200)
  assert.deepEqual(response.request().postDataJSON(), { accepted: true, notice_version: version })
  assert.match(response.request().headers()['idempotency-key'] ?? '', /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i)
  assert.equal((await readSession(request)).notice_version, version)
  await expect(page).toHaveURL(url => url.pathname === courses)
  await expect(page.getByRole('button', { name: 'New course', exact: true })).toBeVisible()
  const collection = await request('/courses')
  assert.equal(collection.status(), 200)
  assert.ok(Array.isArray((await collection.json()).data.items))
}

async function checkExactSources(page) {
  const { course, thread, fixtures } = sourceHistory
  await page.goto(`${courses}/${course}/chats/${thread}`)
  const buttons = page.getByRole('button', { name: /^open source\b/i })
  await expect(buttons).toHaveCount(fixtures.length)
  const mismatches = []
  for (const [index, { citation, decoyQuote }] of fixtures.entries()) {
    const trigger = buttons.nth(index)
    await trigger.focus()
    const [response] = await Promise.all([
      page.waitForResponse(response => response.request().method() === 'GET' &&
        new URL(response.url()).pathname.startsWith(`${api}/documents/${citation.document_id}/source`)),
      page.keyboard.press('Enter'),
    ])
    assert.equal(response.status(), 200)
    const { data } = await response.json()
    const dialog = page.getByRole('dialog')
    const wrongFields = Object.keys(citation).filter(key => data[key] !== citation[key])
    if (wrongFields.length) {
      await expect(dialog.getByRole('alert')).toBeVisible()
      await expect(dialog.locator('blockquote')).toHaveCount(0)
      mismatches.push(`${citation.page_or_section} resolved to ${data.page_or_section}; ` +
        `incorrect ${wrongFields.join(', ')}; browser withheld the excerpt`)
    } else {
      await expect(dialog.getByText(citation.page_or_section, { exact: true })).toBeVisible()
      await expect(dialog.locator('blockquote')).toHaveText(citation.quote)
      await expect(dialog.getByText(decoyQuote, { exact: true })).toHaveCount(0)
    }
    await page.keyboard.press('Escape')
    await expect(dialog).toBeHidden()
    await expect(trigger).toBeFocused()
  }
  assert.deepEqual(mismatches, [], 'The source endpoint must resolve each exact citation')
}

let browser
try {
  server.listen(0, host)
  await once(server, 'listening')
  const origin = `http://${host}:${server.address().port}`
  browser = await chromium.launch()
  const withSession = (identity, width, test) => withActor(browser, origin, identity, width, test)

  if (phase === 'fresh') {
    await check('fresh verified actor cannot read or write protected data', () => withSession('accept', 1440,
      async (_page, request) => {
        assert.equal((await readSession(request)).notice_version, null)
        await assertLocked(request)
      }))
    await check('fresh /app/courses shows the notice before starting protected requests', () =>
      withSession('accept', 1440, openProtectedRoute))
    await check('the signed-in notice shows its text, current version and explicit choices', () =>
      withSession('accept', 375, async page => {
        const main = await openProtectedRoute(page)
        await expect(main.getByRole('heading', { name: /^privacy(?: notice)?\b/i })).toBeVisible()
        await expect(main.getByText(displayedVersion)).toBeVisible({ timeout: 5000 })
        await expect(main.getByText(/personal (?:course content|data)|course materials/i).first()).toBeVisible()
        await expect(main.getByRole('button', { name: acceptName })).toBeEnabled()
        await expect(main.getByRole('button', { name: declineName })
          .or(main.getByRole('link', { name: declineName }))).toBeEnabled()
      }))
    await check('explicit acceptance posts the displayed version and unlocks the workspace', () =>
      withSession('accept', 1440, async (page, request) => {
        await openProtectedRoute(page)
        await acceptNotice(page, request)
        writeFileSync(acceptanceEvidence, version)
      }))
    await check('explicit refusal returns to the demo and leaves the workspace locked', () =>
      withSession('decline', 375, async (page, request) => {
        const consentWrites = []
        page.on('request', request => {
          if (new URL(request.url()).pathname === `${api}/session/consent` && request.method() === 'POST') {
            consentWrites.push(request.postDataJSON())
          }
        })
        const main = await openProtectedRoute(page)
        await main.getByRole('button', { name: declineName }).or(main.getByRole('link', { name: declineName })).click()
        await expect(page).toHaveURL(url => url.pathname === '/demo')
        assert.ok(consentWrites.every(write => write?.accepted === false), 'Refusal sent an acceptance')
        assert.equal((await readSession(request)).notice_version, null)
        await assertLocked(request)
        await openProtectedRoute(page)
      }))
  } else if (phase === 'restart') {
    await requiresPriorAcceptance('accepted version survives restart and a new browser session', () =>
      withSession('accept', 1440, async (page, request) => {
        assert.equal((await readSession(request)).notice_version, version)
        await page.goto(courses)
        await expect(page.getByRole('button', { name: 'New course', exact: true })).toBeVisible()
      }))
    await check('unaccepted actor stays locked after restart and a new session', () => withSession('decline', 375,
      async (_page, request) => {
        assert.equal((await readSession(request)).notice_version, null)
        await assertLocked(request)
      }))
    for (const width of [375, 1440]) {
      await requiresPriorAcceptance(`F11-SOURCE-01 opens the exact cited section of both documents at ${width}px`, () =>
        withSession('accept', width, checkExactSources))
    }
  } else {
    assert.equal(phase, 'renew')
    await check('session reports the active notice version after version change', () => withSession('decline', 375,
      async (_page, request) => {
        assert.equal((await readSession(request)).current_notice_version, version)
        await assertLocked(request)
      }))
    await requiresPriorAcceptance('old consent is denied until the user accepts the new notice in the browser', () =>
      withSession('accept', 375, async (page, request) => {
        const state = await readSession(request)
        assert.notEqual(state.notice_version, version)
        await assertLocked(request)
        assert.equal(state.current_notice_version, version)
        await expectConsentError(await request('/session/consent', 'POST', {
          accepted: true, notice_version: previousVersion,
        }), 422, 'consent_invalid', 'POST /session/consent with the old notice')
        await openProtectedRoute(page)
        await expect(page.getByRole('main').getByText(displayedVersion)).toBeVisible({ timeout: 5000 })
        await acceptNotice(page, request)
        await expect(page.getByRole('link', { name: 'Synthetic section navigation', exact: true })).toBeVisible()
      }))
  }
} finally {
  await browser?.close()
  if (server.listening) {
    server.close()
    await once(server, 'close')
  }
  await app.close()
}

console.log(`${phase}: ${passes} passed, ${failures} failed, ${blocked} blocked`)
process.exitCode = failures || blocked ? 1 : 0

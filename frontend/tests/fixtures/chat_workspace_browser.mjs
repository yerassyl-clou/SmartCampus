import assert from 'node:assert/strict'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium, expect } from '@playwright/test'
import { createServer } from 'vite'
import { workspaceTranslator } from '../../src/features/courses/workspaceCopy.js'
import { dictionaries } from '../../src/i18n/locale.js'

const { backend, phase, tokens, stateFile, courseId, otherCourseId, citation, captures } =
  JSON.parse(process.env.CHAT_BROWSER_INPUT)
assert.match(backend, /^http:\/\/127\.0\.0\.1:\d+$/)
assert.ok(['notice', 'send', 'reopen', 'sections'].includes(phase))

const host = '127.0.0.1'
const port = 5218
const origin = 'http://' + host + ':' + port
const api = '/api/v2'
const en = dictionaries.en
const workspace = workspaceTranslator('en', key => en[key])
const question = 'Когда сдавать работу?'
const widths = [375, 1440]

Object.assign(process.env, {
  VITE_APP_MODE: 'workspace', VITE_RELEASE_MODE: '', VITE_WORKSPACE_SERVICE: 'true', VITE_WORKSPACE_FIXTURE: '',
  VITE_API_BASE_URL: '', VITE_SUPABASE_URL: origin, VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_browser_test_fixture',
})

const app = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  envDir: false,
  server: { host, port, strictPort: true, hmr: false, proxy: { '/api': backend } },
})

function signedIn(token, id) {
  const expiresAt = Math.floor(Date.now() / 1000) + 3600
  return {
    cookies: [],
    origins: [{ origin, localStorage: [{
      name: 'sb-127-auth-token',
      value: JSON.stringify({
        access_token: token, refresh_token: 'synthetic-browser-refresh', token_type: 'bearer',
        expires_at: expiresAt, expires_in: 3600, user: { id, aud: 'authenticated' },
      }),
    }] }],
  }
}

async function withPage(browser, width, token, user, journey) {
  const context = await browser.newContext({
    viewport: { width, height: width === 375 ? 812 : 1000 },
    storageState: signedIn(token, user),
    timezoneId: 'Asia/Almaty',
  })
  const unexpected = []
  const pageErrors = []
  const calls = []
  let signOuts = 0
  try {
    const page = await context.newPage()
    page.setDefaultTimeout(10_000)
    await page.route('**/*', async route => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.origin !== origin) {
        unexpected.push(url.origin)
        return route.abort()
      }
      // The local fixture supplies synthetic sessions. Only the OAuth broker's
      // sign-out endpoint is replayed; all /api/v2 routes reach FastAPI.
      if (url.pathname === '/auth/v1/logout' && request.method() === 'POST') {
        signOuts += 1
        return route.fulfill({ status: 204 })
      }
      return route.continue()
    })
    page.on('pageerror', error => pageErrors.push(error.message))
    page.on('response', response => {
      const path = new URL(response.url()).pathname
      if (path.startsWith(api + '/')) calls.push([response.request().method(), path, response.status()])
    })
    const data = await journey(page, calls, () => signOuts)
    assert.deepEqual(unexpected, [])
    assert.deepEqual(pageErrors, [])
    return data
  } finally {
    await context.close()
  }
}

function threadRoute(id, parent = courseId) {
  return '/app/courses/' + parent + '/chats/' + id
}

function messagesPath(id) {
  return api + '/threads/' + id + '/messages'
}

async function capture(page, name, width) {
  if (!captures) return
  await mkdir(captures, { recursive: true })
  await page.screenshot({ path: join(captures, name + '-' + width + '.png'), fullPage: true })
}

async function expectSource(page, width) {
  const source = page.getByRole('button', { name: /open source/i }).first()
  await source.focus()
  const response = page.waitForResponse(response => new URL(response.url()).pathname ===
    api + '/documents/' + citation.document_id + '/source')
  await page.keyboard.press('Enter')
  assert.equal((await response).status(), 200)
  const dialog = page.getByRole('dialog')
  await expect(dialog.locator('blockquote')).toHaveText(citation.quote)
  await expect(dialog.getByText(citation.page_or_section, { exact: true })).toBeVisible()
  await capture(page, 'workspace-source', width)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(source).toBeFocused()
}

async function checkCourseAndDeadline(page, width) {
  const courseName = 'Synthetic workspace course ' + width
  const revisedName = courseName + ' revised'
  const deadlineTitle = 'Synthetic submission ' + width
  const dialog = page.getByRole('dialog')
  await page.goto(origin + '/app/courses')
  await page.getByRole('button', { name: workspace('newCourse') }).click()
  await dialog.getByLabel(workspace('courseName')).fill(courseName)
  await dialog.getByRole('button', { name: workspace('save') }).click()
  await page.getByRole('link', { name: courseName, exact: true }).click()
  await expect(page.getByRole('heading', { name: courseName })).toBeVisible()
  const courseUrl = page.url()

  await page.getByRole('button', { name: workspace('rename') }).click()
  await dialog.getByLabel(workspace('courseName')).fill(revisedName)
  await dialog.getByRole('button', { name: workspace('save') }).click()
  await expect(page.getByRole('heading', { name: revisedName })).toBeVisible()
  await page.getByRole('button', { name: workspace('newDeadline') }).click()
  await dialog.getByLabel(workspace('title'), { exact: true }).fill(deadlineTitle)
  await dialog.getByLabel(workspace('date'), { exact: true }).fill('2099-12-31')
  await dialog.getByRole('button', { name: workspace('save') }).click()

  const deadline = page.getByRole('listitem').filter({ hasText: deadlineTitle })
  await expect(deadline.locator('time')).toHaveAttribute('datetime', '2099-12-31')
  await expect(deadline.getByText(workspace('manual'), { exact: true })).toBeVisible()
  await deadline.getByRole('button', { name: workspace('complete') }).click()
  await expect(deadline.getByRole('button', { name: workspace('reopen') })).toBeVisible()
  await page.getByRole('navigation', { name: en.workspace }).getByRole('link', { name: en.deadlines }).click()
  await page.reload()
  await expect(deadline.getByRole('button', { name: workspace('reopen') })).toBeVisible()
  await expect(deadline.getByText(revisedName, { exact: false })).toBeVisible()
  await capture(page, 'workspace-deadline-completed', width)
  await deadline.getByRole('button', { name: workspace('reopen') }).click()
  await expect(deadline.getByRole('button', { name: workspace('complete') })).toBeVisible()
  await deadline.getByRole('button', { name: workspace('deleteDeadline') }).click()
  await dialog.getByRole('button', { name: workspace('deleteDeadline') }).click()
  await expect(deadline).toHaveCount(0)

  await page.goto(courseUrl)
  await expect(page.getByRole('heading', { name: revisedName })).toBeVisible()
  await page.getByRole('button', { name: workspace('deleteCourse') }).click()
  await dialog.getByRole('button', { name: workspace('deleteCourse') }).click()
  await expect(page.getByRole('heading', { name: workspace('missingCourse') })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: workspace('missingCourse') })).toBeVisible()
}

async function checkDocumentCandidates(page, width) {
  await page.goto(origin + '/app/courses/' + otherCourseId)
  await expect(page.getByRole('heading', { name: workspace('suggestions') })).toBeVisible()
  await expect(page.getByText(workspace('serviceUploadHeld'), { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: workspace('upload'), exact: true })).toHaveCount(0)
  const explicit = 'Submit portfolio ' + width + ' on 2099-12-30.'
  const relative = 'Review portfolio ' + width + ' in week 8.'
  const documents = page.locator('#documents')
  const suggestions = documents.getByRole('listitem')
  const explicitItem = suggestions.filter({ has: page.getByText(explicit, { exact: true }) })
  const relativeItem = suggestions.filter({ has: page.getByText(relative, { exact: true }) })
  const dialog = page.getByRole('dialog')

  const source = explicitItem.getByRole('button', { name: en.source, exact: true })
  await source.focus()
  await page.keyboard.press('Enter')
  await expect(dialog.getByText('section 4', { exact: true })).toBeVisible()
  await expect(dialog.locator('blockquote')).toHaveText(explicit + ' ' + relative)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(documents).toHaveCount(1)
  await expect(source).toBeFocused()

  await expect(relativeItem.getByRole('button', { name: workspace('confirm'), exact: true })).toBeDisabled()
  await relativeItem.getByRole('button', { name: workspace('reject'), exact: true }).click()
  const rejected = page.waitForResponse(response => response.request().method() === 'POST' &&
    /^\/api\/v2\/candidates\/[a-f0-9-]{36}\/reject$/.test(new URL(response.url()).pathname))
  await dialog.getByRole('button', { name: workspace('reject'), exact: true }).click()
  assert.equal((await rejected).status(), 200)
  await expect(relativeItem).toHaveCount(0)
  await explicitItem.getByRole('button', { name: workspace('confirm'), exact: true }).click()
  const accepted = page.waitForResponse(response => response.request().method() === 'POST' &&
    /^\/api\/v2\/candidates\/[a-f0-9-]{36}\/confirm$/.test(new URL(response.url()).pathname))
  await dialog.getByRole('button', { name: workspace('confirm'), exact: true }).click()
  assert.equal((await accepted).status(), 201)
  await expect(explicitItem).toHaveCount(0)

  await page.reload()
  const confirmed = page.getByRole('listitem').filter({
    hasText: explicit, has: page.getByText(workspace('extracted'), { exact: true }),
  })
  await expect(confirmed.locator('time')).toHaveAttribute('datetime', '2099-12-30')
  await expect(page.getByText(workspace('serviceUploadHeld'), { exact: true })).toBeVisible()
  await expect(relativeItem).toHaveCount(0)
  await expect(explicitItem).toHaveCount(0)
  await capture(page, 'workspace-confirmed-extraction', width)
}

async function sendFromApplication(page, calls, width) {
  await checkCourseAndDeadline(page, width)
  console.log(width + ' px PASS: normal course create, reopen, rename and delete; deadline creation, completion, reopen and deletion')
  await checkDocumentCandidates(page, width)
  console.log(width + ' px PASS: real source excerpt, explicit date confirmation, relative rejection, persisted provenance and held upload')
  await page.goto(origin + '/app/courses')
  await page.getByRole('link', { name: 'Methods', exact: true })
    .and(page.locator('[href="/app/courses/' + courseId + '"]')).click()
  await expect(page.getByRole('heading', { name: 'Methods' })).toBeVisible()
  await page.getByRole('button', { name: en.newChat }).click()
  await expect(page).toHaveURL(new RegExp('/app/courses/' + courseId + '/chats/[a-f0-9-]{36}$'))
  const id = new URL(page.url()).pathname.split('/').at(-1)
  assert.notEqual(id, courseId)
  await expect(page.getByRole('heading', { name: en.chat })).toBeVisible()
  const ru = dictionaries.ru
  await page.getByRole('combobox').selectOption('ru')
  const input = page.getByRole('textbox', { name: ru.chatQuestion, exact: true })
  await input.fill(question)

  const keys = []
  let failRead = width === 375
  await page.route(url => url.pathname === messagesPath(id), async route => {
    if (route.request().method() !== 'POST') {
      if (!failRead || !keys.length) return route.fallback()
      failRead = false
      return route.fulfill({ status: 429, json: { error: { code: 'chat_limit' }, request_id: 'read-limit' } })
    }
    keys.push((await route.request().allHeaders())['idempotency-key'])
    assert.deepEqual(route.request().postDataJSON(), { question, locale: 'ru' })
    if (width === 375 || keys.length !== 1) return route.fallback()
    // The backend commits the reply and the browser loses its acknowledgement.
    assert.equal((await route.fetch({ maxRetries: 0 })).status(), 200)
    return route.abort()
  })
  await page.getByRole('button', { name: ru.send, exact: true }).click()
  await expect(page.getByRole('alert')).toHaveText(width === 375 ? ru.chatHistoryUnavailable : ru.chatRetryPending)
  await page.getByRole('button', { name: ru.retry, exact: true }).click()
  await expect(page.getByText(question, { exact: true })).toHaveCount(1)
  await expect(page.getByRole('button', { name: ru.chatOpenSource, exact: true })).toBeVisible()
  assert.equal(keys.length, width === 375 ? 1 : 2)
  assert.match(keys[0], /^[a-f0-9-]{36}$/)
  if (width !== 375) assert.equal(keys[0], keys[1])
  assert.ok(calls.some(([method, path, code]) => method === 'POST' && path === messagesPath(id) && code === 200))
  const history = await page.request.get(origin + messagesPath(id), {
    headers: { Authorization: 'Bearer ' + tokens.owner },
  })
  assert.equal(history.status(), 200)
  const { data } = await history.json()
  assert.deepEqual(data.items.map(item => item.role), ['user', 'assistant'])
  assert.equal(data.items[0].text, question)
  assert.equal(data.items[1].locale, 'ru')
  assert.deepEqual(data.items[1].citations, [citation])
  return id
}

async function reopenFromApplication(page, calls, signOuts, width, id) {
  await page.goto(origin + threadRoute(id))
  await expect(page.getByText(question, { exact: true })).toHaveCount(1)
  assert.ok(calls.some(([method, path, code]) => method === 'GET' && path === messagesPath(id) && code === 200))
  await expectSource(page, width)

  for (const locale of ['ru', 'kk', 'en']) {
    const dictionary = dictionaries[locale]
    await page.getByRole('combobox').selectOption(locale)
    await expect(page.locator('html')).toHaveAttribute('lang', locale)
    await expect(page.getByRole('heading', { name: dictionary.chat })).toBeVisible()
    for (const theme of ['light', 'dark']) {
      await expect(page.locator('html')).toHaveAttribute('data-sc-theme', theme)
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
      if (locale === 'kk' && theme === 'dark') await capture(page, 'workspace-chat-kk-dark', width)
      await page.getByRole('button', { name: dictionary.theme + ' · ' + dictionary[theme], exact: true }).click()
    }
  }
  const composer = page.getByRole('textbox', { name: en.chatQuestion, exact: true })
  await composer.fill('Second provider check')
  const failed = page.waitForResponse(response => response.request().method() === 'POST' &&
    new URL(response.url()).pathname === messagesPath(id))
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  const response = await failed
  assert.equal(response.status(), 503)
  assert.equal((await response.json()).error.code, 'provider_unavailable')
  await expect(page.getByRole('alert')).toHaveText(en.chatProviderUnavailable)
  await expect(composer).toHaveValue('Second provider check')
  await expect(page.getByRole('list', { name: en.chatTranscript }).getByText(
    'Second provider check', { exact: true },
  )).toHaveCount(0)
  await expect(page.getByText(question, { exact: true })).toHaveCount(1)

  const checked = calls.length
  await page.goto(origin + threadRoute(id, otherCourseId))
  await expect(page.getByRole('alert')).toHaveText(en.chatMissing)
  await expect(page.getByText(question, { exact: true })).toHaveCount(0)
  assert.ok(!calls.slice(checked).some(([, path]) => path === messagesPath(id)))

  await page.goto(origin + '/app/admin')
  await expect(page.getByRole('status')).toHaveText(en.denied)
  await expect(page.getByRole('table')).toHaveCount(0)
  await expect(page.getByText(en.export, { exact: true })).toHaveCount(0)
  assert.ok(!calls.some(([, path]) => path.startsWith(api + '/admin/')))

  await page.goto(origin + threadRoute(id))
  await expect(page.getByText(question, { exact: true })).toHaveCount(1)
  await page.getByRole('button', { name: en.logout, exact: true }).click()
  await expect(page).toHaveURL(origin + '/signin')
  assert.equal(signOuts(), 1)
  await page.goto(origin + threadRoute(id))
  await expect(page.getByRole('status')).toHaveText(en.authRequired)
  await expect(page.getByText(question, { exact: true })).toHaveCount(0)
}

let browser
try {
  await app.listen()
  browser = await chromium.launch()
  if (phase === 'sections') {
    const threads = JSON.parse(await readFile(stateFile, 'utf8'))
    await withPage(browser, 1440, tokens.owner, 'synthetic-owner', async page => {
      await page.goto(origin + threadRoute(threads[375]))
      await page.getByRole('button', { name: en.chatOpenSource, exact: true }).click()
      await expect(page.getByRole('dialog').getByRole('alert')).toHaveText(en.chatSourceUnavailable)
      await expect(page.locator('blockquote')).toHaveCount(0)
      await page.goto(origin + '/app/courses/' + courseId)
      const candidate = page.locator('#documents li').filter({ hasText: citation.quote })
      await candidate.getByRole('button', { name: en.source, exact: true }).click()
      await expect(page.locator('#documents').getByRole('alert')).toHaveText(workspace('sourceGone'))
      await expect(page.getByRole('dialog')).toHaveCount(0)
    })
    console.log('F11-SOURCE-01 reproduced: citation and date target the second chunk. Both reject the first.')
  } else if (phase === 'notice') {
    await withPage(browser, 375, tokens.owner, 'synthetic-participant', async (page, calls) => {
      const open = async () => {
        await page.goto(origin + '/app/courses')
        await expect(page.getByRole('heading', { name: en.privacy + ' · v2.0.0' })).toBeVisible()
        await expect(page.getByText(en.privacyText, { exact: true })).toBeVisible()
        await expect(page.getByRole('button', { name: workspace('newCourse') })).toHaveCount(0)
      }
      const accept = async () => {
        await page.getByRole('button', { name: 'Accept', exact: true }).click()
        await expect(page.getByRole('button', { name: workspace('newCourse') })).toBeVisible()
      }
      await open()
      await page.getByRole('link', { name: 'Decline' }).click()
      await expect(page).toHaveURL(origin + '/demo')
      await open()
      assert.ok(calls.every(([method, path]) => method === 'GET' && path === api + '/session'))
      await accept()
      // #57 persists only owner membership. Inject an old version for one read to exercise renewal UI.
      await page.route('**/api/v2/session', async route => {
        const response = await route.fetch()
        const json = await response.json()
        json.data.notice_version = 'v1.0.0'
        await route.fulfill({ response, json })
      }, { times: 1 })
      const start = calls.length
      await open()
      assert.ok(calls.slice(start).every(([, path]) => path === api + '/session'))
      await accept()
      assert.equal(calls.filter(([method, path, status]) =>
        method === 'POST' && path === api + '/session/consent' && status === 200).length, 2)
    })
    console.log('PASS: notice, decline, explicit acceptance, synthetic stale notice and re-verification')
  } else if (phase === 'send') {
    const threads = {}
    for (const width of widths) {
      threads[width] = await withPage(browser, width, tokens.owner, 'synthetic-owner',
        (page, calls) => sendFromApplication(page, calls, width))
      console.log(width === 375 ? '375 px PASS: acknowledged POST, GET 429, GET-only retry' :
        '1440 px PASS: lost acknowledgement, two POSTs with one key')
    }
    await writeFile(stateFile, JSON.stringify(threads))
  } else {
    const threads = JSON.parse(await readFile(stateFile, 'utf8'))
    for (const width of widths) {
      await withPage(browser, width, tokens.owner, 'synthetic-owner',
        (page, calls, signOuts) => reopenFromApplication(page, calls, signOuts, width, threads[width]))
      console.log(width + ' px PASS: fresh synthetic session, verified quotation and locator, EN/RU/KK in both themes, provider 503, mismatch, admin denial, sign-out')
    }
    await withPage(browser, 375, tokens.foreign, 'synthetic-foreign-owner', async (page, calls) => {
      await page.goto(origin + threadRoute(threads[375]))
      await expect(page.getByRole('alert')).toHaveText(en.chatMissing)
      await expect(page.getByText(question, { exact: true })).toHaveCount(0)
      assert.ok(calls.some(([, path, status]) => path === api + '/courses/' + courseId + '/threads' && status === 404))
      assert.ok(!calls.some(([, path]) => path === messagesPath(threads[375])))
    })
    console.log('PASS: separate synthetic owner cannot read the original thread or source')
  }
} finally {
  await browser?.close()
  await app.close()
}

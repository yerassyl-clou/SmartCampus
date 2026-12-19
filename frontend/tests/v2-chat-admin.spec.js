import assert from 'node:assert/strict'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'
import { test, expect } from '@playwright/test'
import { allowedReturn, matchRoute } from '../src/app/v2Routes.js'
import { createChatClient } from '../src/features/chat/chatClient.js'
import { dictionaries } from '../src/i18n/locale.js'

const threadPath = '/app/courses/design-methods/chats/brief-thread'
const adminPath = '/app/admin'
const sessionPath = '/api/v2/session'
const fixtureToken = 'final12-test-access'
const alternateToken = 'final12-other-access'
const authStorageKey = 'sb-127-auth-token'
const en = dictionaries.en

async function fixture(page, origin, { role, verify, tokens = [fixtureToken] } = {}) {
  if (role) {
    await page.addInitScript(({ origin, token, storageKey }) => {
      if (location.origin !== origin || sessionStorage.getItem('final12-session-seeded')) return
      sessionStorage.setItem('final12-session-seeded', '1')
      localStorage.setItem(storageKey, JSON.stringify({
        access_token: token, refresh_token: 'final12-test-refresh', token_type: 'bearer',
        expires_at: Math.floor(Date.now() / 1000) + 3600, expires_in: 3600,
        user: { id: 'synthetic-actor', aud: 'authenticated' },
      }))
    }, { origin, token: fixtureToken, storageKey: authStorageKey })
  }
  const calls = []
  await page.route('**/*', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const isServiceCall = /^\/(?:api|auth)(?:\/|$)/.test(url.pathname)
    if (url.origin === origin && request.method() === 'GET' && !isServiceCall) return route.continue()
    calls.push([request.method(), url.pathname])
    if (url.origin !== origin || request.method() !== 'GET' || url.pathname !== sessionPath) return route.abort()
    expect(tokens.map(token => 'Bearer ' + token)).toContain(request.headers().authorization)
    const status = await verify?.() ?? 200
    return route.fulfill({
      status,
      headers: { 'cache-control': 'no-store' },
      json: { data: { verified: true, allowed_mode: 'workspace', role }, request_id: 'final12-fixture' },
    })
  })
  return calls
}

function assertOnlyVerification(calls) {
  expect(calls.length).toBeGreaterThan(0)
  expect(calls.filter(([method, path]) => method !== 'GET' || path !== sessionPath)).toEqual([])
}

test('a thread URL preserves both route IDs and can safely resume after sign-in', () => {
  expect(matchRoute(threadPath).params).toEqual({ courseId: 'design-methods', threadId: 'brief-thread' })
  expect(allowedReturn(threadPath)).toBe(threadPath)
})

test('the chat client accepts an injected verified call without importing an auth adapter', async () => {
  const threadId = '00000000-0000-0000-0000-000000000004'
  const signal = new AbortController().signal
  const sent = []
  const envelope = { data: { items: [], next_cursor: null }, request_id: 'fixture' }
  const client = createChatClient((...args) => {
    sent.push(args)
    return Promise.resolve(envelope)
  })
  expect(await client.listMessages(threadId, { cursor: '2', limit: 1, signal })).toBe(envelope)
  await assert.rejects(client.sendMessage(threadId, { question: '' }), { code: 'invalid-input' })
  expect(sent).toEqual([['GET', '/threads/' + threadId + '/messages?cursor=2&limit=1', { signal }]])
})

test('signed-out visitors see only the access state on private chat and analytics routes', async ({ page, baseURL }) => {
  const calls = await fixture(page, baseURL)
  for (const path of [threadPath, adminPath]) {
    await page.goto(path)
    await expect(page.getByRole('status')).toHaveText(en.authRequired)
    await expect(page.getByRole('link', { name: en.signin }).last()).toHaveAttribute('href', '/signin?next=' + encodeURIComponent(path))
    await expect(page.getByRole('link', { name: en.admin })).toHaveCount(0)
    await expect(page.getByText(en.chatHistoryUnavailable)).toHaveCount(0)
    await expect(page.getByText(en.analyticsUnavailable)).toHaveCount(0)
  }
  expect(calls).toEqual([])
})

test('a verified student sees denial without analytics output or export', async ({ page, baseURL }) => {
  const calls = await fixture(page, baseURL, { role: 'student' })
  await page.goto(adminPath)
  await expect(page.getByRole('status')).toHaveText(en.denied)
  await expect(page.getByRole('link', { name: en.admin })).toHaveCount(0)
  await expect(page.getByRole('table')).toHaveCount(0)
  await expect(page.getByText(en.export, { exact: true })).toHaveCount(0)
  assertOnlyVerification(calls)
})

test('analytics stays behind server verification and explains unavailable data after auth recovery', async ({ page, baseURL }) => {
  let finish
  const firstVerification = new Promise((resolve) => { finish = resolve })
  let recovered = false
  const calls = await fixture(page, baseURL, { role: 'admin', verify: () => recovered ? 200 : firstVerification })
  await page.goto(adminPath)
  await expect.poll(() => calls.length).toBeGreaterThan(0)
  await expect(page.getByRole('status')).toHaveText(en.authChecking)
  await expect(page.getByRole('heading', { name: en.admin })).toHaveCount(0)
  await expect(page.getByRole('link', { name: en.admin })).toHaveCount(0)
  finish(503)
  await expect(page.getByRole('status')).toHaveText(en.authUnavailable)
  const beforeRetry = calls.length
  recovered = true
  await page.getByRole('button', { name: en.retry }).click()
  await expect(page.getByRole('heading', { name: en.admin })).toBeVisible()
  await expect(page.getByRole('status')).toHaveText(en.analyticsUnavailable)
  await expect(page.getByRole('link', { name: en.admin })).toBeVisible()
  await expect(page.getByRole('table')).toHaveCount(0)
  await expect(page.getByText(en.export, { exact: true })).toHaveCount(0)
  await expect(page.getByText(en.from, { exact: true })).toHaveCount(0)
  expect(calls.length).toBeGreaterThan(beforeRetry)
  assertOnlyVerification(calls)
})

for (const width of [375, 1440]) {
  test('chat history has a localized unavailable state and working recovery links at ' + width + 'px', async ({ page, baseURL }) => {
    await page.setViewportSize({ width, height: width === 375 ? 812 : 1000 })
    const calls = await fixture(page, baseURL, { role: 'student' })
    await page.goto(threadPath)
    await expect(page.getByRole('status')).toHaveText(en.chatHistoryUnavailable)
    const back = page.getByRole('link', { name: en.backCourse })
    await expect(back).toHaveAttribute('href', '/app/courses/design-methods')
    await back.focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(baseURL + '/app/courses/design-methods')
    await page.goto(threadPath)
    await expect(page.getByRole('status')).toHaveText(en.chatHistoryUnavailable)
    for (const locale of ['ru', 'kk', 'en']) {
      const dict = dictionaries[locale]
      await page.getByRole('combobox').selectOption(locale)
      await expect(page.getByRole('status')).toHaveText(dict.chatHistoryUnavailable)
      const theme = page.getByRole('button', { name: dict.theme + ' · ' + dict.light, exact: true })
      await theme.click()
      await expect(page.locator('html')).toHaveAttribute('data-sc-theme', 'dark')
      await expect(page.getByRole('link', { name: dict.tryExampleChat })).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
      await page.getByRole('button', { name: dict.theme + ' · ' + dict.dark, exact: true }).click()
      await expect(page.locator('html')).toHaveAttribute('data-sc-theme', 'light')
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
    }
    assertOnlyVerification(calls)
    const beforeReplay = calls.length
    const replay = page.getByRole('link', { name: en.tryExampleChat })
    await replay.focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(baseURL + '/demo/course/design-research')
    await expect(page.getByText(en.synthetic, { exact: true })).toBeVisible()
    await page.getByRole('button', { name: en.samplePrompt }).click()
    await expect(page.getByText(en.answer, { exact: true })).toBeVisible()
    expect(calls).toHaveLength(beforeReplay)
  })
}

test.describe('verified chat writes on the normal application routes', () => {
  let server, serviceOrigin
  const courseId = '00000000-0000-0000-0000-000000000001'
  const threadId = '00000000-0000-0000-0000-000000000002'
  const coursePath = '/app/courses/' + courseId
  const chatsPath = coursePath + '/chats/'
  const savedThreadPath = chatsPath + threadId
  const courseApiPath = '/api/v2/courses/' + courseId
  const threadsPath = courseApiPath + '/threads'
  const messagesPath = '/api/v2/threads/' + threadId + '/messages'

  test.beforeAll(async () => {
    const { createServer } = await import('vite')
    const env = {
      VITE_APP_MODE: 'workspace', VITE_WORKSPACE_SERVICE: 'true', VITE_WORKSPACE_FIXTURE: '',
      VITE_RELEASE_MODE: '', VITE_API_BASE_URL: '',
      VITE_SUPABASE_URL: 'http://127.0.0.1',
      VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_browser_test_fixture',
    }
    const previous = Object.fromEntries(Object.keys(env).map(key => [key, process.env[key]]))
    Object.assign(process.env, env)
    try {
      server = await createServer({
        configFile: false,
        envDir: false,
        server: { host: '127.0.0.1', port: 5200, hmr: false },
      })
    } finally {
      for (const [key, value] of Object.entries(previous)) {
        if (value === undefined) delete process.env[key]
        else process.env[key] = value
      }
    }
    await server.listen()
    serviceOrigin = 'http://127.0.0.1:' + server.httpServer.address().port
  })

  test.afterAll(async () => {
    await server?.close()
  })

  async function threadService(page, testInfo, failure) {
    const posts = []
    const navigations = []
    const storePath = testInfo.outputPath('thread-records.json')
    await mkdir(dirname(storePath), { recursive: true })
    await writeFile(storePath, '[]')
    const readThreads = async () => JSON.parse(await readFile(storePath, 'utf8'))
    const pageData = items => ({ items, next_cursor: null })
    const tokens = [fixtureToken, alternateToken]
    await fixture(page, serviceOrigin, { role: 'student', tokens })
    page.on('request', request => {
      const url = new URL(request.url())
      if (request.isNavigationRequest() && request.frame() === page.mainFrame() &&
          url.origin === serviceOrigin && url.pathname.startsWith(chatsPath)) navigations.push(url.pathname)
    })
    await page.route(url => url.origin === serviceOrigin && url.pathname.startsWith('/api/v2/'), async route => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === sessionPath) return route.fallback()
      const owner = tokens.find(token => request.headers().authorization === 'Bearer ' + token)
      expect(owner).toBeDefined()
      const reply = (data, status = 200) => route.fulfill({
        status, json: { data, request_id: 'chat-creation-fixture' },
      })
      const records = await readThreads()
      if (request.method() === 'GET') {
        if (path === threadsPath) return reply(pageData(records.filter(row => row.owner === owner).map(row => row.thread)))
        if (path === courseApiPath) return reply({ id: courseId, name: 'Synthetic course' })
        if (['/api/v2/deadlines', courseApiPath + '/documents', courseApiPath + '/candidates'].includes(path) ||
            records.some(row => row.owner === owner && path === '/api/v2/threads/' + row.thread.id + '/messages')) {
          return reply(pageData([]))
        }
        return route.abort()
      }

      expect(request.method()).toBe('POST')
      expect(path).toBe(threadsPath)
      const key = request.headers()['idempotency-key']
      expect(key).toMatch(/^[a-f0-9-]{36}$/)
      const body = request.postDataJSON()
      expect(body).toEqual({})
      const operation = { owner, key, path, body }
      posts.push(operation)
      const previous = records.find(record => record.owner === owner && record.key === key)
      if (previous) {
        expect(path).toBe(previous.path)
        expect(body).toEqual(previous.body)
        return reply(previous.thread, 201)
      }
      if (posts.length === 1 && failure === 'rejection') {
        return route.fulfill({ status: 429, json: { error: { code: 'thread_limit' }, request_id: 'chat-creation-429' } })
      }

      const thread = { id: crypto.randomUUID(), course_id: courseId }
      await writeFile(storePath, JSON.stringify([...records, { ...operation, thread }]))
      if (posts.length === 1) {
        if (failure === 'lost') return route.abort('connectionreset')
        if (failure === 'truncated') {
          return route.fulfill({ status: 201, contentType: 'application/json', body: '{"data":' })
        }
        if (failure === 'invalid-row') return reply({ ...thread, id: null }, 201)
      }
      return reply(thread, 201)
    })
    await page.goto(serviceOrigin + coursePath)
    const newChat = page.getByRole('button', { name: en.newChat, exact: true })
    await expect(newChat).toBeEnabled()
    return { newChat, posts, navigations, readThreads }
  }

  async function expectOpenedThread(page, navigations, thread) {
    await expect(page.getByRole('textbox', { name: en.chatQuestion, exact: true })).toBeVisible()
    expect.soft(new URL(page.url()).pathname).toBe(chatsPath + thread.id)
    expect.soft(navigations).toEqual([chatsPath + thread.id])
  }

  for (const [failure, description, widths] of [
    ['truncated', 'truncated HTTP 201', [375, 1440]],
    ['lost', 'lost transport acknowledgement', [375, 1440]],
    ['invalid-row', 'HTTP 201 with a malformed thread row', [1440]],
  ]) {
    for (const width of widths) {
      test('thread creation recovers the original after ' + description + ' at ' + width + 'px', async ({ page }, testInfo) => {
        await page.setViewportSize({ width, height: width === 375 ? 812 : 1000 })
        const { newChat, posts, navigations, readThreads } = await threadService(page, testInfo, failure)
        await newChat.click()
        await expect(page.getByRole('alert')).toHaveText(en.chatCreateFailed)
        const committed = await readThreads()
        expect(committed).toHaveLength(1)
        expect(posts).toHaveLength(1)
        expect(navigations).toEqual([])

        await newChat.click()
        await expectOpenedThread(page, navigations, committed[0].thread)
        expect.soft(posts).toEqual([posts[0], posts[0]])
        expect(await readThreads()).toEqual(committed)
      })
    }
  }

  test('thread creation starts a fresh operation after local validation, definitive rejection and success', async ({ page }, testInfo) => {
    const { newChat, posts, navigations, readThreads } = await threadService(page, testInfo, 'rejection')
    await page.evaluate(() => {
      const randomUUID = crypto.randomUUID
      crypto.randomUUID = () => {
        crypto.randomUUID = randomUUID
        return 'invalid-operation-key'
      }
    })
    await newChat.click()
    await expect(page.getByRole('alert')).toHaveText(en.chatCreateFailed)
    expect(posts).toEqual([])
    expect(await readThreads()).toEqual([])

    await newChat.click()
    await expect(page.getByRole('alert')).toHaveText(en.chatLimit)
    expect(posts).toHaveLength(1)
    expect(await readThreads()).toEqual([])
    expect(navigations).toEqual([])

    await newChat.click()
    await expect(page.getByRole('textbox', { name: en.chatQuestion, exact: true })).toBeVisible()
    const first = await readThreads()
    expect(first).toHaveLength(1)
    await expectOpenedThread(page, navigations, first[0].thread)
    expect(posts[1].key).not.toBe(posts[0].key)

    await page.getByRole('link', { name: en.backCourse }).click()
    await newChat.click()
    await expect(page.getByRole('textbox', { name: en.chatQuestion, exact: true })).toBeVisible()
    const second = await readThreads()
    expect(second).toHaveLength(2)
    expect(second[0]).toEqual(first[0])
    expect(posts).toHaveLength(3)
    expect(new Set(posts.map(post => post.key)).size).toBe(3)
    await expect(page).toHaveURL(serviceOrigin + chatsPath + second[1].thread.id)
    expect(navigations).toEqual(second.map(row => chatsPath + row.thread.id))
  })

  test('thread creation keeps pending operations isolated when the account changes', async ({ page }, testInfo) => {
    const { newChat, posts, navigations, readThreads } = await threadService(page, testInfo, 'lost')
    await newChat.click()
    await expect(page.getByRole('alert')).toHaveText(en.chatCreateFailed)
    const first = await readThreads()
    expect(first).toHaveLength(1)

    // Simulate the auth SDK's cross-tab sign-in notification on the same course URL.
    await page.evaluate(({ key, token }) => {
      const session = JSON.parse(localStorage.getItem(key))
      session.access_token = token
      session.user.id = 'other-synthetic-actor'
      localStorage.setItem(key, JSON.stringify(session))
      const channel = new BroadcastChannel(key)
      channel.postMessage({ event: 'SIGNED_IN', session })
      channel.close()
    }, { key: authStorageKey, token: alternateToken })
    await expect(page.getByRole('alert')).toHaveCount(0)
    await newChat.click()
    await expect(page.getByRole('textbox', { name: en.chatQuestion, exact: true })).toBeVisible()
    const second = await readThreads()
    expect(second.map(({ owner }) => owner)).toEqual([fixtureToken, alternateToken])
    expect(second[0]).toEqual(first[0])
    expect(posts).toHaveLength(2)
    expect(posts[1].key).not.toBe(posts[0].key)
    await expectOpenedThread(page, navigations, second[1].thread)
  })

  async function chatService(page, testInfo, { failure } = {}) {
    const posts = []
    const historyStatuses = []
    const storePath = testInfo.outputPath('chat-records.json')
    await mkdir(dirname(storePath), { recursive: true })
    await writeFile(storePath, '[]')
    const readPairs = async () => JSON.parse(await readFile(storePath, 'utf8'))
    const readMessages = async () => (await readPairs()).flatMap(pair => pair.messages)

    await fixture(page, serviceOrigin, { role: 'student' })
    async function reply(route, data) {
      expect(route.request().headers().authorization).toBe('Bearer ' + fixtureToken)
      return route.fulfill({ json: { data, request_id: 'chat-recovery-fixture' } })
    }
    await page.route(url => url.origin === serviceOrigin &&
      url.pathname === '/api/v2/courses/' + courseId + '/threads', route =>
      reply(route, { items: [{ id: threadId, course_id: courseId }], next_cursor: null }))
    await page.route(url => url.origin === serviceOrigin && url.pathname === messagesPath, async route => {
      const request = route.request()
      expect(request.headers().authorization).toBe('Bearer ' + fixtureToken)
      if (request.method() === 'GET') {
        if (failure === 'history' && posts.length === 1 && !historyStatuses.includes(429)) {
          historyStatuses.push(429)
          return route.fulfill({
            status: 429,
            json: { error: { code: 'rate_limit' }, request_id: 'chat-history-429' },
          })
        }
        historyStatuses.push(200)
        return reply(route, { items: await readMessages(), next_cursor: null })
      }
      expect(request.method()).toBe('POST')
      const key = request.headers()['idempotency-key']
      expect(key).toMatch(/^[a-f0-9-]{36}$/)
      const body = request.postDataJSON()
      posts.push({ key, body })
      const pairs = await readPairs()
      const previous = pairs.find(pair => pair.key === key)
      if (previous) {
        expect(body).toEqual(previous.body)
        return reply(route, previous.receipt)
      }
      const receipt = {
        id: crypto.randomUUID(), kind: 'insufficient', text: 'Fixture response to ' + body.question,
        locale: body.locale, citations: [],
      }
      const user = { id: crypto.randomUUID(), role: 'user', text: body.question }
      const messages = [user, { ...receipt, role: 'assistant' }]
      await writeFile(storePath, JSON.stringify([...pairs, { key, body, receipt, messages }]))
      if (failure === 'acknowledgement' && posts.length === 1) return route.abort()
      return reply(route, receipt)
    })
    await page.goto(serviceOrigin + savedThreadPath)
    await expect(page.getByRole('textbox', { name: en.chatQuestion, exact: true })).toBeVisible()
    return { historyStatuses, posts, readMessages }
  }

  async function submit(page, dictionary, question) {
    await page.getByRole('textbox', { name: dictionary.chatQuestion, exact: true }).fill(question)
    await page.getByRole('button', { name: dictionary.send, exact: true }).click()
  }

  test('a changed interface language governs subsequent EN, RU and KK wire bodies', async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 375, height: 812 })
    const { posts } = await chatService(page, testInfo)
    const turns = [
      { question: 'When is the brief due?', locale: 'en' },
      { question: 'Когда сдавать работу?', locale: 'ru' },
      { question: 'Жұмысты қашан тапсырамын?', locale: 'kk' },
      { question: 'Where is the brief stored?', locale: 'en' },
    ]
    for (const { question, locale } of turns) {
      await page.locator('header select').selectOption(locale)
      await expect(page.locator('html')).toHaveAttribute('lang', locale)
      await submit(page, dictionaries[locale], question)
      await expect(page.getByText('Fixture response to ' + question, { exact: true })).toBeVisible()
    }
    // The V2 Question schema uses the lowercase enum en, ru, kk.
    expect(posts.map(({ body }) => body)).toEqual(turns)
  })

  test('an acknowledged POST followed by history 429 recovers by reading only', async ({ page }, testInfo) => {
    const { historyStatuses, posts, readMessages } = await chatService(page, testInfo, { failure: 'history' })
    const question = 'Recover a saved reply'
    await submit(page, en, question)
    const problem = await page.getByRole('alert').textContent()
    expect(historyStatuses).toEqual([200, 429])
    expect(posts).toHaveLength(1)
    expect((await readMessages()).map(({ role }) => role)).toEqual(['user', 'assistant'])

    // The reviewed build offered Send again. Activate the available recovery action
    // and inspect the saved records so a new POST cannot be masked by UI deduplication.
    const recovery = page.locator('button:enabled').and(page.getByRole('button', {
      name: new RegExp('^(' + en.retry + '|' + en.send + ')$'),
    }))
    await recovery.click()
    await expect(page.getByText('Fixture response to ' + question, { exact: true }).first()).toBeVisible()
    expect.soft(problem).toBe(en.chatHistoryUnavailable)
    expect.soft(posts).toHaveLength(1)
    expect(historyStatuses).toEqual([200, 429, 200])
    expect((await readMessages()).map(({ role, text }) => [role, text])).toEqual([
      ['user', question], ['assistant', 'Fixture response to ' + question],
    ])
  })

  test('a lost acknowledgement retries the same operation key and keeps one persisted pair', async ({ page }, testInfo) => {
    const { posts, readMessages } = await chatService(page, testInfo, { failure: 'acknowledgement' })
    const question = 'Retry a lost acknowledgement'
    await submit(page, en, question)
    await expect(page.getByRole('alert')).toHaveText(en.chatRetryPending)
    expect(posts).toHaveLength(1)
    const committed = await readMessages()
    expect(committed.map(({ role, text }) => [role, text])).toEqual([
      ['user', question], ['assistant', 'Fixture response to ' + question],
    ])

    await page.getByRole('button', { name: en.retry, exact: true }).click()
    await expect(page.getByText('Fixture response to ' + question, { exact: true })).toBeVisible()
    expect(posts).toEqual([posts[0], posts[0]])
    expect(await readMessages()).toEqual(committed)
  })
})

const preview = adminPath + '?analytics=synthetic'
const samplePath = '**/src/features/admin/synthetic.json'
const sample = JSON.parse(await readFile(new URL('../src/features/admin/synthetic.json', import.meta.url)))

for (const width of [375, 1440]) {
  test('synthetic admin snapshot and midnight coverage at ' + width, async ({ page, baseURL }, info) => {
    await page.setViewportSize({ width, height: 920 })
    const calls = await fixture(page, baseURL, { role:'admin' })
    await page.addInitScript(() => localStorage.setItem('sc-v2-locale','ru'))
    await page.goto(preview)
    const ru = dictionaries.ru
    await expect(page.getByText(ru.reportSynthetic)).toBeVisible()
    await expect(page.locator('.report-metrics strong')).toHaveText(['3','2','4'])
    await expect(page.locator('.admin-report time')).toContainText('10:00:00')
    await expect(page.getByText(ru.reportNoHistory)).toBeVisible()
    await expect(page.getByText(ru.reportNoCsv)).toBeVisible()
    await expect(page.locator('.report-bars, [download]')).toHaveCount(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    const normal = info.outputPath('normal-' + width + '.png')
    await page.screenshot({ fullPage:true, path:normal })
    await info.attach('normal', { path:normal, contentType:'image/png' })
    // DATA_OPS_V2 v2.7.0 final_18_sql_reference.midnight
    const until = '2026-12-08T00:00:00+05:00'
    await page.route(samplePath, route => route.fulfill({ json:{
      as_of:'2026-12-07T19:00:00Z', metrics:{
        active_accounts:{ from:until, until, value:null, coverage_status:'unavailable' },
        rolling_30_day_mau:{ from:'2026-12-07T23:00:00+05:00', until, value:0, coverage_status:'partial' },
      },
    } }))
    await page.getByRole('button',{name:ru.refresh}).click()
    await expect(page.locator('.admin-report time')).toContainText('00:00:00')
    await expect(page.locator('.report-metrics strong')).toHaveText(['0'])
    await expect(page.getByText(ru.unavailable,{exact:true})).toBeVisible()
    await expect(page.getByText(ru.reportPartial)).toBeVisible()
    const midnight = info.outputPath('midnight-' + width + '.png')
    await page.screenshot({ fullPage:true, path:midnight })
    await info.attach('midnight', { path:midnight, contentType:'image/png' })
    await page.getByRole('combobox').selectOption('kk')
    await expect(page.getByText(dictionaries.kk.reportPartial)).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    assertOnlyVerification(calls)
  })
}

test('synthetic query does not grant a student access', async ({page,baseURL}) => {
  await fixture(page,baseURL,{role:'student'})
  let reads = 0
  await page.route(samplePath, route => { reads++; return route.abort() })
  await page.goto(preview)
  await expect(page.getByRole('status')).toHaveText(en.denied)
  expect(reads).toBe(0)
})

test('report refresh clears counts on failure, denial and empty response', async ({page,baseURL}) => {
  await fixture(page,baseURL,{role:'admin'})
  await page.goto(preview)
  await expect(page.locator('.report-metrics strong')).toHaveCount(3)
  let release
  const wait = new Promise(resolve => { release = resolve })
  let status = 503
  await page.route(samplePath, async route => {
    await wait
    await route.fulfill({status, body:'null',contentType:'application/json'})
  })
  await page.getByRole('button',{name:en.refresh}).click()
  await expect(page.getByRole('status')).toHaveText(en.loading)
  await expect(page.locator('.report-metrics')).toHaveCount(0)
  release()
  await expect(page.getByRole('alert')).toHaveText(en.reportError)
  status = 403
  await page.getByRole('button',{name:en.retry}).click()
  await expect(page.getByRole('status')).toHaveText(en.denied)
  status = 200
  await page.getByRole('button',{name:en.refresh}).click()
  await expect(page.getByRole('status')).toHaveText(en.reportEmpty)
  await expect(page.locator('.report-metrics')).toHaveCount(0)
})

test('only explicit syllabus counters and dated DAU points appear', async ({page,baseURL}) => {
  await fixture(page,baseURL,{role:'admin'})
  const count = value => ({value,coverage_status:'complete'})
  const metrics = {document_ready:count(9)}
  await page.route(samplePath, route => route.fulfill({json:{...sample,metrics,history:[
    {date:'2026-12-07',...count(0)}, {...count(17)}, {date:'2026-12-05',...count(2)},
    {date:'2026-11-31',...count(23)}, {date:'2026-12-06',...count(null)},
  ]}}))
  await page.goto(preview)
  await expect(page.locator('.report-bars b')).toHaveText(['2','0'])
  await expect(page.locator('.report-metrics dt')).toHaveText([en.document_ready])
  Object.assign(metrics,{syllabus_uploads:count(5),syllabus_ready:count(4)})
  await page.getByRole('button',{name:en.refresh}).click()
  await expect(page.locator('.report-metrics strong')).toHaveText(['9','5','4'])
})

import assert from 'node:assert/strict'
import { test, expect } from '@playwright/test'
import { allowedReturn, matchRoute } from '../src/app/v2Routes.js'
import { createChatClient } from '../src/features/chat/chatClient.js'
import { dictionaries } from '../src/i18n/locale.js'

const threadPath = '/app/courses/design-methods/chats/brief-thread'
const adminPath = '/app/admin'
const sessionPath = '/api/v2/session'
const fixtureToken = 'final12-test-access'
const en = dictionaries.en

async function fixture(page, origin, { role, verify } = {}) {
  if (role) {
    await page.addInitScript(({ origin, token }) => {
      if (location.origin !== origin || sessionStorage.getItem('final12-session-seeded')) return
      sessionStorage.setItem('final12-session-seeded', '1')
      localStorage.setItem('sb-127-auth-token', JSON.stringify({
        access_token: token, refresh_token: 'final12-test-refresh', token_type: 'bearer',
        expires_at: Math.floor(Date.now() / 1000) + 3600, expires_in: 3600,
        user: { id: 'synthetic-actor', aud: 'authenticated' },
      }))
    }, { origin, token: fixtureToken })
  }
  const calls = []
  await page.route('**/*', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const isServiceCall = /^\/(?:api|auth)(?:\/|$)/.test(url.pathname)
    if (url.origin === origin && request.method() === 'GET' && !isServiceCall) return route.continue()
    calls.push([request.method(), url.pathname])
    if (url.origin !== origin || request.method() !== 'GET' || url.pathname !== sessionPath) return route.abort()
    expect(request.headers().authorization).toBe('Bearer ' + fixtureToken)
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

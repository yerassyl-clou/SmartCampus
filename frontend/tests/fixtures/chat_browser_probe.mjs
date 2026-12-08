import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'

const [playwrightPath, origin, stateFile, citationJson] = process.argv.slice(2)
const loopback = new URL(origin)
assert.equal(loopback.origin, origin)
assert.equal(loopback.protocol, 'http:')
assert.equal(loopback.hostname, '127.0.0.1')
assert.ok(loopback.port)
const { chromium } = await import(pathToFileURL(playwrightPath))
const { thread, messages } = JSON.parse(await readFile(stateFile, 'utf8'))
const citation = JSON.parse(citationJson)
const browser = await chromium.launch()
try {
  const context = await browser.newContext({ viewport: { width: 375, height: 812 } })
  const unexpected = []
  const errors = []
  const reads = []
  await context.route('**/*', (route) => {
    const request = route.request()
    if (new URL(request.url()).origin === origin && request.method() === 'GET') return route.continue()
    unexpected.push(request.url())
    return route.abort()
  })
  await context.addInitScript(({ token, threadId }) => {
    globalThis.chatFixture = { token, threadId }
  }, { token: process.env.CHAT_SMOKE_TOKEN, threadId: thread.id })
  const page = await context.newPage()
  page.on('response', (response) => {
    const { pathname } = new URL(response.url())
    if (pathname.startsWith('/api/v2/')) reads.push([pathname, response.status()])
  })
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto(origin + '/qa/')
  const sourceButton = page.getByRole('button', { name: 'Open source' })
  await sourceButton.waitFor()
  const transcript = await page.getByRole('list', { name: 'Transcript' }).locator('li p').allTextContents()
  assert.deepEqual(transcript, messages.map(({ text }) => text))
  assert.equal(await page.getByText(messages[1].text, { exact: true }).getAttribute('lang'), 'ru')
  await sourceButton.focus()
  await page.keyboard.press('Enter')
  const drawer = page.getByRole('dialog', { name: 'Source excerpt' })
  await drawer.waitFor()
  assert.equal(await drawer.locator('blockquote').textContent(), citation.quote)
  assert.equal(await drawer.locator('.locator').textContent(), citation.page_or_section)
  await page.keyboard.press('Escape')
  await drawer.waitFor({ state: 'hidden' })
  await page.waitForFunction(() => document.activeElement?.textContent === 'Open source')
  assert.deepEqual(reads, [
    ['/api/v2/session', 200],
    ['/api/v2/threads/' + thread.id + '/messages', 200],
    ['/api/v2/documents/' + citation.document_id + '/source', 200],
  ])
  assert.deepEqual(errors, [])
  assert.deepEqual(unexpected, [])
  console.log('PASS Chromium fixture: real transcript read, exact quotation/section, Escape and focus return')
} finally {
  await browser.close()
}

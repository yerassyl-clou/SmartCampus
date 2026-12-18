import {expect, test} from '@playwright/test'
import {almatyDay, deadlineStatus} from '../src/features/courses/fixtureWorkspace.js'
import {readableUploads} from './fixtures/readable-uploads.mjs'

const origin = 'http://127.0.0.1:5179'
const course = '/app/courses/academic-writing'
const eligibility = {verified:true, allowed_mode:'workspace', role:'student'}
const token = 'fixture-session-access-token'
const dialog = page => page.getByRole('dialog')
const proof = (page, name) => process.env.FINAL10_CAPTURE_DIR && page.screenshot({
  path: process.env.FINAL10_CAPTURE_DIR + '/' + name + '.jpg', quality:90, fullPage:!name.includes('-source-'),
})

async function localSession(page, {owner = 'fixture-a', allowed = true} = {}) {
  const escaped = []
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.origin === origin && url.pathname === '/api/v2/session') {
      expect(route.request().headers().authorization).toBe('Bearer '+token)
      return route.fulfill({status: allowed ? 200 : 403, json:{data:eligibility}})
    }
    if (url.origin === origin && !/^\/(api|auth|storage)\//.test(url.pathname)) return route.continue()
    escaped.push(url.origin + url.pathname)
    return route.abort()
  })
  await page.addInitScript(({origin,owner,token}) => {
    if (location.origin !== origin) return
    localStorage.setItem('sb-127-auth-token', JSON.stringify({
      access_token:token, refresh_token:'fixture-refresh', token_type:'bearer',
      expires_at:Math.floor(Date.now()/1000)+3600,expires_in:3600,user:{id:owner,aud:'authenticated'},
    }))
  }, {origin, owner, token})
  return escaped
}

test('course CRUD, validation, confirmation and route persistence', async ({page}) => {
  const escaped = await localSession(page)
  await page.goto('/app/courses')
  const open = page.getByRole('button',{name:'New course'})
  await open.click()
  const name = dialog(page).getByRole('textbox',{name:'Course name'})
  await expect(name).toBeFocused()
  await name.fill(' '.repeat(2))
  await dialog(page).getByRole('button',{name:'Save'}).click()
  await expect(dialog(page).getByRole('alert')).toContainText('1–80')
  await name.fill('Жобаларды басқару')
  await dialog(page).getByRole('button',{name:'Save'}).click()
  await expect(open).toBeFocused()
  await page.getByRole('link',{name:'Жобаларды басқару'}).click()
  await expect(page.getByText('No documents yet.')).toBeVisible()
  await page.getByRole('button',{name:'Rename course'}).click()
  await name.fill('Project management')
  await dialog(page).getByRole('button',{name:'Save'}).click()
  await page.reload()
  await expect(page.getByRole('heading',{name:'Project management'})).toBeVisible()
  await page.getByRole('button',{name:'Delete course'}).click()
  await expect(dialog(page).getByRole('button',{name:'Cancel'})).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button',{name:'Delete course'})).toBeFocused()
  await page.getByRole('button',{name:'Delete course'}).click()
  await dialog(page).getByRole('button',{name:'Delete course'}).click()
  await expect(page.getByRole('heading',{name:'Course unavailable'})).toBeFocused()
  expect(escaped).toEqual([])
})

test('bounded upload resumes at the chunk offset, hashes and rejects duplicate bytes', async ({page}) => {
  const escaped = await localSession(page)
  await page.goto(course)
  const pick = page.getByLabel('Choose a syllabus')
  await pick.setInputFiles({name:'notes.txt', mimeType:'text/plain', buffer:Buffer.from('test')})
  await expect(page.getByText('Choose a PDF or DOCX file.')).toBeVisible()
  const oversized = readableUploads.oversizedPdf()
  expect(oversized.buffer.length).toBe(10_000_001)
  await pick.setInputFiles(oversized)
  await expect(page.getByText('Choose a nonempty file up to 10 MB.')).toBeVisible()
  const fixture = readableUploads.maxPdf()
  expect(fixture.buffer.length).toBe(10_000_000)
  await pick.setInputFiles(fixture)
  await page.getByRole('button',{name:'Upload syllabus'}).click()
  await expect(page.getByText('Transfer interrupted.')).toBeVisible()
  await expect(page.getByRole('progressbar')).toHaveAttribute('value','6291456')
  await proof(page, 'EV-FINAL-10-02-transfer-1440')
  await page.getByRole('button',{name:'Retry'}).click()
  const uploaded = page.getByRole('listitem').filter({hasText:'fixture-interrupted.pdf'})
  await expect(uploaded.getByText('Ready · fixture')).toBeVisible()
  await pick.setInputFiles({ ...fixture, name:'same-bytes.pdf' })
  await page.getByRole('button',{name:'Upload syllabus'}).click()
  await expect(page.getByText('An identical document already exists')).toBeVisible()
  await uploaded.getByRole('button',{name:'Delete document'}).click()
  await dialog(page).getByRole('button',{name:'Delete document'}).click()
  await expect(uploaded).toHaveCount(0)
  expect(escaped).toEqual([])
})

test('cancellation, corrupt and scanned states, and expired reservation retry', async ({page}) => {
  await localSession(page)
  await page.goto(course)
  const pick = page.getByLabel('Choose a syllabus')
  const upload = page.getByRole('button',{name:'Upload syllabus'})
  await pick.setInputFiles(readableUploads.retryPdf())
  await upload.click()
  await page.getByRole('button',{name:'Cancel',exact:true}).click()
  await expect(page.getByText('Upload cancelled.')).toBeVisible()
  await page.getByRole('button',{name:'Retry'}).click()
  await expect(page.getByText('Upload lease expired.')).toBeVisible()
  await page.getByRole('button',{name:'Retry'}).click()
  const uploaded = page.getByRole('listitem').filter({hasText:'fixture-expired.pdf'})
  await expect(uploaded.getByText('Ready · fixture')).toBeVisible()
  await pick.setInputFiles({name:'corrupt.pdf', mimeType:'application/pdf', buffer:Buffer.from('corrupt')})
  await upload.click()
  await expect(page.getByText('The file signature could not be read.')).toBeVisible()
  // The local scanned-file scenario uses the filename and a PDF signature.
  await pick.setInputFiles({name:'fixture-scanned.pdf', mimeType:'application/pdf', buffer:Buffer.from('%PDF-')})
  await upload.click()
  await expect(page.getByText('No selectable text in this scanned PDF.')).toBeVisible()
})

test('date-only deadlines use the Almaty day and preserve candidate provenance', async ({page}) => {
  await localSession(page)
  await page.clock.setFixedTime(new Date('2026-11-27T19:00:00Z'))
  await page.goto(course)
  const newDeadline = page.getByRole('button',{name:'New deadline'})
  await newDeadline.click()
  const title = dialog(page).getByLabel('Title')
  const date = dialog(page).getByLabel('Due date (Almaty)')
  await title.fill('Course reading')
  await date.fill('2026-11-28')
  await dialog(page).getByRole('button',{name:'Save'}).click()
  await expect(page.getByRole('heading',{name:'Due today'})).toBeVisible()
  const item = page.getByRole('listitem').filter({hasText:'Course reading'})
  await item.getByRole('button',{name:'Edit deadline'}).click()
  await date.fill('2026-11-27')
  await dialog(page).getByRole('button',{name:'Save'}).click()
  await expect(page.getByRole('heading',{name:'Overdue'})).toBeVisible()
  await item.getByRole('button',{name:'Mark complete'}).click()
  await expect(page.getByRole('heading',{name:'Completed'})).toBeVisible()
  await item.getByRole('button',{name:'Reopen deadline'}).click()
  await expect(page.getByRole('heading',{name:'Overdue'})).toBeVisible()
  const relative = page.getByRole('listitem').filter({hasText:'Peer review'})
  await expect(relative.getByRole('button',{name:'Confirm',exact:true})).toBeDisabled()
  await relative.getByRole('button',{name:'Reject'}).click()
  await expect(relative).toHaveCount(0)
  await page.getByRole('button',{name:'Confirm',exact:true}).click()
  await dialog(page).getByRole('button',{name:'Save'}).click()
  await expect(page.getByText('Confirmed extraction')).toBeVisible()
  await page.getByRole('navigation',{name:'Study workspace'}).getByRole('link',{name:'Deadlines'}).click()
  await expect(page.getByText('Confirmed extraction')).toBeVisible()
  await proof(page, 'EV-FINAL-10-01-deadlines-1440')
  await item.getByRole('button',{name:'Delete deadline'}).click()
  await dialog(page).getByRole('button',{name:'Delete deadline'}).click()
  await expect(item).toHaveCount(0)
})

test('mobile keyboard focus and localized source navigation', async ({page}) => {
  const escaped = await localSession(page)
  await page.setViewportSize({width:375,height:812})
  await page.goto(course)
  await page.locator('header select').selectOption('ru')
  await expect(page.getByRole('button',{name:/Theme/})).toHaveCount(0)
  await page.locator('header button[aria-pressed=false]').click()
  await expect(page.locator('html')).toHaveAttribute('data-sc-theme','dark')
  await expect(page.getByRole('heading',{name:'Документы'})).toBeVisible()
  const source = page.getByRole('button',{name:'Фрагмент источника', exact:true}).first()
  await source.focus()
  await page.keyboard.press('Enter')
  await expect(dialog(page)).toBeVisible()
  await expect(dialog(page).locator('blockquote')).toContainText('Week 8')
  await proof(page, 'EV-FINAL-10-03-source-375-ru-dark')
  await page.keyboard.press('Escape')
  await expect(source).toBeFocused()
  await page.locator('header select').selectOption('kk')
  await expect(page.getByRole('heading',{name:'Құжаттар'})).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('lang','kk')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await proof(page, 'EV-FINAL-10-04-course-375-kk-dark')
  expect(escaped).toEqual([])
})

test('denied eligibility and foreign course never expose local workflow data', async ({page, context}) => {
  const denied = await localSession(page,{allowed:false})
  await page.goto(course)
  await expect(page.getByRole('status')).toBeVisible()
  await expect(page.getByText('Local QA workspace')).toHaveCount(0)
  expect(denied).toEqual([])
  const owner = await context.newPage()
  await localSession(owner)
  await owner.goto('/app/courses')
  await owner.getByRole('button',{name:'New course'}).click()
  await dialog(owner).getByLabel('Course name').fill('Private fixture course')
  await dialog(owner).getByRole('button',{name:'Save'}).click()
  const path = await owner.getByRole('link',{name:'Private fixture course'}).getAttribute('href')
  const other = await context.newPage()
  await localSession(other,{owner:'fixture-b'})
  await other.goto(path)
  await expect(other.getByRole('heading',{name:'Course unavailable'})).toBeVisible()
  expect(almatyDay(new Date('2026-11-27T18:59:59Z'))).toBe('2026-11-27')
  expect(deadlineStatus({due_on:'2026-11-27'},almatyDay(new Date('2026-11-27T19:00:00Z')))).toBe('overdue')
})

test('DOCX fixture stays local', async ({page}) => {
  const escaped = await localSession(page)
  await page.goto(course)
  await page.getByLabel('Choose a syllabus').setInputFiles(readableUploads.docx())
  await page.getByRole('button',{name:'Upload syllabus'}).click()
  const uploaded = page.getByRole('listitem').filter({hasText:'outline.docx'})
  await expect(uploaded.getByText('Ready · fixture')).toBeVisible()
  expect(escaped).toEqual([])
})

for (const width of [375, 1440]) {
  test('locale and theme matrix at ' + width + 'px', async ({page}) => {
    await localSession(page)
    await page.setViewportSize({width,height:width === 375 ? 812 : 1000})
    await page.goto(course)
    for (const [locale,documents] of [['en','Documents'],['ru','Документы'],['kk','Құжаттар']]) {
      await page.locator('header select').selectOption(locale)
      for (const theme of ['light','dark']) {
        if (await page.locator('html').getAttribute('data-sc-theme') !== theme) {
          await page.locator('header button[aria-pressed]').click()
        }
        await expect(page.locator('html')).toHaveAttribute('lang',locale)
        await expect(page.locator('html')).toHaveAttribute('data-sc-theme',theme)
        await expect(page.getByRole('heading',{name:documents,exact:true})).toBeVisible()
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      }
    }
  })
}

test.describe('course service mutation recovery on normal application routes', () => {
  let server, serviceOrigin
  const courseId = '00000000-0000-0000-0000-000000000001'
  const courseRow = { id: courseId, name: 'Existing course' }
  const deadlinePath = '/api/v2/courses/' + courseId + '/deadlines'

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

  async function courseService(page, { loseFirstAcknowledgement = false } = {}) {
    const courses = [courseRow]
    const deadlines = []
    const writes = []
    const receipts = new Map()
    await page.addInitScript(({ serviceOrigin, token }) => {
      if (location.origin !== serviceOrigin) return
      localStorage.setItem('sb-127-auth-token', JSON.stringify({
        access_token: token, refresh_token: 'fixture-refresh', token_type: 'bearer',
        expires_at: Math.floor(Date.now() / 1000) + 3600, expires_in: 3600,
        user: { id: 'fixture-student', aud: 'authenticated' },
      }))
    }, { serviceOrigin, token })

    await page.route('**/*', async route => {
      const request = route.request()
      const { origin, pathname } = new URL(request.url())
      if (origin !== serviceOrigin) return route.abort()
      if (!pathname.startsWith('/api/')) return route.continue()
      expect(request.headers().authorization).toBe('Bearer ' + token)
      const reply = (data, status = 200) => route.fulfill({
        status, json: { data, request_id: 'course-validation-fixture' },
      })
      const list = items => reply({ items, next_cursor: null })
      if (request.method() === 'GET') {
        if (pathname === '/api/v2/session') return reply(eligibility)
        if (pathname === '/api/v2/courses') return list(courses)
        if (pathname === '/api/v2/deadlines') return list(deadlines)
        if (pathname === '/api/v2/courses/' + courseId) return reply(courseRow)
        if (['documents', 'candidates', 'threads'].some(resource =>
          pathname === '/api/v2/courses/' + courseId + '/' + resource)) return list([])
      }
      if (request.method() === 'POST' && [deadlinePath, '/api/v2/courses'].includes(pathname)) {
        const body = request.postDataJSON()
        const key = request.headers()['idempotency-key']
        writes.push({ key, body })
        expect(key).toMatch(/^[a-f0-9-]{36}$/)
        if (receipts.has(key)) return reply(receipts.get(key), 201)
        const id = crypto.randomUUID()
        const saved = pathname === deadlinePath
          ? { id, ...body, course_id: courseId, completed: false, state: 'upcoming', origin: 'manual' }
          : { id, ...body }
        receipts.set(key, saved)
        if (pathname === deadlinePath) deadlines.push(saved)
        else courses.push(saved)
        if (loseFirstAcknowledgement && writes.length === 1) return route.abort()
        return reply(saved, 201)
      }
      throw new Error('Unexpected workspace fixture request: ' + request.method() + ' ' + pathname)
    })
    return { courses, deadlines, writes }
  }

  test('an overlong course name can be corrected without sending the invalid mutation', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 })
    const { courses, writes } = await courseService(page)
    await page.goto(serviceOrigin + '/app/courses')
    await expect(page.getByRole('button', { name: 'New course' })).toBeVisible()
    await page.getByRole('button', { name: 'New course' }).click()
    const name = dialog(page).getByRole('textbox', { name: 'Course name' })
    const save = dialog(page).getByRole('button', { name: 'Save' })
    await name.fill('x'.repeat(81))
    await save.click()
    await expect(dialog(page).getByRole('alert')).toHaveText('Enter a name of 1–80 characters.')
    expect(writes).toEqual([])
    expect(courses).toEqual([courseRow])

    await name.fill('Corrected course name')
    await save.click()
    await expect(page.getByRole('link', { name: 'Corrected course name' })).toBeVisible()
    expect(writes.map(({ body }) => body)).toEqual([{ name: 'Corrected course name' }])
    expect(courses.map(course => course.name)).toEqual(['Existing course', 'Corrected course name'])
  })

  test('a whitespace-only deadline title can be corrected without sending the invalid mutation', async ({ page }) => {
    const { deadlines, writes } = await courseService(page)
    await page.goto(serviceOrigin + '/app/courses/' + courseId)
    await page.getByRole('button', { name: 'New deadline' }).click()
    const title = dialog(page).getByRole('textbox', { name: 'Title' })
    const save = dialog(page).getByRole('button', { name: 'Save' })
    await title.fill('   ')
    await dialog(page).getByLabel('Due date (Almaty)').fill('2099-12-31')
    await save.click()
    await expect(dialog(page).getByRole('alert')).toHaveText('Enter a title and a valid due date.')
    expect(writes).toEqual([])
    expect(deadlines).toEqual([])

    await title.fill('Corrected deadline title')
    await save.click()
    await expect(page.getByText('Corrected deadline title', { exact: true })).toBeVisible()
    expect(writes.map(({ body }) => body)).toEqual([{ title: 'Corrected deadline title', date: '2099-12-31' }])
    expect(deadlines.map(deadline => deadline.title)).toEqual(['Corrected deadline title'])
  })

  test('an uncertain course write still retries the original operation key', async ({ page }) => {
    const { courses, writes } = await courseService(page, { loseFirstAcknowledgement: true })
    await page.goto(serviceOrigin + '/app/courses')
    await expect(page.getByRole('button', { name: 'New course' })).toBeVisible()
    await page.getByRole('button', { name: 'New course' }).click()
    const name = dialog(page).getByRole('textbox', { name: 'Course name' })
    const save = dialog(page).getByRole('button', { name: 'Save' })
    await name.fill('Committed course')
    await save.click()
    await expect(dialog(page).getByRole('alert')).toBeVisible()
    expect(writes).toHaveLength(1)
    expect(courses.map(course => course.name)).toEqual(['Existing course', 'Committed course'])

    await name.fill('Edited after network failure')
    await save.click()
    await expect(dialog(page).getByRole('alert')).toContainText('Retry with the original values')
    expect(writes).toHaveLength(1)

    await name.fill('Committed course')
    await save.click()
    await expect(page.getByRole('link', { name: 'Committed course' })).toBeVisible()
    expect(writes).toEqual([writes[0], writes[0]])
    expect(courses.map(course => course.name)).toEqual(['Existing course', 'Committed course'])
  })
})

import { expect, test } from '@playwright/test'
import { join } from 'node:path'

const tokens = JSON.parse(process.env.WORKSPACE_BROWSER_FIXTURE_TOKENS ?? '{}')
const dialog = page => page.getByRole('dialog')

function mutationHeaders(token) {
  return { Authorization: 'Bearer ' + token, 'Idempotency-Key': crypto.randomUUID() }
}

for (const width of [375, 1440]) test(`verified local service preserves course and deadline state at ${width}px`, async ({ page, request }) => {
  const token = tokens[width]
  if (!token) throw new Error('Run with a fresh candidate fixture account')
  await page.setViewportSize({ width, height: 860 })
  await page.clock.setFixedTime(new Date('2100-01-01T08:00:00Z'))
  await page.addInitScript(value => { window.courseServiceFixtureToken = value }, token)
  await page.goto('/app/courses')
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByRole('button', { name: 'New course' })).toHaveCount(0)

  const consent = await request.post('/api/v2/session/consent', {
    headers: mutationHeaders(token),
    data: { accepted: true, notice_version: 'v2.0.0' },
  })
  expect(consent.status()).toBe(200)
  const otherCourse = await request.post('/api/v2/courses', {
    headers: mutationHeaders(token), data: { name: 'Second synthetic course' },
  })
  expect(otherCourse.status()).toBe(201)
  const { data: { id: otherId } } = await otherCourse.json()
  const otherDeadline = await request.post('/api/v2/courses/' + otherId + '/deadlines', {
    headers: mutationHeaders(token), data: { title: 'Second synthetic deadline', date: '2099-12-30' },
  })
  expect(otherDeadline.status()).toBe(201)
  await page.reload()
  await expect(page.getByText('Local service preview')).toBeVisible()
  await page.getByRole('button', { name: 'New course' }).click()
  await dialog(page).getByLabel('Course name').fill('Service composition')

  // Drop the acknowledged first write. Only the user-triggered retry may replay it.
  const keys = []
  await page.route('**/api/v2/courses', async route => {
    if (route.request().method() !== 'POST') return route.continue()
    keys.push((await route.request().allHeaders())['idempotency-key'])
    if (keys.length !== 1) return route.continue()
    expect((await route.fetch()).status()).toBe(201)
    return route.abort()
  })
  await dialog(page).getByRole('button', { name: 'Save' }).click()
  await expect(dialog(page).getByRole('alert')).toBeVisible()
  expect(keys).toHaveLength(1)
  await dialog(page).getByRole('button', { name: 'Save' }).click()
  await expect.poll(() => keys.length).toBe(2)
  expect(keys[1]).toBe(keys[0])
  const courseLink = page.getByRole('link', { name: 'Service composition' })
  const coursePath = await courseLink.getAttribute('href')
  await page.evaluate(path => window.courseServiceFixture.renderPath(path), coursePath)
  await page.getByRole('button', { name: 'Rename course' }).click()
  await dialog(page).getByLabel('Course name').fill('Service composition revised')
  await dialog(page).getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('heading', { name: 'Service composition revised' })).toBeVisible()
  await expect(page.getByText('Second synthetic deadline')).toHaveCount(0)

  await page.getByRole('button', { name: 'New deadline' }).click()
  await dialog(page).getByLabel('Title').fill('Submit synthetic proposal')
  await dialog(page).getByLabel('Due date (Almaty)').fill('2099-12-31')
  await dialog(page).getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('heading', { name: 'Upcoming' })).toBeVisible()
  await expect(page.locator('time')).toHaveAttribute('datetime', '2099-12-31')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  if (process.env.WORKSPACE_BROWSER_CAPTURE_DIR) {
    await page.screenshot({ path: join(process.env.WORKSPACE_BROWSER_CAPTURE_DIR, `course-service-${width}.png`), fullPage: true })
  }
  await page.getByRole('button', { name: 'Mark complete' }).click()
  await expect(page.getByRole('heading', { name: 'Completed' })).toBeVisible()

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Deadlines' }).click()
  await page.reload()
  await expect(page.getByText('Submit synthetic proposal')).toBeVisible()
  await expect(page.getByText('Second synthetic deadline')).toBeVisible()
  await expect(page.getByText('Service composition revised', { exact: false })).toBeVisible()
  const deadline = page.getByRole('listitem').filter({ hasText: 'Submit synthetic proposal' })
  await deadline.getByRole('button', { name: 'Reopen deadline' }).click()
  await expect(page.getByRole('heading', { name: 'Upcoming' })).toBeVisible()
  await deadline.getByRole('button', { name: 'Delete deadline' }).click()
  await dialog(page).getByRole('button', { name: 'Delete deadline' }).click()
  await expect(deadline).toHaveCount(0)
  await expect(page.getByText('Second synthetic deadline')).toBeVisible()

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Courses' }).click()
  await expect(page.getByRole('link', { name: 'Service composition revised' })).toHaveCount(1)
  await page.getByRole('link', { name: 'Service composition revised' }).click()
  await expect(page.getByRole('heading', { name: 'Service composition revised' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Upload syllabus' })).toHaveCount(0)
  await page.evaluate(value => window.courseServiceFixture.verify(value), tokens.denied)
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Service composition revised' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Rename course' })).toHaveCount(0)
  await page.evaluate(value => window.courseServiceFixture.verify(value), token)
  await expect(page.getByRole('heading', { name: 'Service composition revised' })).toBeVisible()
  await page.getByRole('button', { name: 'Delete course' }).click()
  await dialog(page).getByRole('button', { name: 'Delete course' }).click()
  await expect(page.getByRole('heading', { name: 'Course unavailable' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Course unavailable' })).toBeVisible()
})

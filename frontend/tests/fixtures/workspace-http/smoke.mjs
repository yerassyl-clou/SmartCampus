import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'

const [clientPath, apiOrigin, phase, statePath] = process.argv.slice(2)
const { createWorkspaceClient, WorkspaceApiError } = await import(pathToFileURL(clientPath))
const tokens = JSON.parse(process.env.WORKSPACE_SMOKE_TOKENS)
const mutation = () => ({ idempotencyKey: randomUUID() })
const ids = (rows) => rows.map(({ id }) => id).sort()
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
assert.match(apiOrigin, /^http:\/\/127\.0\.0\.1:\d+$/)

// Observe real responses and count requests without replacing the HTTP transport.
const fetchOverHttp = globalThis.fetch
const statuses = []
globalThis.fetch = (url, options) => {
  const target = new URL(url)
  assert.equal(target.origin, apiOrigin)
  assert.ok(target.pathname.startsWith('/api/v2/'))
  assert.equal(options.redirect, 'error')
  assert.equal(options.credentials, 'omit')
  assert.equal(options.cache, 'no-store')
  assert.match(options.headers.Authorization, /^Bearer [a-f0-9]{64}$/)
  statuses.push(undefined)
  const index = statuses.length - 1
  return fetchOverHttp(url, options).then((response) => {
    assert.equal(response.headers.get('cache-control'), 'no-store')
    statuses[index] = response.status
    return response
  })
}

function data(envelope) {
  assert.match(envelope.request_id, uuid)
  assert.ok(Object.hasOwn(envelope, 'data'))
  return envelope.data
}

async function responseData(promise, status = 200) {
  const body = data(await promise)
  assert.equal(statuses.at(-1), status)
  return body
}

async function sessionRequest(token, consent = false) {
  const headers = { Authorization: 'Bearer ' + token }
  const options = { headers, cache: 'no-store', credentials: 'omit', redirect: 'error' }
  if (consent) {
    headers['Content-Type'] = 'application/json'
    headers['Idempotency-Key'] = randomUUID()
    options.method = 'POST'
    options.body = JSON.stringify({ accepted: true, notice_version: 'v2.0.0' })
  }
  const response = await fetch(apiOrigin + '/api/v2/session' + (consent ? '/consent' : ''), options)
  assert.equal(response.status, 200)
  return data(await response.json())
}

async function consent(token) {
  assert.deepEqual(await sessionRequest(token, true), { accepted: true })
  assert.deepEqual(await sessionRequest(token), {
    verified: true, role: 'student', allowed_mode: 'workspace', notice_version: 'v2.0.0',
  })
}

async function connect(token) {
  const before = statuses.length
  const client = await createWorkspaceClient({ apiOrigin }, { access_token: token })
  assert.deepEqual(statuses.slice(before), [200])
  return client
}

async function assertApiError(promise, status, code) {
  await assert.rejects(promise, (error) => {
    assert.ok(error instanceof WorkspaceApiError)
    assert.equal(error.status, status)
    assert.equal(error.code, code)
    assert.equal(error.messageKey, 'errors.' + code)
    assert.match(error.requestId, uuid)
    return true
  })
  assert.equal(statuses.at(-1), status)
}

async function assertPages(list, rows) {
  const firstPage = await responseData(list({ limit: 1 }))
  const [first, second] = ids(rows)
  assert.deepEqual(ids(firstPage.items), [first])
  assert.equal(firstPage.next_cursor, first)
  const lastPage = await responseData(list({ limit: 1, cursor: firstPage.next_cursor }))
  assert.deepEqual(ids(lastPage.items), [second])
  assert.equal(lastPage.next_cursor, null)
}

async function checkScopedLists(client, expectedCourses, expectedDeadlines) {
  assert.deepEqual(ids((await responseData(client.listCourses())).items), ids(expectedCourses))
  assert.deepEqual(ids((await responseData(client.listDeadlines())).items), ids(expectedDeadlines))
}

async function seed() {
  const owner = await connect(tokens.initial)
  assert.equal((await sessionRequest(tokens.initial)).notice_version, null)
  await assertApiError(owner.listCourses(), 403, 'consent_required')
  await consent(tokens.initial)
  await checkScopedLists(owner, [], [])
  await consent(tokens.neighbor)
  const neighbor = await connect(tokens.neighbor)
  await checkScopedLists(neighbor, [], [])

  const courseFields = { name: 'Smoke course' }
  const originalKey = mutation()
  const course = await responseData(owner.createCourse(courseFields, originalKey), 201)
  assert.match(course.id, uuid)
  assert.equal(course.name, courseFields.name)
  assert.deepEqual(await responseData(owner.createCourse(courseFields, originalKey), 201), course)
  assert.deepEqual((await responseData(owner.listCourses())).items, [course])
  await assertApiError(owner.createCourse({ name: 'Different payload' }, originalKey), 409, 'idempotency_conflict')

  const fresh = await connect(tokens.reload)
  assert.deepEqual(await responseData(fresh.getCourse(course.id)), course)
  const renamed = await responseData(fresh.renameCourse(course.id, { name: 'Renamed smoke course' }, mutation()))
  assert.deepEqual(renamed, { ...course, name: 'Renamed smoke course' })
  assert.deepEqual(await responseData(fresh.getCourse(course.id)), renamed)

  const beforeInvalid = statuses.length
  for (const makeRequest of [
    () => fresh.createDeadline(course.id, { title: 'Invalid calendar date', date: '2099-02-30' }, mutation()),
    () => fresh.deleteCourse(course.id, { idempotencyKey: 'not-a-uuid' }),
    () => fresh.listCourses({ limit: 0 }),
  ]) {
    await assert.rejects(makeRequest(), (error) => error instanceof WorkspaceApiError &&
      error.code === 'invalid-input' && error.status === undefined)
  }
  assert.equal(statuses.length, beforeInvalid)
  await assertApiError(fresh.listCourses({ cursor: 'not-a-uuid' }), 422, 'invalid_request')

  const deadline = await responseData(fresh.createDeadline(course.id, {
    title: 'Smoke brief', date: '2099-01-02',
  }, mutation()), 201)
  assert.match(deadline.id, uuid)
  assert.deepEqual(deadline, {
    id: deadline.id, course_id: course.id, title: 'Smoke brief', date: '2099-01-02',
    completed: false, state: 'upcoming', origin: 'manual',
  })
  const edited = await responseData(fresh.updateDeadline(deadline.id, {
    title: 'Updated smoke brief', date: '2099-01-03',
  }, mutation()))
  assert.deepEqual(edited, { ...deadline, title: 'Updated smoke brief', date: '2099-01-03' })
  const completed = await responseData(fresh.updateDeadline(deadline.id, { completed: true }, mutation()))
  assert.deepEqual(completed, { ...edited, completed: true, state: 'completed' })
  const reopened = await responseData(fresh.updateDeadline(deadline.id, { completed: false }, mutation()))
  assert.deepEqual(reopened, edited)
  assert.deepEqual((await responseData(fresh.listDeadlines())).items, [reopened])

  const anotherCourse = await responseData(fresh.createCourse({ name: 'Pagination course' }, mutation()), 201)
  const anotherDeadline = await responseData(fresh.createDeadline(anotherCourse.id, {
    title: 'Pagination brief', date: '2099-01-04',
  }, mutation()), 201)
  await assertPages(fresh.listCourses, [renamed, anotherCourse])
  await assertPages(fresh.listDeadlines, [reopened, anotherDeadline])

  await checkScopedLists(neighbor, [], [])
  const neighborCourse = await responseData(neighbor.createCourse({ name: 'Second account course' }, mutation()), 201)
  const neighborDeadline = await responseData(neighbor.createDeadline(neighborCourse.id, {
    title: 'Second account brief', date: '2099-01-05',
  }, mutation()), 201)
  await checkScopedLists(neighbor, [neighborCourse], [neighborDeadline])
  await checkScopedLists(fresh, [renamed, anotherCourse], [reopened, anotherDeadline])
  await writeFile(statePath, JSON.stringify({
    course, courseFields, originalKey, renamed, reopened, anotherCourse, anotherDeadline,
    neighborCourse, neighborDeadline,
  }))
  console.log('PASS seed: verified sessions, consent, course reopen and rename, deadline edit/complete/reopen, replay, errors, pagination, and scoped lists')
}

async function restart(state) {
  const owner = await connect(tokens.restart)
  assert.equal((await sessionRequest(tokens.restart)).notice_version, 'v2.0.0')
  assert.deepEqual(await responseData(owner.getCourse(state.renamed.id)), state.renamed)
  const deadlines = (await responseData(owner.listDeadlines())).items
  assert.deepEqual(deadlines.find(({ id }) => id === state.reopened.id), state.reopened)
  assert.deepEqual(await responseData(owner.createCourse(state.courseFields, state.originalKey), 201), state.course)
  assert.deepEqual(await responseData(owner.getCourse(state.renamed.id)), state.renamed)
  await checkScopedLists(owner, [state.renamed, state.anotherCourse], [state.reopened, state.anotherDeadline])

  const removeDeadline = mutation()
  assert.deepEqual(await responseData(owner.deleteDeadline(state.reopened.id, removeDeadline)), { status: 'deleted' })
  assert.deepEqual(await responseData(owner.deleteDeadline(state.reopened.id, removeDeadline)), { status: 'deleted' })
  assert.deepEqual((await responseData(owner.listDeadlines())).items, [state.anotherDeadline])
  assert.deepEqual(await responseData(owner.deleteCourse(state.renamed.id, mutation())), { status: 'deleted' })
  await assertApiError(owner.getCourse(state.renamed.id), 404, 'resource_missing')
  assert.deepEqual(await responseData(owner.deleteCourse(state.anotherCourse.id, mutation())), { status: 'deleted' })
  await checkScopedLists(owner, [], [])

  const neighbor = await connect(tokens.neighbor)
  await checkScopedLists(neighbor, [state.neighborCourse], [state.neighborDeadline])
  console.log('PASS restart: persisted consent, renamed course, reopened deadline, idempotency record, both delete methods, cascade, and independent account')
}

async function verifyDeletion(state) {
  const owner = await connect(tokens.final)
  assert.equal((await sessionRequest(tokens.final)).notice_version, 'v2.0.0')
  await assertApiError(owner.getCourse(state.renamed.id), 404, 'resource_missing')
  await checkScopedLists(owner, [], [])
  const neighbor = await connect(tokens.neighbor)
  assert.deepEqual(await responseData(neighbor.getCourse(state.neighborCourse.id)), state.neighborCourse)
  await checkScopedLists(neighbor, [state.neighborCourse], [state.neighborDeadline])
  console.log('PASS verify-deletion: deleted records stayed gone and independent account data survived another restart')
}

if (phase === 'seed') {
  await seed()
} else {
  const state = JSON.parse(await readFile(statePath, 'utf8'))
  if (phase === 'restart') await restart(state)
  else if (phase === 'verify-deletion') await verifyDeletion(state)
  else throw new Error('Unknown harness phase')
}

import assert from 'node:assert/strict'
import { test } from 'node:test'
import { authState, readAuthConfig } from '../src/features/auth/config.js'
import { verifySession } from '../src/features/auth/workspaceApi.js'
import { openWorkspaceTransport, WorkspaceApiError as TransportError } from '../src/features/auth/verifiedWorkspace.js'
import { createWorkspaceClient, WorkspaceApiError } from '../src/features/courses/workspaceClient.js'

const config = readAuthConfig({
  VITE_APP_MODE: 'workspace',
  VITE_SUPABASE_URL: 'https://auth.example.test',
  VITE_API_BASE_URL: 'https://workspace.example.test',
  VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_offline_fixture',
})
const session = { access_token: 'synthetic-session', user: { id: 'untrusted-client-owner' } }
const courseId = '124a95a3-73d2-4f09-80c3-fbdd27f5ade1'
const deadlineId = '7e327200-0251-4c64-aa83-4914a37a28a4'
const idempotencyKeys = Array.from({ length: 6 }, (_, index) =>
  `0f2b71e2-0216-4c70-b28d-6283f0b21c0${index}`)
const eligibility = { verified: true, allowed_mode: 'workspace', role: 'student' }
const envelope = data => ({ data, request_id: 'synthetic-request' })
const withCode = code => error => error instanceof WorkspaceApiError && error.code === code

function fakeApi(t, handle) {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (target, request) => {
    const url = new URL(target)
    assert.equal(url.origin, config.apiOrigin)
    assert.equal(request.credentials, 'omit')
    assert.equal(request.redirect, 'error')
    assert.equal(request.cache, 'no-store')
    assert.equal(new Headers(request.headers).get('authorization'), 'Bearer ' + session.access_token)
    calls.push({ url, request })
    if (url.pathname === '/api/v2/session') return Response.json(envelope(eligibility))
    return handle(url, request)
  })
  return calls
}

test('nine fixed CRUD paths preserve the V2 envelope and send only documented fields', async t => {
  const page = { items: [{ id: deadlineId, course_id: courseId, title: 'Review', date: '2026-11-28', completed: false, state: 'upcoming', origin: 'manual' }], next_cursor: 'v2=next' }
  const calls = fakeApi(t, (url, request) => Response.json(envelope(
    request.method === 'DELETE' ? { status: 'deleted' } : url.pathname.endsWith('/deadlines') ? page : null
  )))
  const client = await createWorkspaceClient(config, session)
  const cursor = 'opaque/+?&limit=999'
  const date = '2026-11-28'

  await client.listCourses({ cursor, limit: 50, apiOrigin: 'https://ignored.example.test', body: { unexpected: true } })
  await client.getCourse(courseId)
  await client.createCourse({ name: ' Academic writing ', user_id: session.user.id }, { idempotencyKey: idempotencyKeys[0] })
  await client.renameCourse(courseId, { name: 'Writing' }, { idempotencyKey: idempotencyKeys[1] })
  assert.deepEqual(await client.deleteCourse(courseId, { idempotencyKey: idempotencyKeys[2] }), envelope({ status: 'deleted' }))
  assert.deepEqual(await client.listDeadlines({ cursor, limit: 1 }), envelope(page))
  await client.createDeadline(courseId, { title: 'Read', date, origin: 'extracted', completed: true }, {
    idempotencyKey: idempotencyKeys[3],
  })
  await client.updateDeadline(deadlineId, { title: 'Review', date, completed: false, source_id: 'ignored' }, {
    idempotencyKey: idempotencyKeys[4],
  })
  await client.deleteDeadline(deadlineId, { idempotencyKey: idempotencyKeys[5] })

  assert.deepEqual(calls.map(({ url, request }) => [
    request.method ?? 'GET', url.pathname, request.headers['Idempotency-Key'],
    request.body === undefined ? undefined : JSON.parse(request.body),
  ]), [
    ['GET', '/api/v2/session', undefined, undefined],
    ['GET', '/api/v2/courses', undefined, undefined],
    ['GET', `/api/v2/courses/${courseId}`, undefined, undefined],
    ['POST', '/api/v2/courses', idempotencyKeys[0], { name: ' Academic writing ' }],
    ['PATCH', `/api/v2/courses/${courseId}`, idempotencyKeys[1], { name: 'Writing' }],
    ['DELETE', `/api/v2/courses/${courseId}`, idempotencyKeys[2], undefined],
    ['GET', '/api/v2/deadlines', undefined, undefined],
    ['POST', `/api/v2/courses/${courseId}/deadlines`, idempotencyKeys[3], { title: 'Read', date }],
    ['PATCH', `/api/v2/deadlines/${deadlineId}`, idempotencyKeys[4], { title: 'Review', date, completed: false }],
    ['DELETE', `/api/v2/deadlines/${deadlineId}`, idempotencyKeys[5], undefined],
  ])
  assert.deepEqual([...calls[1].url.searchParams], [['cursor', cursor], ['limit', '50']])
  assert.deepEqual([...calls[6].url.searchParams], [['cursor', cursor], ['limit', '1']])
  for (const { request } of calls) {
    assert.equal(request.headers['Content-Type'], request.body === undefined ? undefined : 'application/json')
  }
})

test('bad config, absent session, and invalid path/pagination/date/mutation inputs fail before sending data', async t => {
  const calls = fakeApi(t, () => assert.fail('unexpected private data request'))
  await assert.rejects(createWorkspaceClient({ ...config, apiOrigin: 'https://workspace.example.test/path' }, session),
    withCode('invalid-config'))
  await assert.rejects(createWorkspaceClient(config, null), withCode('denied'))
  const client = await createWorkspaceClient(config, session)
  await assert.rejects(client.getCourse('https://other.example.test/id'), withCode('invalid-input'))
  await assert.rejects(client.listCourses({ limit: 51 }), withCode('invalid-input'))
  await assert.rejects(client.listDeadlines({ cursor: 42 }), withCode('invalid-input'))
  await assert.rejects(client.deleteCourse(courseId), withCode('invalid-input'))
  await assert.rejects(client.deleteDeadline(deadlineId, { idempotencyKey: 'bad' }), withCode('invalid-input'))
  await assert.rejects(client.createDeadline(courseId, { title: 'Read', date: '2026-02-30' }, {
    idempotencyKey: idempotencyKeys[0],
  }), withCode('invalid-input'))
  await assert.rejects(client.updateDeadline(deadlineId, { completed: 'false' }, {
    idempotencyKey: idempotencyKeys[0],
  }), withCode('invalid-input'))
  assert.equal(calls.length, 1)
})

test('shared transport only sends code-owned V2 paths and preserves chat pagination and mutation keys', async t => {
  const calls = fakeApi(t, () => Response.json(envelope({ items: [], next_cursor: null })))
  const call = await openWorkspaceTransport(config, session)
  assert.equal(TransportError, WorkspaceApiError)

  for (const path of ['https://other.example.test/courses', '/api/v2/courses', '/session', '/accounts',
    '/courses/', '/courses?limit=1#fragment', '/courses\n', '/courses/not-a-uuid/threads']) {
    await assert.rejects(call('GET', path), withCode('invalid-input'))
  }
  await assert.rejects(call('DELETE', `/threads/${deadlineId}/messages`, { idempotencyKey: idempotencyKeys[0] }),
    withCode('invalid-input'))
  await assert.rejects(call('POST', `/courses/${courseId}/threads`, { idempotencyKey: idempotencyKeys[0] + '\n' }),
    withCode('invalid-input'))
  assert.equal(calls.length, 1)

  const cursor = 'next/+?&limit=9#cursor'
  const query = new URLSearchParams({ cursor, limit: '1' })
  assert.deepEqual(await call('GET', `/courses/${courseId}/threads?${query}`),
    envelope({ items: [], next_cursor: null }))
  await call('POST', `/threads/${deadlineId}/messages`, {
    body: { question: 'What is due?', locale: 'en' }, idempotencyKey: idempotencyKeys[0],
  })
  assert.equal(calls[1].url.pathname, `/api/v2/courses/${courseId}/threads`)
  assert.deepEqual([...calls[1].url.searchParams], [['cursor', cursor], ['limit', '1']])
  assert.equal(calls[2].url.pathname, `/api/v2/threads/${deadlineId}/messages`)
  assert.equal(calls[2].request.headers['Idempotency-Key'], idempotencyKeys[0])
  assert.deepEqual(JSON.parse(calls[2].request.body), { question: 'What is due?', locale: 'en' })
})

test('reports safe errors and leaves retry and its operation UUID to the caller', async t => {
  let responses = 0
  const calls = fakeApi(t, () => {
    responses += 1
    if (responses === 1) throw new TypeError('private transport details')
    if (responses === 2) return Response.json({
      request_id: 'synthetic-rate-limit',
      error: { code: 'rate_limited', message_key: 'workspace.rateLimited', retry_after_seconds: 15, detail: 'private' },
    }, { status: 429 })
    if (responses === 3) return Response.json({ data: { status: 'deleted' } })
    return new Response('private server details', { status: 502 })
  })
  const client = await createWorkspaceClient(config, session)
  const options = { idempotencyKey: idempotencyKeys[0] }

  await assert.rejects(client.deleteDeadline(deadlineId, options), withCode('network'))
  assert.equal(calls.length, 2)
  await assert.rejects(client.deleteDeadline(deadlineId, options), error => {
    assert.ok(withCode('rate_limited')(error))
    assert.equal(error.status, 429)
    assert.equal(error.requestId, 'synthetic-rate-limit')
    assert.equal(error.messageKey, 'workspace.rateLimited')
    assert.equal(error.retryAfterSeconds, 15)
    assert.doesNotMatch(error.message, /private/)
    return true
  })
  assert.deepEqual(calls.slice(1).map(({ request }) => request.headers['Idempotency-Key']), [
    options.idempotencyKey, options.idempotencyKey,
  ])
  await assert.rejects(client.deleteDeadline(deadlineId, options), withCode('protocol'))
  await assert.rejects(client.listDeadlines(), error => withCode('http')(error) && error.status === 502)
})

test('does not expose a client until the existing eligibility check verifies the session', async t => {
  const controller = new AbortController()
  const replies = [
    Response.json(envelope(eligibility)),
    new Response(null, { status: 401 }),
    new Response(null, { status: 403 }),
    new Response(null, { status: 503 }),
    Response.json(envelope({ ...eligibility, allowed_mode: 'public-demo' })),
  ]
  const fetch = t.mock.method(globalThis, 'fetch', async (target, request) => {
    assert.equal(target, config.apiOrigin + '/api/v2/session')
    assert.equal(request.signal instanceof AbortSignal, true)
    return replies.shift()
  })
  assert.deepEqual(await verifySession(config, session, controller.signal), { state: authState.verified, role: 'student' })
  assert.deepEqual(await verifySession(config, session, controller.signal), { state: authState.denied })
  await assert.rejects(createWorkspaceClient(config, session), withCode('denied'))
  await assert.rejects(createWorkspaceClient(config, session), withCode('unavailable'))
  await assert.rejects(createWorkspaceClient(config, session), withCode('denied'))
  assert.equal(fetch.mock.callCount(), 5)
})

test('honors both operation aborts and the verified session lifetime', async t => {
  let startRequest
  const requestStarted = new Promise(resolve => { startRequest = resolve })
  const calls = fakeApi(t, (_url, { signal }) => new Promise((_, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), { once: true })
    startRequest()
  }))
  const lifetime = new AbortController()
  const client = await createWorkspaceClient(config, session, { signal: lifetime.signal })
  const operation = new AbortController()
  operation.abort()
  await assert.rejects(client.getCourse(courseId, { signal: operation.signal }), { name: 'AbortError' })
  const pending = client.getCourse(courseId, { signal: new AbortController().signal })
  await requestStarted
  lifetime.abort()
  await assert.rejects(pending, { name: 'AbortError' })
  await assert.rejects(client.listDeadlines(), { name: 'AbortError' })
  assert.equal(calls.length, 2)
})

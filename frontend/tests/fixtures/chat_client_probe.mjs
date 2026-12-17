import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'

const [modulePath, transportPath, apiOrigin, phase, stateFile, courseId, citationJson] = process.argv.slice(2)
assert.match(apiOrigin, /^http:\/\/127\.0\.0\.1:\d+$/)
const { ChatApiError, createChatClient } = await import(pathToFileURL(modulePath))
const { WorkspaceApiError, openWorkspaceTransport } = await import(pathToFileURL(transportPath))
const citation = JSON.parse(citationJson)
const question = { question: 'Когда нужно сдать работу?', locale: 'ru' }
const token = process.env.CHAT_SMOKE_TOKEN
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const mutation = () => ({ idempotencyKey: randomUUID() })

const nativeFetch = globalThis.fetch
const statuses = []
globalThis.fetch = async (url, options) => {
  const destination = new URL(url)
  assert.equal(destination.origin, apiOrigin)
  assert.ok(destination.pathname.startsWith('/api/v2/'))
  assert.equal(options.headers.Authorization, 'Bearer ' + token)
  assert.equal(options.credentials, 'omit')
  assert.equal(options.redirect, 'error')
  assert.equal(options.cache, 'no-store')
  if (options.method === 'POST') {
    assert.equal(options.headers['Content-Type'], 'application/json')
    assert.match(options.headers['Idempotency-Key'], uuid)
  }
  const response = await nativeFetch(url, options)
  assert.equal(response.headers.get('cache-control'), 'no-store')
  statuses.push(response.status)
  return response
}

async function result(promise, status = 200) {
  const payload = await promise
  assert.match(payload.request_id, uuid)
  assert.equal(statuses.at(-1), status)
  return payload.data
}

async function rejected(promise, code, status) {
  await assert.rejects(promise, (error) => {
    assert.ok(error instanceof (status ? WorkspaceApiError : ChatApiError))
    assert.equal(error.code, code)
    assert.equal(error.status, status)
    if (status) {
      assert.match(error.requestId, uuid)
      assert.equal(error.messageKey, 'errors.' + code)
    }
    return true
  })
  if (status) assert.equal(statuses.at(-1), status)
}

const lifetime = new AbortController()
const call = await openWorkspaceTransport({ apiOrigin }, { access_token: token }, { signal: lifetime.signal })
const client = createChatClient(call)
assert.deepEqual(statuses, [200])

if (phase === 'seed') {
  await rejected(client.createThread('wrong-course', mutation()), 'invalid-input')
  await rejected(client.createThread(courseId), 'invalid-input')
  await rejected(client.sendMessage(courseId, { question: 'x'.repeat(601), locale: 'ru' }, mutation()), 'invalid-input')
  await rejected(client.listThreads(courseId, { limit: 51 }), 'invalid-input')
  assert.deepEqual(statuses, [200])

  const createKey = mutation()
  const thread = await result(client.createThread(courseId, createKey), 201)
  assert.match(thread.id, uuid)
  assert.notEqual(thread.id, courseId)
  assert.equal(thread.course_id, courseId)
  assert.deepEqual(await result(client.createThread(courseId, createKey), 201), thread)

  const list = await result(client.listThreads(courseId))
  assert.equal(list.items.filter(({ id }) => id === thread.id).length, 1)
  const firstPage = await result(client.listThreads(courseId, { limit: 1 }))
  const secondPage = await result(client.listThreads(courseId, { limit: 1, cursor: firstPage.next_cursor }))
  assert.equal(firstPage.items.length, 1)
  assert.equal(secondPage.items.length, 1)
  assert.notEqual(firstPage.items[0].id, secondPage.items[0].id)
  assert.deepEqual(await result(client.listMessages(thread.id)), { items: [], next_cursor: null })

  const sendKey = mutation()
  const answer = await result(client.sendMessage(thread.id, question, sendKey))
  assert.equal(answer.kind, 'grounded')
  assert.equal(answer.locale, 'ru')
  assert.deepEqual(answer.citations, [citation])
  assert.deepEqual(await result(client.sendMessage(thread.id, question, sendKey)), answer)
  const firstMessage = await result(client.listMessages(thread.id, { limit: 1 }))
  assert.equal(firstMessage.items.length, 1)
  assert.equal(firstMessage.items[0].role, 'user')
  assert.equal(firstMessage.items[0].text, question.question)
  const secondMessage = await result(client.listMessages(thread.id, { limit: 1, cursor: firstMessage.next_cursor }))
  assert.deepEqual(secondMessage, { items: [{ ...answer, role: 'assistant' }], next_cursor: null })
  assert.deepEqual(await result(client.getSource(citation.document_id)), citation)
  await writeFile(stateFile, JSON.stringify({ thread, messages: [firstMessage.items[0], secondMessage.items[0]] }))
  const beforeAbort = statuses.length
  lifetime.abort()
  await assert.rejects(client.listMessages(thread.id), { name: 'AbortError' })
  assert.equal(statuses.length, beforeAbort)
  console.log('PASS JS seed: verified session, all five client methods, two cursors, idempotency, validation and abort')
} else {
  const { thread, messages } = JSON.parse(await readFile(stateFile, 'utf8'))
  if (phase === 'restart') {
    assert.deepEqual(await result(client.listMessages(thread.id)), { items: messages, next_cursor: null })
    assert.deepEqual(await result(client.getSource(citation.document_id)), citation)
    await rejected(client.sendMessage(thread.id, question, mutation()), 'provider_unavailable', 503)
    assert.deepEqual(await result(client.listMessages(thread.id)), { items: messages, next_cursor: null })
    console.log('PASS JS restart: new verified session reopened transcript and citation; client mapped default 503')
  } else {
    assert.equal(phase, 'removed')
    await rejected(client.getSource(citation.document_id), 'resource_missing', 404)
    await rejected(client.listMessages(thread.id), 'resource_missing', 404)
    console.log('PASS JS removed: client mapped 404 for citation and transcript after course removal')
  }
}

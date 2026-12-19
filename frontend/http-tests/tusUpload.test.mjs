import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { once } from 'node:events'
import { createServer } from 'node:http'
import { test } from 'node:test'

import { TusUploadError, uploadTus } from '../src/features/documents/tusUpload.js'

const fileLimit = 10_000_000
const chunkSize = 3 * 1024 * 1024
const reservedPath = '/storage/v1/upload/resumable/reserved-document-fixture'
const protocolHeaders = { 'Tus-Resumable': '1.0.0' }
const authorization = 'Bearer synthetic-loopback-token'
const options = { timeout: 8000 }

function sampleFile(size) {
  const bytes = Buffer.alloc(size)
  for (let index = 0; index < bytes.length; index += 1) bytes[index] = index % 251
  return new File([bytes], 'syllabus.pdf', { type: 'application/pdf' })
}

function sha256(bytes) {
  return createHash('sha256').update(bytes).digest('hex')
}

async function startStorage(t, length, faults = {}) {
  const calls = []
  const committed = []
  let offset = 0
  let patchCount = 0
  let acknowledgeCommit
  const firstCommit = new Promise(resolve => { acknowledgeCommit = resolve })

  async function respond(request, response) {
    const { method, url, headers } = request
    const record = { method, url, version: headers['tus-resumable'], authorization: headers.authorization }
    calls.push(record)
    if (url !== reservedPath) return response.writeHead(404, protocolHeaders).end()

    if (method === 'HEAD') {
      if (faults.redirect) return response.writeHead(307, { Location: faults.redirect }).end()
      return response.writeHead(faults.headStatus ?? 200, {
        ...protocolHeaders, 'Upload-Length': faults.headLength ?? length, 'Upload-Offset': offset,
      }).end()
    }
    if (method !== 'PATCH') return response.writeHead(405, protocolHeaders).end()

    const pieces = []
    for await (const piece of request) pieces.push(piece)
    const body = Buffer.concat(pieces)
    const requestOffset = headers['upload-offset']
    Object.assign(record, { offset: requestOffset, bytes: body.length, contentType: headers['content-type'] })
    patchCount += 1
    if (faults.patchStatus) return response.writeHead(faults.patchStatus, protocolHeaders).end()
    if (requestOffset !== String(offset) || !body.length || body.length > chunkSize || offset + body.length > length) {
      return response.writeHead(409, protocolHeaders).end()
    }

    committed.push(body)
    offset += body.length
    if (patchCount === 1) {
      acknowledgeCommit(offset)
      if (faults.dropFirstAcknowledgement) return request.socket.destroy()
      if (faults.holdFirstAcknowledgement) return
    }
    return response.writeHead(204, {
      ...protocolHeaders, 'Upload-Offset': faults.wrongPatchOffset ?? offset,
    }).end()
  }

  const server = createServer((request, response) => {
    respond(request, response).catch(error => response.destroy(error))
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  t.after(async () => {
    const closed = once(server, 'close')
    server.close()
    server.closeAllConnections()
    await closed
  })
  const origin = `http://127.0.0.1:${server.address().port}`
  return {
    calls, committed, firstCommit, origin,
    upload: { uploadUrl: origin + reservedPath, allowedOrigin: origin, headers: { Authorization: authorization } },
  }
}

function transferError(code, status) {
  return error => {
    assert.ok(error instanceof TusUploadError)
    assert.equal(error.code, code)
    if (status !== undefined) assert.equal(error.status, status)
    return true
  }
}

test('uploads the exact cap with real bounded PATCH requests and confirmed progress', options, async t => {
  const file = sampleFile(fileLimit)
  const storage = await startStorage(t, file.size)
  const progress = []

  const result = await uploadTus(file, { ...storage.upload, onProgress: offset => progress.push(offset) })

  assert.equal(result.offset, fileLimit)
  assert.deepEqual(progress, [0, chunkSize, 2*chunkSize, 3*chunkSize, fileLimit])
  assert.deepEqual(storage.calls.map(call => call.method), ['HEAD', 'PATCH', 'PATCH', 'PATCH', 'PATCH'])
  for (const call of storage.calls) {
    assert.equal(call.version, '1.0.0')
    assert.equal(call.authorization, authorization)
    assert.equal(call.url, reservedPath)
  }
  const [, first, , , last] = storage.calls
  assert.deepEqual([first.offset, last.offset], ['0', String(3*chunkSize)])
  assert.deepEqual([first.bytes, last.bytes], [chunkSize, fileLimit - 3*chunkSize])
  assert.equal(first.contentType, 'application/offset+octet-stream')
  assert.equal(last.contentType, first.contentType)
  assert.equal(sha256(Buffer.concat(storage.committed)), sha256(Buffer.from(await file.arrayBuffer())))
})

test('retry reads the server offset after a committed chunk loses its acknowledgement', options, async t => {
  const file = sampleFile(fileLimit)
  const storage = await startStorage(t, file.size, { dropFirstAcknowledgement: true })
  const progress = []
  const transfer = { ...storage.upload, onProgress: offset => progress.push(offset) }

  await assert.rejects(uploadTus(file, transfer), transferError('network'))
  assert.equal(await storage.firstCommit, chunkSize)
  assert.deepEqual(progress, [0])
  assert.deepEqual(storage.calls.map(call => call.method), ['HEAD', 'PATCH'])

  const result = await uploadTus(file, transfer)
  assert.equal(result.offset, file.size)
  assert.deepEqual(progress, [0, chunkSize, 2*chunkSize, 3*chunkSize, fileLimit])
  assert.deepEqual(storage.calls.map(call => call.method), ['HEAD', 'PATCH', 'HEAD', 'PATCH', 'PATCH', 'PATCH'])
  assert.equal(storage.calls.at(-1).offset, String(3*chunkSize))
  assert.deepEqual(storage.committed.map(body => body.length), [chunkSize, chunkSize, chunkSize, fileLimit - 3*chunkSize])
  assert.equal(sha256(Buffer.concat(storage.committed)), sha256(Buffer.from(await file.arrayBuffer())))
})

test('abort while waiting for acknowledgement suppresses progress and further chunks', options, async t => {
  const file = sampleFile(fileLimit)
  const storage = await startStorage(t, file.size, { holdFirstAcknowledgement: true })
  const progress = []
  const controller = new AbortController()
  const reason = new DOMException('Upload paused by the user', 'AbortError')
  const pending = uploadTus(file, {
    ...storage.upload, signal: controller.signal, onProgress: offset => progress.push(offset),
  })
  const aborted = assert.rejects(pending, error => error === reason)

  assert.equal(await storage.firstCommit, chunkSize)
  controller.abort(reason)
  await aborted

  assert.deepEqual(progress, [0])
  assert.deepEqual(storage.calls.map(call => call.method), ['HEAD', 'PATCH'])
  assert.deepEqual(storage.committed.map(body => body.length), [chunkSize])
})

for (const [label, status, phase, code] of [
  ['missing reservation', 404, 'head', 'expired'],
  ['expired during a transfer', 410, 'patch', 'expired'],
  ['storage access denied', 403, 'head', 'denied'],
  ['server offset conflict', 409, 'patch', 'conflict'],
  ['other client error', 429, 'patch', 'http'],
]) {
  test(`stops on ${label} and reports HTTP ${status}`, options, async t => {
    const file = sampleFile(128)
    const storage = await startStorage(t, file.size, { [`${phase}Status`]: status })

    await assert.rejects(uploadTus(file, storage.upload), transferError(code, status))
    assert.deepEqual(storage.calls.map(call => call.method), phase === 'head' ? ['HEAD'] : ['HEAD', 'PATCH'])
    assert.equal(storage.committed.length, 0)
  })
}

test('rejects inconsistent remote length and acknowledgement without claiming progress', options, async t => {
  const file = sampleFile(128)
  const wrongLength = await startStorage(t, file.size, { headLength: file.size + 1 })
  const wrongOffset = await startStorage(t, file.size, { wrongPatchOffset: file.size - 1 })
  const progress = []
  const onProgress = offset => progress.push(offset)

  await assert.rejects(uploadTus(file, { ...wrongLength.upload, onProgress }), transferError('protocol'))
  assert.deepEqual(progress, [])
  assert.deepEqual(wrongLength.calls.map(call => call.method), ['HEAD'])
  await assert.rejects(uploadTus(file, { ...wrongOffset.upload, onProgress }), transferError('protocol'))
  assert.deepEqual(progress, [0])
  assert.deepEqual(wrongOffset.calls.map(call => call.method), ['HEAD', 'PATCH'])
})

test('rejects 10,000,001 bytes before contacting storage', options, async t => {
  const file = sampleFile(fileLimit + 1)
  const storage = await startStorage(t, file.size)

  await assert.rejects(uploadTus(file, storage.upload), transferError('invalid-file'))
  assert.deepEqual(storage.calls, [])
})

test('rejects an upload URL at a different origin before sending any request', options, async t => {
  const file = sampleFile(128)
  const source = await startStorage(t, file.size)
  const destination = await startStorage(t, file.size)
  const transfer = { ...source.upload, uploadUrl: destination.upload.uploadUrl }

  await assert.rejects(uploadTus(file, transfer), transferError('invalid-target'))
  assert.deepEqual(source.calls, [])
  assert.deepEqual(destination.calls, [])
})

test('blocks Storage redirects without contacting the redirect destination', options, async t => {
  const file = sampleFile(128)
  const destination = await startStorage(t, file.size)
  const source = await startStorage(t, file.size, { redirect: destination.upload.uploadUrl })

  await assert.rejects(uploadTus(file, source.upload), transferError('network'))
  assert.deepEqual(source.calls.map(call => call.method), ['HEAD'])
  assert.deepEqual(destination.calls, [])
})

test('resumes the original file and replays uncertain finalization with one key', options, async t => {
  const { createReservedUpload } = await import('../src/features/documents/reservedUpload.js')
  const file = sampleFile(fileLimit)
  const storage = await startStorage(t, file.size, { dropFirstAcknowledgement: true })
  const finalized = []
  const receipt = { data: { status: 'duplicate' }, request_id: crypto.randomUUID() }
  const client = { async finalizeDocument(id, version, { idempotencyKey }) {
    finalized.push({ id, version, idempotencyKey })
    if (finalized.length === 1) throw new Error('Response lost')
    return receipt
  } }
  const reservation = { document_id: crypto.randomUUID(), version: 1 }
  const operation = createReservedUpload({ client, reservation, file, resource: storage.upload })
  const first = operation.run()
  await assert.rejects(operation.run(), /already in progress/)
  await assert.rejects(first, transferError('network'))
  assert.equal(finalized.length, 0)
  await assert.rejects(operation.run(), /Response lost/)
  assert.deepEqual(await operation.run(), receipt)
  assert.deepEqual(await operation.run(), receipt)
  assert.equal(finalized.length, 2)
  assert.deepEqual(finalized[0], finalized[1])
  assert.equal(finalized[0].id, reservation.document_id)
  assert.equal(finalized[0].version, 1)
  assert.deepEqual(storage.calls.map(call => call.method), ['HEAD', 'PATCH', 'HEAD', 'PATCH', 'PATCH', 'PATCH'])
})

test('accepts explicit Storage credentials and rejects unrelated headers before transfer', options, async t => {
  const file = sampleFile(128)
  const storage = await startStorage(t, file.size)
  await assert.rejects(uploadTus(file, { ...storage.upload, headers: { 'X-Unrelated': 'value' } }), transferError('invalid-headers'))
  assert.deepEqual(storage.calls, [])
  await uploadTus(file, { ...storage.upload, headers: {
    Authorization: authorization, apikey: 'synthetic-public-key', 'x-signature': 'synthetic-storage-signature',
  } })
  assert.deepEqual(storage.calls.map(call => call.method), ['HEAD', 'PATCH'])
})

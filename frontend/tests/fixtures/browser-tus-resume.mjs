import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { once } from 'node:events'
import { readFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { chromium } from 'playwright'
import { readableUploads } from './readable-uploads.mjs'

const file = readableUploads.maxPdf()
const expectedDigest = createHash('sha256').update(file.buffer).digest('hex')
const source = await readFile(new URL('../../src/features/documents/tusUpload.js', import.meta.url))
const app = createServer((req, res) => {
  if (req.url === '/tus.js') return res.writeHead(200, { 'Content-Type': 'text/javascript' }).end(source)
  res.writeHead(200, { 'Content-Type': 'text/html' }).end('<!doctype html><title>Local TUS transfer</title><input type="file">')
})
async function listen(server) {
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  return 'http://127.0.0.1:' + server.address().port
}
const pageOrigin = await listen(app)
const resources = new Map()
const storage = createServer(async (req, res) => {
  const state = resources.get(req.url)
  if (!state || req.headers.origin !== pageOrigin || req.headers.cookie) return res.writeHead(403).end()
  res.setHeader('Access-Control-Allow-Origin', pageOrigin)
  res.setHeader('Access-Control-Allow-Headers', 'Authorization,Tus-Resumable,Upload-Offset,Content-Type')
  res.setHeader('Access-Control-Allow-Methods', 'HEAD,PATCH,OPTIONS')
  res.setHeader('Access-Control-Expose-Headers', 'Tus-Resumable,Upload-Length,Upload-Offset')
  if (req.method === 'OPTIONS') return res.writeHead(204).end()
  if (req.headers.authorization !== 'Bearer synthetic-storage-only') return res.writeHead(401).end()
  res.setHeader('Tus-Resumable', '1.0.0')
  state.calls.push([req.method, state.offset])
  if (req.method === 'HEAD') {
    return res.writeHead(200, { 'Upload-Length': file.buffer.length, 'Upload-Offset': state.offset }).end()
  }
  if (req.method !== 'PATCH' || req.headers['upload-offset'] !== String(state.offset)) return res.writeHead(409).end()
  for await (const part of req) { state.digest.update(part); state.offset += part.length }
  res.writeHead(204, { 'Upload-Offset': state.offset }).end()
})
let browser
try {
  const storageOrigin = await listen(storage)
  browser = await chromium.launch()
  for (const width of [375, 1440]) {
    const state = { offset: 0, digest: createHash('sha256'), calls: [] }
    resources.set('/' + width, state)
    const context = await browser.newContext({ viewport: { width, height: 860 } })
    try {
      await context.addCookies([{ url: storageOrigin, name: 'session', value: 'synthetic-cookie' }])
      const page = await context.newPage()
      await page.goto(pageOrigin)
      await page.locator('input').setInputFiles(file)
      const progress = await page.evaluate(async ({ storageOrigin, width }) => {
        const { uploadTus } = await import('/tus.js')
        const file = document.querySelector('input').files[0]
        const target = { allowedOrigin: storageOrigin, uploadUrl: storageOrigin + '/' + width,
          headers: { Authorization: 'Bearer synthetic-storage-only' } }
        const pause = new AbortController()
        const offsets = []
        try {
          await uploadTus(file, { ...target, signal: pause.signal, onProgress(value) {
            offsets.push(value)
            if (value > 0) pause.abort()
          } })
          throw new Error('Expected the transfer to pause')
        } catch (error) {
          if (error.name !== 'AbortError') throw error
        }
        await uploadTus(file, { ...target, onProgress(value) { offsets.push(value) } })
        return offsets
      }, { storageOrigin, width })
      assert.deepEqual(progress, [0, 6_291_456, 6_291_456, 10_000_000])
      assert.deepEqual(state.calls, [['HEAD', 0], ['PATCH', 0], ['HEAD', 6_291_456], ['PATCH', 6_291_456]])
      assert.equal(state.digest.digest('hex'), expectedDigest)
      console.log(width + ' px PASS: original PDF restored, 10000000 bytes; offsets ' + progress.join(', ') + '; SHA-256 ' + expectedDigest)
    } finally { await context.close() }
  }
} finally {
  await browser?.close()
  storage.close()
  app.close()
}

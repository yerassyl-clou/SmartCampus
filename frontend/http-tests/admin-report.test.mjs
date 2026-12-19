import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { createAdminSource, normalizeReport } from '../src/features/admin/report.js'
import { reportLabel } from '../src/features/admin/labels.js'

const fixture = name => readFile(new URL('../../backend/tests/fixtures/admin_metrics/normal.' + name, import.meta.url), 'utf8')
const payload = JSON.parse(await fixture('json'))
const csv = await fixture('csv')

test('creates a server-timed snapshot and downloads that snapshot verbatim', async () => {
  const {signal} = new AbortController()
  const calls = []
  const source = createAdminSource(async (...args) => {
    calls.push(args)
    return args[0] === 'POST' ? payload : new Response(csv, {headers:{'Content-Type':'text/csv; charset=utf-8'}})
  })
  const report = await source.read(signal)
  assert.equal(report.snapshot_id, payload.data[0].snapshot_id)
  assert.deepEqual(report.metrics, payload.data)
  assert.equal(await (await source.download(report.snapshot_id, signal)).text(), csv)
  const {idempotencyKey} = calls[0][2]
  assert.match(idempotencyKey, /^[a-f0-9-]{36}$/)
  assert.deepEqual(calls, [
    ['POST','/admin/metrics',{body:{}, idempotencyKey, signal}],
    ['GET','/admin/metrics/export?snapshot_id=' + report.snapshot_id,{raw:true, signal}],
  ])
  await source.read(signal)
  assert.notEqual(calls[2][2].idempotencyKey, idempotencyKey)
  await assert.rejects(source.download('invalid&mode=other', signal))
  assert.equal(calls.length, 3)
})

test('rejects mixed scope, duplicate metrics, invalid counts and reversed intervals', () => {
  for (const field of ['snapshot_id','workspace_id','release_id','classification','mode','window_from','window_until','timezone','as_of','observed_from']) {
    const rows = structuredClone(payload.data)
    rows[1][field] += 'other'
    assert.throws(() => normalizeReport(rows), /scope/)
  }
  const [first] = payload.data
  assert.throws(() => normalizeReport([first, first]))
  assert.throws(() => normalizeReport([{...first, value:-1}]))
  assert.throws(() => normalizeReport([{...first, effective_until:first.window_from}]))
})

test('new metric labels, zero and unavailable coverage', () => {
  const keys = ['document_uploaded','document_ready','syllabus_uploaded','syllabus_ready',
    'user_messages','assistant_messages','chat_users','daily_active_history']
  const rows = keys.map(metric => ({...payload.data[0], metric, value:0}))
  Object.assign(rows.at(-1), {coverage_status:'unavailable', limitation:'Missing history'})
  const {metrics} = normalizeReport(rows)
  assert.equal(metrics[0].value, 0)
  assert.equal(metrics.at(-1).value, null)
  assert.equal(metrics.at(-1).limitation, 'Missing history')
  for (const key of keys) {
    const translations = ['en','ru','kk'].map(locale => reportLabel(locale, () => 'shared')(key))
    assert.ok(translations.every(Boolean))
  }
})

test('propagates access failures and rejects non-CSV responses', async () => {
  const denied = createAdminSource(async () => { throw Object.assign(new Error(), {status:403}) })
  await assert.rejects(denied.read(), {status:403})
  const invalid = createAdminSource(async () => new Response('{}'))
  await assert.rejects(invalid.download(payload.data[0].snapshot_id))
})

test('retry after a lost response reuses the report key only until a successful read', async () => {
  const keys = []
  const source = createAdminSource(async (method, path, options) => {
    keys.push(options.idempotencyKey)
    if (keys.length === 1) throw new Error('offline')
    return payload
  })
  await assert.rejects(source.read(), /offline/)
  await source.read()
  await source.read()
  assert.equal(keys[0], keys[1])
  assert.notEqual(keys[1], keys[2])
})

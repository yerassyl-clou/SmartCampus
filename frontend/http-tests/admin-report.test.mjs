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
  const [first, ...rest] = payload.data
  assert.throws(() => normalizeReport([...payload.data, first]), /metric/)
  assert.throws(() => normalizeReport([{...first, value:-1}, ...rest]), /aggregate/)
  assert.throws(() => normalizeReport([{...first, effective_until:first.window_from}, ...rest]), /interval/)
})

test('new metric labels, zero and unavailable coverage', () => {
  const keys = ['document_uploaded','document_ready','syllabus_uploaded','syllabus_ready',
    'user_messages','assistant_messages','chat_users','daily_active_history']
  const rows = structuredClone(payload.data)
  const {metrics} = normalizeReport(rows)
  assert.equal(metrics.find(row => row.metric === 'new_registered').value, 0)
  const history = metrics.find(row => row.metric === 'daily_active_history')
  assert.equal(history.value, null)
  assert.ok(history.limitation)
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

test('every metric is required once, regardless of order or observed value', () => {
  assert.equal(normalizeReport([]), null)
  for (const missing of payload.data) {
    assert.throws(() => normalizeReport(payload.data.filter(row => row !== missing)), /Incomplete/)
  }
  const reversed = [...payload.data].reverse()
  assert.deepEqual(normalizeReport(reversed).metrics, reversed)
  assert.throws(() => normalizeReport(reversed, true), /scope/)
  for (const [classification, mode] of [['registered','test'], ['synthetic','live']]) {
    const rows = reversed.map(row => ({ ...row, classification, mode }))
    for (const synthetic of [false,true]) assert.throws(() => normalizeReport(rows, synthetic), /scope/)
  }
})

test('missing evidence cannot be a measured zero and partial evidence needs a reason', () => {
  const withChange = (metric, patch) => normalizeReport(payload.data.map(row =>
    row.metric === metric ? { ...row, ...patch } : row))
  for (const patch of [{value:0}, {value:1}, {limitation:' '}, {coverage_percent:0}]) {
    assert.throws(() => withChange('user_messages', patch), /coverage/)
  }
  assert.throws(() => withChange('new_registered', {value:null}), /coverage/)
  const partial = {coverage_status:'partial', coverage_percent:null, limitation:'Limited observation'}
  assert.equal(withChange('new_registered', partial).metrics[1].value, 0)
  for (const key of ['coverage_as_of','source_version','limitation']) {
    assert.throws(() => withChange('new_registered', {...partial, [key]:null}), /coverage/)
  }
  const missing = {value:null, coverage_status:'unavailable', coverage_percent:null, limitation:'No evidence'}
  const row = withChange('new_registered', missing).metrics[1]
  assert.equal(row.value, null)
  assert.equal(row.denominator, 6)
})

test('window bounds include the stock instant and preserve historical null bounds', () => {
  const rows = structuredClone(payload.data)
  const [stock, registration, daily] = rows
  const check = () => normalizeReport(rows)
  stock.effective_from = '2026-12-08T05:00:00Z'
  assert.deepEqual(check().metrics, rows)
  stock.effective_from = stock.effective_until = null
  assert.deepEqual(check().metrics, rows)
  for (const patch of [
    {effective_from:'2026-10-31T23:59:59.999999+05:00'},
    {effective_until:'2026-12-08T09:59:59.999999+05:00'},
    {coverage_as_of:'2026-12-08T10:00:00.000001+05:00'},
    {effective_from:registration.effective_until}, {effective_from:null},
    {effective_from:'2026-11-31T00:00:00+05:00'},
  ]) {
    Object.assign(registration, patch)
    assert.throws(check)
    Object.assign(registration, payload.data[1])
  }
  Object.assign(daily, {effective_from:daily.effective_until, value:null, coverage_status:'unavailable',
    coverage_percent:null, limitation:'Day just started'})
  assert.deepEqual(check().metrics, rows)
  for (const row of rows) row.observed_from = '2026-11-01T00:00:00.000001+05:00'
  assert.throws(check, /interval/)
})

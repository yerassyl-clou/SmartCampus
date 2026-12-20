import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { createAdminSource } from '../src/features/admin/report.js'

const fixture = new URL('../../backend/tests/fixtures/admin_metrics/normal.json', import.meta.url)
const { data } = JSON.parse(await readFile(fixture, 'utf8'))

test('account pages require explicit test scope and match the frozen report', async () => {
  const rows = data.map(row => ({ ...row, classification:'synthetic', mode:'test' }))
  rows[0].value = 26
  for (const metric of ['document_uploaded','user_messages']) {
    Object.assign(rows.find(row => row.metric === metric), rows[1], { metric, value:26 })
  }
  const accounts = [{ account_id:crypto.randomUUID(), document_uploaded:0, user_messages:1 }]
  const page = { ...rows[1], accounts, page:2, page_size:25, total:26 }
  const source = createAdminSource(async (method, path) => {
    if (method === 'POST') return { data:rows }
    assert.equal(path, '/admin/metrics/accounts?snapshot_id=' + page.snapshot_id + '&page=2&page_size=25')
    return { data:page }
  })
  await assert.rejects(source.read(), /scope/)
  const report = await source.read(undefined, true)
  assert.deepEqual((await source.accounts(report, 2)).accounts, accounts)
  await assert.rejects(source.accounts(report, 0), /page/)
  for (const field of ['as_of', 'workspace_id', 'release_id', 'classification', 'effective_from']) {
    const before = page[field]
    page[field] = 'changed'
    await assert.rejects(source.accounts(report, 2), /account report/)
    page[field] = before
  }
  await assert.rejects(source.accounts(report, 2147483648), /page/)
  accounts[0].user_messages = 27
  await assert.rejects(source.accounts(report, 2), /account report/)
  accounts[0].user_messages = -1
  await assert.rejects(source.accounts(report, 2), /account report/)
})

test('both roster counters must match coverage, observed values and full-page totals', async () => {
  const rows = structuredClone(data)
  const counters = ['document_uploaded','user_messages']
  const accounts = Array.from({length:6}, () =>
    ({account_id:crypto.randomUUID(), document_uploaded:0, user_messages:0}))
  const page = { ...rows[1], total:6, accounts, page:1, page_size:25 }
  const source = createAdminSource(async method => ({data:method === 'POST' ? rows : page}))
  for (const metric of counters) {
    Object.assign(rows.find(row => row.metric === metric), rows[1], {metric})
  }
  const report = await source.read()
  const load = () => source.accounts(report, 1)
  assert.deepEqual((await load()).accounts, accounts)
  for (const metric of counters) {
    const row = report.metrics.find(row => row.metric === metric)
    for (const key of ['effective_from','effective_until','limitation','coverage_status']) {
      const before = row[key]
      row[key] = 'different'
      await assert.rejects(load(), /account report/)
      row[key] = before
    }
    for (const value of [null, 1, -1, '0', undefined]) {
      accounts[0][metric] = value
      await assert.rejects(load(), /account report/)
    }
    accounts[0][metric] = 0
    row.value = 1
    await assert.rejects(load(), /account report/)
    accounts[0][metric] = 1
    await load()
  }
  accounts[1].account_id = accounts[0].account_id.toUpperCase()
  await assert.rejects(load(), /account report/)
})

test('unavailable account activity stays null for both counters', async () => {
  const rows = structuredClone(data)
  const missing = {coverage_status:'unavailable', effective_from:null, effective_until:null,
    limitation:'Unverified', coverage_percent:null, value:null}
  for (const row of rows) {
    if (['document_uploaded','user_messages'].includes(row.metric)) Object.assign(row, missing)
  }
  const accounts = Array.from({length:6}, () =>
    ({account_id:crypto.randomUUID(), document_uploaded:null, user_messages:null}))
  const page = { ...rows[0], ...missing, total:6, accounts, page:1, page_size:25 }
  const source = createAdminSource(async method => ({data:method === 'POST' ? rows : page}))
  const report = await source.read()
  assert.deepEqual((await source.accounts(report, 1)).accounts, accounts)
  for (const metric of ['document_uploaded','user_messages']) {
    accounts[0][metric] = 0
    await assert.rejects(source.accounts(report, 1), /account report/)
    accounts[0][metric] = null
  }
})

test('empty rosters and pages beyond the end preserve the frozen total', async () => {
  const rows = structuredClone(data)
  for (const row of rows) {
    if (row.value !== null) row.value = 0
    if (row.denominator !== null) row.denominator = 0
    if (['document_uploaded','user_messages'].includes(row.metric)) {
      Object.assign(row, rows[1], {metric:row.metric})
    }
  }
  const page = { ...rows[1], total:0, accounts:[], page:1, page_size:25 }
  const source = createAdminSource(async method => ({data:method === 'POST' ? rows : page}))
  const report = await source.read()
  assert.equal((await source.accounts(report, 1)).total, 0)
  page.total = 25
  await assert.rejects(source.accounts(report, 1), /account report/)
  rows[0].value = 25
  page.page = 2
  assert.deepEqual((await source.accounts(await source.read(), 2)).accounts, [])
})

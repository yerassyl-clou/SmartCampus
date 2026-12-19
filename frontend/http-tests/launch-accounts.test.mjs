import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { createAdminSource } from '../src/features/admin/report.js'

const fixture = new URL('../../backend/tests/fixtures/admin_metrics/normal.json', import.meta.url)
const { data } = JSON.parse(await readFile(fixture, 'utf8'))

test('account pages require explicit test scope and match the frozen report', async () => {
  const rows = ['total_registered', 'document_uploaded', 'user_messages'].map(metric =>
    ({ ...data[0], classification:'synthetic', mode:'test', metric, value:26 }))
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
  accounts[0].user_messages = -1
  await assert.rejects(source.accounts(report, 2), /account report/)
})

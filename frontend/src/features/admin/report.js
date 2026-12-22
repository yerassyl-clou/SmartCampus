const scope = ['snapshot_id', 'workspace_id', 'release_id', 'classification', 'mode',
  'window_from', 'window_until', 'timezone', 'as_of', 'observed_from']
const keys = new Set(['total_registered', 'new_registered', 'active_accounts', 'rolling_30_day_mau',
  'document_uploaded', 'document_ready', 'syllabus_uploaded', 'syllabus_ready',
  'user_messages', 'assistant_messages', 'chat_users', 'daily_active_history'])
const uuid = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i

// PostgreSQL cutoffs can differ within a single millisecond.
function instant(value) {
  const match = typeof value === 'string' &&
    /^(\d{4}-\d\d-\d\d)T([01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.(\d{1,6}))?(?:Z|[+-]\d\d:\d\d)$/.exec(value)
  const millis = match && Date.parse(value)
  if (!Number.isFinite(millis) || new Date(match[1]).toISOString().slice(0, 10) !== match[1]) {
    throw new Error('Invalid report time')
  }
  return BigInt(millis) * 1000n + BigInt((match[3] ?? '').padEnd(6, '0').slice(3))
}

function count(value) {
  return value === null || (Number.isSafeInteger(value) && value >= 0)
}

export function normalizeReport(rows, synthetic = false) {
  if (!Array.isArray(rows)) throw new Error('Invalid report')
  if (!rows.length) return null
  const first = rows[0]
  if (scope.some(key => typeof first[key] !== 'string' || !first[key].trim())
    || !uuid.test(first.snapshot_id) || !uuid.test(first.workspace_id)
    || first.timezone !== 'Asia/Almaty' || first.classification !== (synthetic ? 'synthetic' : 'registered')
    || first.mode !== (synthetic ? 'test' : 'live')) throw new Error('Invalid scope')
  const cutoff = instant(first.as_of)
  const start = instant(first.window_from)
  const end = instant(first.window_until)
  const observed = instant(first.observed_from)
  if (start > end || end > cutoff || observed > cutoff) {
    throw new Error('Invalid window')
  }
  const seen = new Set()
  const metrics = rows.map(row => {
    if (scope.some(key => row[key] !== first[key])) throw new Error('Mixed report scope')
    const { metric, effective_from: from, effective_until: until, coverage_status: status,
      coverage_percent: percent, coverage_as_of: checked, source_version: source, limitation } = row
    if (!keys.has(metric) || seen.has(metric)) throw new Error('Unexpected metric')
    seen.add(metric)
    if (!count(row.value) || !count(row.denominator)
      || !['complete', 'partial', 'unavailable'].includes(status)
      || (percent !== null && (!Number.isFinite(percent) || percent < 0 || percent > 100))
      || [source, limitation].some(x => x !== null && typeof x !== 'string')) {
      throw new Error('Invalid aggregate')
    }
    const unavailable = status === 'unavailable'
    if (unavailable !== (row.value === null) || (unavailable && percent !== null)
      || (status !== 'complete' && !limitation?.trim())
      || (status === 'partial' && (checked === null || !source?.trim()))
      || (checked !== null && instant(checked) > cutoff)) {
      throw new Error('Invalid coverage')
    }
    // Older snapshots may omit both effective bounds. Never infer them.
    if (from !== null || until !== null) {
      const left = instant(from)
      const right = instant(until)
      if (metric === 'total_registered') {
        if (left !== cutoff || right !== cutoff) throw new Error('Invalid stock interval')
      } else if (left < start || left > right || right !== end
        || (!unavailable && (left === right || left < observed))) {
        throw new Error('Invalid interval')
      }
    }
    return { ...row }
  })
  if (seen.size !== keys.size) throw new Error('Incomplete report')
  return { ...Object.fromEntries(scope.map(key => [key, first[key]])), metrics }
}

function matchesCounter(data, metric, omitted) {
  if (!metric || ['coverage_status','effective_from','effective_until','limitation']
    .some(key => data[key] !== metric[key])) return false
  let sum = 0
  for (const account of data.accounts) {
    const value = account[metric.metric]
    if (!count(value) || (value === null) !== (metric.value === null)) return false
    if (value !== null) sum += value
  }
  // Only a full, unredacted roster must add up to its historical aggregate.
  return metric.value === null || (omitted === 0 && data.accounts.length === data.total
    ? sum === metric.value : sum <= metric.value)
}

export function createAdminSource(call) {
  const pending = new Map()
  return {
    async read(signal, synthetic = false, snapshot) {
      if (snapshot) {
        if (!uuid.test(snapshot)) throw new Error('Invalid snapshot')
        const { data } = await call('GET', '/admin/metrics?snapshot_id=' + snapshot, { signal })
        const report = normalizeReport(data, synthetic)
        if (report?.snapshot_id !== snapshot) throw new Error('Unexpected snapshot')
        return report
      }
      const key = pending.get(synthetic) ?? crypto.randomUUID()
      pending.set(synthetic, key)
      const payload = await call('POST', synthetic ? '/admin/metrics?synthetic=true' : '/admin/metrics', {
        idempotencyKey: key, body: {}, signal,
      })
      const report = normalizeReport(payload.data, synthetic)
      if (key === pending.get(synthetic)) pending.delete(synthetic)
      return report
    },
    async accounts(report, page, signal) {
      if (!uuid.test(report.snapshot_id) || !Number.isSafeInteger(page) || page < 1 || page > 2147483647) {
        throw new Error('Invalid page')
      }
      const size = 25
      const { data } = await call('GET', '/admin/metrics/accounts?snapshot_id=' + report.snapshot_id
        + '&page=' + page + '&page_size=' + size, { signal })
      const expected = report.metrics.find(row => row.metric === 'total_registered')?.value
      const omitted = Object.hasOwn(data, 'omitted_accounts') ? data.omitted_accounts : 0
      if (scope.some(key => data[key] !== report[key]) || data.page !== page || data.page_size !== size
        || !Number.isSafeInteger(data.total) || data.total < 0 || !Number.isSafeInteger(expected)
        || !Number.isSafeInteger(omitted) || omitted < 0 || data.total !== expected - omitted
        || !Array.isArray(data.accounts)
        || data.accounts.length !== Math.min(size, Math.max(0, data.total - (page - 1) * size))
        || data.accounts.some(row => typeof row?.account_id !== 'string' || !uuid.test(row.account_id))
        || new Set(data.accounts.map(row => row.account_id.toLowerCase())).size !== data.accounts.length
        || ['document_uploaded','user_messages'].some(key =>
          !matchesCounter(data, report.metrics.find(row => row.metric === key), omitted))) {
        throw new Error('Invalid account report')
      }
      return data
    },
    async download(snapshot, signal, accounts = false) {
      if (!uuid.test(snapshot)) throw new Error('Invalid snapshot')
      const path = accounts ? '/admin/metrics/accounts/export' : '/admin/metrics/export'
      const response = await call('GET', path + '?snapshot_id=' + snapshot, {raw:true, signal})
      if (!response.ok || !/^text\/csv\b/i.test(response.headers.get('content-type'))) {
        throw new Error('Invalid CSV response')
      }
      const file = await response.blob()
      signal?.throwIfAborted()
      return file
    },
  }
}

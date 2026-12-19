const scope = ['snapshot_id', 'workspace_id', 'release_id', 'classification', 'mode',
  'window_from', 'window_until', 'timezone', 'as_of', 'observed_from']
const keys = new Set(['total_registered', 'new_registered', 'active_accounts', 'rolling_30_day_mau',
  'document_uploaded', 'document_ready', 'syllabus_uploaded', 'syllabus_ready',
  'user_messages', 'assistant_messages', 'chat_users', 'daily_active_history'])
const uuid = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i

function instant(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT.+(Z|[+-]\d\d:\d\d)$/.test(value)
    || !Number.isFinite(Date.parse(value))) throw new Error('Invalid report time')
  return Date.parse(value)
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
  if (instant(first.window_from) > instant(first.window_until)
    || instant(first.window_until) > cutoff || instant(first.observed_from) > cutoff) {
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
    if ((from !== null || until !== null) && (instant(from) > instant(until) || instant(until) > cutoff)) {
      throw new Error('Invalid interval')
    }
    if (checked !== null) instant(checked)
    const unavailable = status === 'unavailable' || row.value === null
    return { ...row, value: unavailable ? null : row.value,
      coverage_status: unavailable ? 'unavailable' : status }
  })
  return { ...Object.fromEntries(scope.map(key => [key, first[key]])), metrics }
}

export function createAdminSource(call) {
  const pending = new Map()
  return {
    async read(signal, synthetic = false) {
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
      if (!uuid.test(report.snapshot_id) || !Number.isSafeInteger(page) || page < 1) throw new Error('Invalid page')
      const size = 25
      const { data } = await call('GET', '/admin/metrics/accounts?snapshot_id=' + report.snapshot_id
        + '&page=' + page + '&page_size=' + size, { signal })
      const expected = report.metrics.find(row => row.metric === 'total_registered')?.value
      const activity = report.metrics.find(row => row.metric === 'document_uploaded')
      if (scope.some(key => data[key] !== report[key]) || data.page !== page || data.page_size !== size
        || !Number.isSafeInteger(data.total) || data.total !== expected || !Array.isArray(data.accounts)
        || data.accounts.length !== Math.min(size, Math.max(0, expected - (page - 1) * size))
        || ['coverage_status','effective_from','effective_until','limitation'].some(k => data[k] !== activity[k])
        || new Set(data.accounts.map(row => row.account_id)).size !== data.accounts.length
        || data.accounts.some(row => !uuid.test(row.account_id)
          || [row.document_uploaded, row.user_messages].some(value => !count(value)
            || (value === null) !== (data.coverage_status === 'unavailable')))) {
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

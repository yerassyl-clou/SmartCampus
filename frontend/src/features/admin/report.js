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

export function normalizeReport(rows) {
  if (!Array.isArray(rows)) throw new Error('Invalid report')
  if (!rows.length) return null
  const first = rows[0]
  if (scope.some(key => typeof first[key] !== 'string' || !first[key].trim())
    || !uuid.test(first.snapshot_id) || !uuid.test(first.workspace_id)
    || first.timezone !== 'Asia/Almaty' || first.classification !== 'registered'
    || first.mode !== 'live') throw new Error('Invalid scope')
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
  let pendingKey
  return {
    async read(signal) {
      const key = pendingKey ??= crypto.randomUUID()
      const payload = await call('POST', '/admin/metrics', {
        idempotencyKey: key, body: {}, signal,
      })
      const report = normalizeReport(payload.data)
      if (key === pendingKey) pendingKey = undefined
      return report
    },
    async download(snapshot, signal) {
      if (!uuid.test(snapshot)) throw new Error('Invalid snapshot')
      const response = await call('GET', '/admin/metrics/export?snapshot_id=' + snapshot, {raw:true, signal})
      if (!response.ok || !/^text\/csv\b/i.test(response.headers.get('content-type'))) {
        throw new Error('Invalid CSV response')
      }
      const file = await response.blob()
      signal?.throwIfAborted()
      return file
    },
  }
}

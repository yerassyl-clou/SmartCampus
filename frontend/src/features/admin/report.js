// Internal view contract. The authorized adapter must select one workspace,
// release and snapshot and map effective bounds to from/until. Never infer
// registrations from denominators or syllabus counts from document_ready.
const keys = ['total_registered', 'new_registered', 'active_accounts', 'rolling_30_day_mau',
  'document_ready', 'syllabus_uploads', 'syllabus_ready']

function instant(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT.+(Z|[+-]\d\d:\d\d)$/.test(value)
    || !Number.isFinite(Date.parse(value))) throw new Error('Invalid report time')
  return Date.parse(value)
}

function metric(row) {
  const { value, coverage_status: coverage } = row
  if (!['complete', 'partial', 'unavailable', 'observed'].includes(coverage)
    || (value !== null && (!Number.isSafeInteger(value) || value < 0))) throw new Error('Invalid metric')
  return { value: coverage === 'unavailable' ? null : value, coverage }
}

export function normalizeReport(report) {
  if (report === null) return null
  const cutoff = instant(report.as_of)
  const metrics = []
  for (const key of keys) {
    if (!Object.hasOwn(report.metrics, key)) continue
    const row = report.metrics[key]
    const { from, until } = row
    if (from != null || until != null) {
      if (instant(from) > instant(until) || instant(until) > cutoff) throw new Error('Invalid interval')
    }
    metrics.push({ key, ...metric(row), from, until })
  }
  // Optional daily DAU observations supplied by the adapter, never snapshot totals.
  const history = (report.history ?? []).flatMap(point => {
    if (!/^\d{4}-\d\d-\d\d$/.test(point?.date)) return []
    const day = Date.parse(point.date + 'T00:00:00Z')
    if (!Number.isFinite(day) || new Date(day).toISOString().slice(0,10) !== point.date
      || point.date > almatyDay(cutoff)) return []
    const count = metric(point)
    return count.value === null ? [] : [{ date: point.date, ...count }]
  }).sort((a,b) => a.date.localeCompare(b.date))
  if (new Set(history.map(p => p.date)).size !== history.length) throw new Error('Duplicate day')
  return { asOf: report.as_of, metrics, history }
}

const almatyDay = time => new Intl.DateTimeFormat('sv-SE', { timeZone:'Asia/Almaty' }).format(time)

// DATA_OPS_V2 v2.7.0 @ 5b96728, final_18_sql_reference.normal and
// record_workspace_registration_count.arguments (synthetic coverage).
export function localReportSource(config) {
  if (!import.meta.env.DEV || config?.key !== 'sb_publishable_browser_test_fixture'
    || !['localhost','127.0.0.1'].includes(location.hostname)
    || config.authOrigin !== location.origin || (config.apiOrigin && config.apiOrigin !== location.origin)
    || new URLSearchParams(location.search).get('analytics') !== 'synthetic') return null
  return {
    synthetic: true,
    async read(signal) {
      const response = await fetch('/src/features/admin/synthetic.json', { signal, cache:'no-store' })
      if (!response.ok) throw response
      return response.json()
    },
  }
}

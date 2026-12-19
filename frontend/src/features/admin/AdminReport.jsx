import React, { useEffect, useRef, useState } from 'react'
import { Action, Card } from '../../app/components.jsx'
import { reportLabel } from './labels.js'
import './report.css'

function Export({ source, id, label }) {
  const [state, setState] = useState('idle')
  const pending = useRef(null)
  useEffect(() => () => pending.current?.abort(), [])
  async function download() {
    const controller = new AbortController()
    pending.current = controller
    setState('loading')
    try {
      const file = await source.download(id, controller.signal)
      controller.signal.throwIfAborted()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(file)
      link.download = 'metrics-' + id + '.csv'
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
      setState('idle')
    } catch (error) {
      if (!controller.signal.aborted) setState([401,403].includes(error.status) ? 'denied' : 'reportNoCsv')
    }
  }
  return <>
    <Action primary disabled={state === 'loading'} onClick={download}>
      {label(state === 'loading' ? 'loading' : 'download')}
    </Action>
    {['denied','reportNoCsv'].includes(state) && <span role="alert">{label(state)}</span>}
  </>
}

function Snapshot({ report, label, locale }) {
  const format = new Intl.DateTimeFormat(locale, {
    timeZone:report.timezone, dateStyle:'medium', timeStyle:'medium', hourCycle:'h23',
  })
  const time = value => <time dateTime={value}>{format.format(new Date(value))}</time>
  const interval = (from, until) => <>{time(from)}{from !== until && <> – {time(until)}</>}</>
  return <>
    <p>{label('reportCutoff')} · {time(report.as_of)} · {report.timezone}</p>
    <dl className="report-scope">
      {['workspace_id','release_id','classification','mode','snapshot_id'].map(key =>
        <div key={key}><dt>{label(key)}</dt><dd>{report[key]}</dd></div>)}
      <div><dt>{label('window')}</dt><dd>{interval(report.window_from,report.window_until)}</dd></div>
      <div><dt>{label('observed_from')}</dt><dd>{time(report.observed_from)}</dd></div>
    </dl>
    <dl className="report-metrics">
      {report.metrics.map(row => <div key={row.metric}>
        <dt>{label(row.metric)}</dt>
        <dd>
          {row.value === null ? <span>{label('unavailable')}</span> : <>
            <strong>{row.value.toLocaleString(locale)}</strong>
            {row.denominator !== null && <small>{label('denominator')} · {row.denominator.toLocaleString(locale)}</small>}
            <small>{label('coverage')} · {label(row.coverage_status)}
              {row.coverage_percent !== null && ' · ' + row.coverage_percent.toLocaleString(locale) + '%'}
              {row.coverage_as_of && <> · {time(row.coverage_as_of)}</>}
            </small>
          </>}
          {row.effective_from && <small>{interval(row.effective_from,row.effective_until)}</small>}
          <small>{label('source')} · {row.source_version || label('unavailable')}</small>
          {row.limitation && <small className="sc-warm">{label('limitation')} · {row.limitation}</small>}
        </dd>
      </div>)}
    </dl>
  </>
}

export function AdminReport({ source, t, locale, signOut }) {
  const label = reportLabel(locale, t)
  const [attempt, refresh] = useState(0)
  const [result, setResult] = useState({ state:'loading' })
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    async function load() {
      setResult({ state:'loading' })
      try {
        const report = await source.read(signal)
        if (!signal.aborted) setResult(report ? { report, source } : { state:'reportEmpty' })
      } catch (error) {
        if (!signal.aborted) setResult({ state:[401,403].includes(error?.status) ? 'denied' : 'reportError' })
      }
    }
    load()
    return () => controller.abort()
  }, [source, attempt])

  const report = result.source === source && result.report
  return <Card className="admin-report">
    <div className="sc-heading">
      <h1>{t('admin')}</h1>
      <div className="sc-actions">
        {report && <Export key={report.snapshot_id} source={source} id={report.snapshot_id} label={label}/>}
        <Action disabled={result.state === 'loading'} onClick={() => refresh(n => n+1)}>
          {t(result.state === 'reportError' ? 'retry' : 'refresh')}
        </Action>
        <Action onClick={signOut}>{t('logout')}</Action>
      </div>
    </div>
    {report ? <Snapshot {...{ report, label, locale }} /> :
      <p role={result.state === 'reportError' ? 'alert' : 'status'}>{t(result.state || 'loading')}</p>}
  </Card>
}

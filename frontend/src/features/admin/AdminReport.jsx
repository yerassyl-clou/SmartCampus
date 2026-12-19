import React, { useEffect, useState } from 'react'
import { Action, Card } from '../../app/components.jsx'
import { normalizeReport } from './report.js'
import './report.css'

function Snapshot({ report, t, locale }) {
  const { asOf, metrics, history } = report
  const format = new Intl.DateTimeFormat(locale, {
    timeZone:'Asia/Almaty', dateStyle:'medium', timeStyle:'medium', hourCycle:'h23',
  })
  const time = value => format.format(new Date(value))
  const peak = history.reduce((max, p) => Math.max(max, p.value), 1)
  return <>
    <p className="sc-muted">{t('reportCutoff')} · <time dateTime={asOf}>{time(asOf)}</time> · Asia/Almaty</p>
    {!metrics.length && !history.length && <p role="status">{t('reportEmpty')}</p>}
    <dl className="report-metrics">
      {metrics.map(({key, value, coverage, from, until}) =>
        <div key={key}>
          <dt>{t(key)}</dt>
          <dd>
            {value === null ? <span>{t('unavailable')}</span> : <strong>{value.toLocaleString(locale)}</strong>}
            {coverage === 'partial' && <b className="sc-warm">{t('reportPartial')}</b>}
            {from && until && from !== until && <small>{time(from)} – {time(until)}</small>}
          </dd>
        </div>)}
    </dl>
    <h2>{t('reportTrend')}</h2>
    {!history.length ? <p className="sc-muted">{t('reportNoHistory')}</p> :
      <ol className="report-bars">
        {history.map(({date,value,coverage}) => <li key={date}>
          <time dateTime={date}>{date}</time>
          <span aria-hidden="true" style={{width: value / peak * 100 + '%'}} />
          <b>{value.toLocaleString(locale)}</b>
          {coverage === 'partial' && <small>{t('reportPartial')}</small>}
        </li>)}
      </ol>}
  </>
}

export function AdminReport({ source, t, locale, signOut }) {
  const [attempt, refresh] = useState(0)
  const [result, setResult] = useState({ state:'loading' })
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    async function load() {
      setResult({ state:'loading' })
      try {
        const report = normalizeReport(await source.read(signal))
        if (!signal.aborted) setResult(report ? { report } : { state:'reportEmpty' })
      } catch (error) {
        if (!signal.aborted) setResult({ state:[401,403].includes(error?.status) ? 'denied' : 'reportError' })
      }
    }
    load()
    return () => controller.abort()
  }, [source, attempt])

  return <Card className="admin-report">
    <div className="sc-heading">
      <h1>{t('admin')}</h1>
      <div className="sc-actions">
        {source.synthetic && <span className="sc-tag">{t('reportSynthetic')}</span>}
        <Action disabled={result.state === 'loading'} onClick={() => refresh(n => n+1)}>
          {t(result.state === 'reportError' ? 'retry' : 'refresh')}
        </Action>
        <Action onClick={signOut}>{t('logout')}</Action>
      </div>
    </div>
    {result.report ? <Snapshot report={result.report} t={t} locale={locale} /> :
      <p role={result.state === 'reportError' ? 'alert' : 'status'}>{t(result.state)}</p>}
    <footer className="sc-muted">{t('reportNoCsv')}</footer>
  </Card>
}

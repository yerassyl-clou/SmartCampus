import React, { useEffect, useRef, useState } from 'react'
import { Action, Card, Loading } from '../../app/components.jsx'
import { reportLabel } from './labels.js'
import './report.css'

function Export({ source, id, label, accounts = false }) {
  const [state, setState] = useState('idle')
  const pending = useRef(null)
  useEffect(() => () => pending.current?.abort(), [])
  async function download() {
    if (state === 'loading') return
    const controller = new AbortController()
    pending.current = controller
    setState('loading')
    try {
      const file = await source.download(id, controller.signal, accounts)
      controller.signal.throwIfAborted()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(file)
      link.download = (accounts ? 'accounts-' : 'metrics-') + id + '.csv'
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
      setState('idle')
    } catch (error) {
      if (!controller.signal.aborted) setState([401,403].includes(error.status) ? 'denied' : 'reportNoCsv')
    }
  }
  return <>
    <Action primary disabled={state === 'loading'} onClick={download}>
      {label(state === 'loading' ? 'loading' : accounts ? 'accountCsv' : 'download')}
    </Action>
    {['denied','reportNoCsv'].includes(state) && <span role="alert">{label(state)}</span>}
  </>
}

function Snapshot({ report, label, locale, source }) {
  const format = new Intl.DateTimeFormat(locale, {
    timeZone:report.timezone, dateStyle:'medium', timeStyle:'medium', hourCycle:'h23',
  })
  const time = value => <time dateTime={value}>{format.format(new Date(value))}</time>
  const interval = (from, until) => <>{time(from)}{from !== until && <> – {time(until)}</>}</>
  return <>
    {report.mode === 'test' && <strong className="sc-warm">{label('reportSynthetic')}</strong>}
    <p className="sc-muted">{label('reportCutoff')} {time(report.as_of)} ({report.timezone})</p>
    <p>{label('cohortNote')}</p>
    <dl className="report-metrics">
      {report.metrics.map(row=><div key={row.metric}>
        <dt>{label(row.metric)}</dt>
        <dd>
          {row.value === null ? <span className="sc-warm">{label('unavailable')}</span>
            : <strong>{row.value.toLocaleString(locale)}</strong>}
          {row.coverage_status==='partial' && <small className="sc-warm">{label('reportPartial')}</small>}
        </dd>
      </div>)}
    </dl>
    <Accounts key={report.snapshot_id} {...{ report, source, label }} />
    <details>
      <summary>{label('reportScope')}</summary>
    <dl className="report-scope">
      {['workspace_id','release_id','classification','mode','snapshot_id'].map(key =>
        <div key={key}><dt>{label(key)}</dt><dd>{report[key]}</dd></div>)}
      <div><dt>{label('window')}</dt><dd>{interval(report.window_from,report.window_until)}</dd></div>
      <div><dt>{label('observed_from')}</dt><dd>{time(report.observed_from)}</dd></div>
    </dl>
    </details>
    <details>
      <summary>{label('reportDetails')}</summary>
      <dl className="report-data">
        {report.metrics.map(row => <div key={row.metric}>
          <dt>{label(row.metric)}</dt>
          <dd>
            <span>{label('coverage')} ({label(row.coverage_status)})
              {row.coverage_percent !== null && ' ' + row.coverage_percent.toLocaleString(locale) + '%'}
              {row.coverage_as_of && <> {time(row.coverage_as_of)}</>}
            </span>
            {row.denominator !== null && <span>{label('denominator')} {row.denominator.toLocaleString(locale)}</span>}
            {row.effective_from && <span>{interval(row.effective_from,row.effective_until)}</span>}
            <span>{label('source')} {row.source_version || label('unavailable')}</span>
            {row.limitation && <span className="sc-warm">{label('limitation')} — {label(row.limitation)}</span>}
          </dd>
        </div>)}
      </dl>
    </details>
  </>
}

function Accounts({ report, source, label }) {
  const [revision, reload] = useState(0)
  const [page, setPage] = useState(1)
  const [result, setResult] = useState({})
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    source.accounts(report, page, signal).then(data => {
      if (signal.aborted) return
      const lastPage = Math.max(1, Math.ceil(data.total / data.page_size))
      if (page > lastPage) setPage(lastPage)
      else setResult({ page, data })
    }).catch(error => {
      if (!signal.aborted) setResult({ page, error:[401,403].includes(error.status) ? 'denied' : 'reportError' })
    })
    return () => controller.abort()
  }, [source, report, page, revision])
  const { data, error } = result.page === page ? result : {}
  const value = n => n === null ? label('unavailable') : n
  return <section className="report-accounts" aria-busy={!data && !error}>
    <div className="sc-heading">
      <h2>{label('accounts')}</h2>
      <div className="sc-actions">
        <Action disabled={!data && !error} onClick={() => { setResult({}); reload(n => n + 1) }}>
          {label(error ? 'retry' : 'refreshNames')}
        </Action>
        {data ? <Export accounts source={source} id={report.snapshot_id} label={label}/>
          : !error && <Action primary disabled>{label('accountCsv')}</Action>}
      </div>
    </div>
    {!!data?.omitted_accounts && <p>{label('omittedAccounts')}</p>}
    {!data ? <p role={error ? 'alert' : 'status'}>{label(error || 'loading')}</p> :
      data.total === 0 ? <p>{label('noAccounts')}</p> : <>
        <p>{label('coverage')} · {label(data.coverage_status)}
          {data.limitation && ' · ' + label(data.limitation)}</p>
        <table>
          <thead><tr>{['accountName','files','messages'].map(key =>
            <th scope="col" key={key}>{label(key)}</th>)}</tr></thead>
          <tbody>{data.accounts.map(row => <tr key={row.account_id}>
            <th scope="row">
              <bdi>{row.default_name ? label('student') : row.display_name || label('missingAccount')}</bdi>
              <code>{row.account_id.slice(0,8)}</code>
            </th>
            <td>{value(row.document_uploaded)}</td><td>{value(row.user_messages)}</td>
          </tr>)}</tbody>
        </table>
        <p className="sc-muted">{label('nameTiming')}</p>
        {data.total > data.page_size && <div className="sc-actions">
          <Action disabled={page === 1} onClick={() => setPage(page - 1)}>{label('previousPage')}</Action>
          <span aria-live="polite">{page} / {Math.ceil(data.total / data.page_size)}</span>
          <Action disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>{label('nextPage')}</Action>
        </div>}
      </>}
  </section>
}

export function AdminReport({ source, t, locale }) {
  const label = reportLabel(locale, t)
  // Only the opaque snapshot reference survives reload/session revalidation.
  // The server rechecks access and returns current names on every page request.
  const [synthetic, setSynthetic] = useState(() => history.state?.scReport?.synthetic === true)
  const [attempt, refresh] = useState(0)
  const [result, setResult] = useState({ state:'loading' })
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    async function load() {
      setResult({ state:'loading' })
      try {
        const previous = history.state?.scReport
        const id = previous?.synthetic === synthetic ? previous.id : undefined
        const report = await source.read(signal, synthetic, id)
        if (report && !signal.aborted && !id) {
          history.replaceState({...history.state, scReport:{id:report.snapshot_id, synthetic}}, '')
        }
        if (!signal.aborted) setResult(report ? { report, source, synthetic } : { state:'reportEmpty' })
      } catch (error) {
        if (!signal.aborted) setResult({ state:[401,403].includes(error?.status) ? 'denied' : synthetic && error?.status === 404 ? 'noRun' : 'reportError' })
      }
    }
    load()
    return () => controller.abort()
  }, [source, attempt, synthetic])

  const report = result.source === source && synthetic === result.synthetic && result.report
  return <Card className="admin-report">
    <div className="sc-heading">
      <h1>{t('admin')}</h1>
      <div className="sc-actions">
        <Action onClick={() => setSynthetic(!synthetic)}>{label(synthetic ? 'realReport' : 'syntheticRun')}</Action>
        {report ? <Export key={report.snapshot_id} source={source} id={report.snapshot_id} label={label}/>
          : result.state==='loading' && <Action primary disabled>{label('download')}</Action>}
        {result.state === 'reportError' &&
          <Action onClick={() => refresh(n => n+1)}>{label('retry')}</Action>}
        {(result.state !== 'reportError' || history.state?.scReport?.synthetic === synthetic) &&
          <Action disabled={result.state === 'loading'} onClick={() => {
            history.replaceState({...history.state, scReport:null}, '')
            refresh(n => n+1)
          }}>{label('newSnapshot')}</Action>}
      </div>
    </div>
    {report ? <>
      <Snapshot {...{ report, label, locale, source }} />
    </> : result.state === 'loading' ? <Loading>{label('loading')}</Loading> :
      <p role={result.state === 'reportError' ? 'alert' : 'status'}>{label(result.state || 'loading')}</p>}
  </Card>
}

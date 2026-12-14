import React, { useEffect, useState } from 'react'
import { Action, Card } from '../../app/components.jsx'
import { requireWorkspaceUuid } from '../auth/verifiedWorkspace.js'
import { formatDemoDate } from '../demo/syntheticReplay.js'

function rows(response, parse) {
  if (!Array.isArray(response.data?.items) || response.data.next_cursor !== null) {
    throw new Error('Invalid fixture document page')
  }
  return response.data.items.map(parse)
}

function excerpt(row) {
  if (typeof row?.quote !== 'string' || !row.quote.trim() ||
      typeof row.page_or_section !== 'string' || !row.page_or_section.trim()) {
    throw new Error('Invalid source excerpt')
  }
  return {
    document_id: requireWorkspaceUuid(row.document_id), chunk_id: requireWorkspaceUuid(row.chunk_id),
    page_or_section: row.page_or_section, quote: row.quote,
  }
}

function parseCandidate(row, courseId, documentIds) {
  if (row?.course_id !== courseId || typeof row.literal !== 'string' ||
      typeof row.title !== 'string' || (row.date !== null &&
        (typeof row.date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(row.date)))) {
    throw new Error('Invalid deadline candidate')
  }
  const source = excerpt(row.source)
  if (!documentIds.has(source.document_id)) throw new Error('Unknown candidate document')
  return { ...row, id: requireWorkspaceUuid(row.id), source }
}

export default function ServiceCourseDocuments({
  client, courseId, locale, t, denied, perform, openSource, openMutation, updateDeadline, pending,
}) {
  const [snapshot, setSnapshot] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const [problem, setProblem] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setProblem('')
    async function load() {
      const [docsPage, candidatesPage] = await Promise.all([
        client.listDocuments(courseId, { signal }), client.listCandidates(courseId, { signal }),
      ])
      const documents = rows(docsPage, row => requireWorkspaceUuid(row?.id))
      const documentIds = new Set(documents)
      const candidates = rows(candidatesPage, row => parseCandidate(row, courseId, documentIds))
      if (!signal.aborted) setSnapshot({ documents, candidates })
    }
    load().catch(error => {
      if (!signal.aborted && !denied(error)) setProblem('serviceDocumentsError')
    })
    return () => controller.abort()
  }, [client, courseId, attempt, denied])

  async function showSource(event, documentId, original) {
    const trigger = event.currentTarget
    setProblem('')
    await perform(async signal => {
      const { data } = await client.getDocumentSource(documentId, { signal })
      const source = excerpt(data)
      if (source.document_id !== documentId ||
          (original && !Object.keys(original).every(key => original[key] === source[key]))) {
        throw new Error('Source mismatch')
      }
      signal.throwIfAborted()
      openSource(trigger, { locator: source.page_or_section, excerpt: source.quote })
    }, () => setProblem('sourceGone'))
  }

  function decide(event, row, confirm) {
    const action = confirm ? 'confirm' : 'reject'
    openMutation(event, action + ':' + row.id, {
      title: t(action), text: row.title, action: t(action),
    }, () => null, (_, options) => confirm ? client.confirmCandidate(row.id, options)
      : client.rejectCandidate(row.id, options), data => {
      if (confirm) updateDeadline(data)
      else if (data?.status !== 'rejected') throw new Error('Invalid decision')
      setSnapshot(previous => ({ ...previous, candidates: previous.candidates.filter(item => item.id !== row.id) }))
    }, 'serviceSaveError', confirm ? 'saved' : 'rejected')
  }

  return <Card className="sc-work-pane" id="documents">
    <h2>{t('documents')}</h2>
    <p className="sc-muted">{t('serviceUploadHeld')}</p>
    {problem && <p role="alert" className="sc-error">{t(problem)}</p>}
    {!snapshot && !problem && <p role="status">{t('loading')}</p>}
    {!snapshot && problem && <Action onClick={() => setAttempt(value => value + 1)}>{t('retry')}</Action>}
    {snapshot && <>
      {snapshot.documents.length === 0 && <p>{t('emptyDocs')}</p>}
      <ul className="sc-work-list">
        {snapshot.documents.map((id, index) => <li key={id}>
          <strong>{t('serviceDocument')} {index + 1}</strong>
          <Action disabled={pending} onClick={event => showSource(event, id)}>{t('source')}</Action>
        </li>)}
      </ul>
      {snapshot.candidates.length > 0 && <section className="sc-work-result">
        <h3>{t('suggestions')}</h3>
        <ul className="sc-work-list">
          {snapshot.candidates.map(row => <li key={row.id}>
            <strong>{row.title}</strong>
            <p className="sc-muted">
              {row.date ? <time dateTime={row.date}>{formatDemoDate(row.date, locale)}</time>
                : t('relative')}
            </p>
            <div className="sc-actions">
              <Action disabled={pending} onClick={event => showSource(event, row.source.document_id, row.source)}>
                {t('source')}
              </Action>
              <Action disabled={pending || !row.date} onClick={event => decide(event, row, true)}>
                {t('confirm')}
              </Action>
              <Action disabled={pending} onClick={event => decide(event, row, false)}>{t('reject')}</Action>
            </div>
          </li>)}
        </ul>
      </section>}
    </>}
  </Card>
}

import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import ServiceUpload, {documentTranslator} from './ServiceUpload.jsx'
import { Action, Card, Loading } from '../../app/components.jsx'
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
  active, client, courseId, locale, t:translate, accessToken, consentGranted, denied, perform, openSource, openMutation, updateDeadline, documentRemoved, pending, onCount,
}) {
  const t = documentTranslator(locale, translate)
  const [snapshot, setSnapshot] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const [problem, setProblem] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setProblem('')
    let timer
    let interval = 1600
    function failed(error) {
      if (!signal.aborted && !denied(error)) setProblem('serviceDocumentsError')
    }
    async function load() {
      // Poll only the read endpoint. A reload must never replay an upload
      // or start another recognition task.
      const docsPage = await client.listDocuments(courseId, { signal })
      const documents = rows(docsPage, row => {
        if (!row?.title?.trim() || !Number.isSafeInteger(row.version) || row.version < 1 ||
            !['reserved','processing','ready','failed','uploading','uploaded'].includes(row.status)) {
          throw new Error('Invalid document')
        }
        return {id:requireWorkspaceUuid(row.id),title:row.title,status:row.status}
      })
      if (signal.aborted) return
      onCount?.(documents.length)
      if (documents.some(row => row.status === 'processing')) {
        setSnapshot(previous => ({ documents, candidates: previous?.candidates ?? [] }))
        timer = setTimeout(() => load().catch(failed), interval)
        interval = Math.min(interval + 600, 4500)
        return
      }
      const candidatesPage = await client.listCandidates(courseId, { signal })
      const documentIds = new Set(documents.map(row => row.id))
      const candidates = rows(candidatesPage, row => parseCandidate(row, courseId, documentIds))
      if (!signal.aborted) setSnapshot({ documents, candidates })
    }
    load().catch(failed)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [client, courseId, attempt, denied, onCount])

  // Leave uploads and polling mounted, but cancel a reader opened from a pane we left.
  const reader = useRef(null)
  useLayoutEffect(() => {
    if (!active) return
    const view = new AbortController()
    reader.current = view
    return () => view.abort()
  }, [active])

  async function showSource(event, documentId, original) {
    const view = reader.current
    if (!view || view.signal.aborted) return
    const trigger = event.currentTarget
    setProblem('')
    await perform(async scope => {
      const signal = AbortSignal.any([scope, view.signal])
      const { data } = await client.getDocumentSource(documentId, { signal, chunkId:original?.chunk_id })
      const source = excerpt(data)
      if (source.document_id !== documentId ||
          (original && !Object.keys(original).every(key => original[key] === source[key]))) {
        throw new Error('Source mismatch')
      }
      signal.throwIfAborted()
      openSource(trigger, { locator: source.page_or_section, excerpt: source.quote })
    }, () => { if (!view.signal.aborted) setProblem('sourceGone') })
  }

  function remove(event,row) {
    openMutation(event, 'delete-document:' + row.id, {
      title:t('deleteDoc'), text:row.title + ' · ' + t('confirmServiceDoc'), action:t('deleteDoc'),
    }, () => null, (_, options) => client.deleteDocument(row.id,options), data => {
      if (data?.status !== 'deleted') throw new Error('Invalid delete receipt')
      // The server may also remove derived deadlines and redact chat history.
      documentRemoved()
    }, 'serviceSaveError', 'removed')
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
    {accessToken && consentGranted
      ? <ServiceUpload {...{client,courseId,accessToken,t,perform,pending}}
        refresh={()=>{setSnapshot(null); setAttempt(n=>n+1)}}/>
      : <a href={location.pathname}>{t('reloadNotice')}</a>}
    {problem && <p role="alert" className="sc-error">{t(problem)}</p>}
    {!snapshot && !problem && <Loading>{t('loading')}</Loading>}
    {problem === 'serviceDocumentsError' && <Action onClick={() => setAttempt(value => value + 1)}>{t('retry')}</Action>}
    {snapshot && <>
      {snapshot.documents.length === 0 && <p>{t('emptyDocs')}</p>}
      <ul className="sc-work-list">
        {snapshot.documents.map(row => <li key={row.id}>
          <strong dir="auto">{row.title}</strong>
          <span key={row.status} className="sc-document-state" role="status">{t(['uploaded','uploading'].includes(row.status)?'processing':row.status)}</span>
          <div className="sc-actions">
            {row.status === 'ready' && <>
              <Action disabled={pending} onClick={event => showSource(event, row.id)}>{t('source')}</Action>
            </>}
            <Action className="sc-danger" disabled={pending} onClick={event=>remove(event,row)}>{t('deleteDoc')}</Action>
          </div>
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

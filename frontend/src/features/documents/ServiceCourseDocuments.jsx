import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import {useUploadDraft} from './UploadDraft.jsx'
import {Glyph} from '../../app/Glyph.jsx'
import { Action, Card, Loading, MoreActions } from '../../app/components.jsx'
import { requireWorkspaceUuid } from '../auth/verifiedWorkspace.js'
import { formatDemoDate } from '../demo/syntheticReplay.js'
import { isCalendarDate } from '../../lib/deadlines.js'
import PartialOcrLookup,{partialLookupLabel} from './PartialOcrLookup.jsx'
import {partialCoverage,validPartialReceipt} from './partialOcrContract.js'

async function pages(read, parse, signal) {
  const seen = new Set()
  const items = new Map()
  let cursor
  do {
    const {data} = await read({cursor, signal})
    signal.throwIfAborted()
    cursor = data?.next_cursor
    if (!Array.isArray(data?.items) || (cursor !== null &&
        (!cursor || typeof cursor !== 'string' || seen.has(cursor)))) throw new Error('Invalid document page')
    seen.add(cursor)
    for (const item of data.items) {
      const row = parse(item)
      items.set(row.id,row)
    }
  } while (cursor !== null)
  return [...items.values()]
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
  if (row?.course_id !== courseId || typeof row.literal !== 'string' || !row.literal.trim() ||
      typeof row.title !== 'string' || (row.date !== null &&
        !isCalendarDate(row.date))) {
    throw new Error('Invalid deadline candidate')
  }
  const source = excerpt(row.source)
  if (!documentIds.has(source.document_id)) throw new Error('Unknown candidate document')
  // The server-supplied literal must appear verbatim in the same source.
  // Do not normalize whitespace: the literal may span exact line breaks.
  if (!source.quote.includes(row.literal)) throw new Error('Candidate source mismatch')
  return { ...row, id: requireWorkspaceUuid(row.id), source }
}

function PartialDocumentExcerpts({client,row,t,denied,onSelected}) {
  const [open,setOpen] = useState(false)
  const [offset,setOffset] = useState(0)
  const [request,setRequest] = useState(null)
  const coverage = row.partial_ocr
  useEffect(() => {
    if (!open) return
    const controller = new AbortController(), {signal} = controller
    client.getPartialDocumentSource(row.id,{offset,signal}).then(({data}) => {
      signal.throwIfAborted()
      const proof = partialCoverage(data)
      const missing = new Set(coverage.missing_pages)
      if (data.id!==row.id || proof.page_count!==coverage.page_count ||
          proof.missing_pages.join(',')!==coverage.missing_pages.join(',') ||
          !Array.isArray(data.items) || !data.items.length || data.items.length>12 ||
          (data.next_offset!==null && (data.next_offset!==offset+12 || data.next_offset>499 || data.items.length!==12))) {
        throw new Error('Invalid partial OCR receipt')
      }
      let previousPage = 0
      for (const item of data.items) {
        const page = Number(/^page:([1-9][0-9]{0,2})(?:,row:[1-9][0-9]{0,5})?$/.exec(item?.locator)?.[1])
        if (!Number.isSafeInteger(page) || page < previousPage || page > coverage.page_count || missing.has(page) ||
            typeof item.excerpt!=='string' || !item.excerpt.trim() || [...item.excerpt].length>1200) {
          throw new Error('Invalid partial OCR excerpt')
        }
        previousPage=page
      }
      setRequest({offset,coverage,data})
    }).catch(error => {
      if (!signal.aborted && !denied(error)) setRequest({offset,coverage,error:true})
    })
    return () => controller.abort()
  }, [client,open,row.id,offset,coverage,denied])
  const current = request?.offset===offset && request?.coverage===coverage ? request : null
  return <details className="sc-partial-excerpts" onToggle={event=>{
    setOpen(event.currentTarget.open)
    if(event.currentTarget.open)onSelected?.()
    if (!event.currentTarget.open) setRequest(null)
  }}>
    <summary>{t('partialOcrExcerpts')}</summary>
    {open && (!current ? <Loading>{t('loading')}</Loading> : current.error
      ? <p role="status">{t('sourceGone')}</p>
      : <>
        {current.data.items.map((item,index) => <figure key={offset+index}>
          <figcaption>{t('partialOcrPage')} {item.locator.match(/^page:([0-9]+)/)[1]}</figcaption>
          <blockquote dir="auto">{item.excerpt}</blockquote>
        </figure>)}
        <div className="sc-actions">
          {!!offset && <Action onClick={()=>setOffset(offset-12)}>{t('partialOcrPrevious')}</Action>}
          {current.data.next_offset!==null && <Action onClick={()=>setOffset(current.data.next_offset)}>{t('partialOcrNext')}</Action>}
        </div>
      </>)}
  </details>
}

// Candidates scan document chunks on the server. They are not used by the
// chat readiness check. Mount this reader only while Materials is open.
function CandidateSuggestions({client, courseId, documents, decided, locale, t, denied, pending, showSource, decide}) {
  const [attempt,setAttempt] = useState(0)
  const [result,setResult] = useState(null)
  useEffect(()=>{
    const controller = new AbortController()
    const {signal} = controller
    const documentIds = new Set(documents.map(row=>row.id))
    pages(options=>client.listCandidates(courseId,options),
      row=>parseCandidate(row,courseId,documentIds),signal).then(items=>{
        if (!signal.aborted) setResult({documents,attempt,items})
      }).catch(error=>{
        if (!signal.aborted && !denied(error)) setResult({documents,attempt,error:true})
      })
    return ()=>controller.abort()
  },[client,courseId,documents,attempt,denied])
  const current = result?.documents===documents && result.attempt===attempt ? result : null
  if (!current) return <Loading>{t('loading')}</Loading>
  if (current.error) return <div>
    <p role="alert" className="sc-error">{t('serviceCandidatesError')}</p>
    <Action onClick={()=>setAttempt(value=>value+1)}>{t('retry')}</Action>
  </div>
  // Only durable confirm/reject receipts remove a candidate. A read started
  // before the receipt cannot put the decided candidate back on screen.
  const items = current.items.filter(row=>!decided.has(row.id))
  return items.length > 0 && <section className="sc-work-result">
  <h3>{t('suggestions')}</h3>
  <p className="sc-muted">{t('candidateDateOnly')}</p>
  <ul className="sc-work-list">
    {items.map(row => <li key={row.id}>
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
</section>
}

export default function ServiceCourseDocuments({
  active, client, courseId, locale, t, upload, ask, hasHistory, revision, denied, perform, openSource, openMutation, updateDeadline, documentRemoved, documentDeclared, pending, onMaterials, partialOwner, partialThread,
}) {
  const draft = useUploadDraft()
  const [snapshot, setSnapshot] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const [problem, setProblem] = useState('')
  const [decided,setDecided] = useState(()=>new Set())
  const generation = revision + ':' + attempt
  // Reupload/added/deleted inventory creates a new explicit selection.
  // Status polls of the same unrelated IDs do not discard a valid lookup.
  const inventoryKey=snapshot?.documents.map(row=>row.id).sort().join(',')
  const [partialSelection,setPartialSelection]=useState(null)
  const [invalidPartial,setInvalidPartial]=useState(()=>new Map())
  const partialOpener=useRef(null),materialsHeading=useRef(null),citationRefresh=useRef(null)
  const pt=key=>partialLookupLabel(locale,key)
  function partialSource(row){
    if(row?.status!=='failed'||!/\.pdf$/i.test(row.title)||!validPartialReceipt(row.partial_ocr?.receipt))return null
    let owner,course
    try{owner=requireWorkspaceUuid(partialOwner);course=requireWorkspaceUuid(courseId)}catch{return null}
    const coverage=row.partial_ocr
    const sourceKey=JSON.stringify([owner,course,row.id,row.version,row.title,coverage.receipt,coverage.page_count,coverage.missing_pages])
    return {id:row.id,title:row.title,...coverage,sourceKey}
  }
  function partialScope(row){
    if(!active||pending||problem||snapshot?.generation!==generation)return null
    const source=partialSource(row);if(!source)return null
    let thread
    try{thread=partialThread===null?null:requireWorkspaceUuid(partialThread)}catch{return null}
    return {...source,viewKey:JSON.stringify([source.sourceKey,thread,generation,inventoryKey])}
  }
  const selectedPartial=partialSelection&&snapshot?.documents.map(partialScope).find(scope=>scope?.viewKey===partialSelection.viewKey)
  useLayoutEffect(()=>{if(partialSelection&&!selectedPartial)setPartialSelection(null)},[partialSelection,selectedPartial])
  function closePartial(restore=false){
    const old=partialOpener.current
    setPartialSelection(null);partialOpener.current=null
    if(restore)requestAnimationFrame(()=>{
      const refresh=old&&document.getElementById('sc-partial-refresh-'+old.id)
      const launch=old&&document.getElementById('sc-partial-launch-'+old.id)
      const target=old?.element?.isConnected&&!old.element.disabled?old.element:launch||refresh||materialsHeading.current
      if(target?.isConnected&&target.getClientRects().length)target.focus()
    })
  }
  function launchPartial(event,scope){
    if(!scope||invalidPartial.has(scope.sourceKey))return
    partialOpener.current={element:event.currentTarget,id:scope.id}
    setPartialSelection(scope)
  }
  function refreshPartial(scope){
    // A selector revision can invalidate a citation while the retained PDF
    // receipt itself is still current. Only an explicit successful fresh
    // inventory read can authorize another *new* lookup in that case.
    citationRefresh.current=scope&&invalidPartial.get(scope.sourceKey)==='citation_unavailable'
      ?{key:scope.sourceKey,generation:revision+':'+(attempt+1)}:null
    closePartial(false);setAttempt(value=>value+1)
    requestAnimationFrame(()=>{if(materialsHeading.current?.getClientRects().length)materialsHeading.current.focus()})
  }

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setProblem('')
    let timer
    let interval = 1600
    let remaining = 60
    let loaded = false
    function failed(error) {
      if (!signal.aborted && !denied(error)) {
        if (!loaded) onMaterials({error:true})
        setProblem('serviceDocumentsError')
      }
    }
    async function load() {
      // Poll only the read endpoint. A reload must never replay an upload
      // or start another recognition task.
      loaded = false
      const documents = await pages(options=>client.listDocuments(courseId,options), row => {
        if (!row?.title?.trim() || !Number.isSafeInteger(row.version) || row.version < 1 ||
            !['reserved','processing','ready','failed','uploading','uploaded'].includes(row.status)) {
          throw new Error('Invalid document')
        }
        if (row.is_syllabus!==undefined && row.is_syllabus!==null && typeof row.is_syllabus!=='boolean') throw new Error('Invalid document declaration')
        return {id:requireWorkspaceUuid(row.id),title:row.title,status:row.status,version:row.version,
          is_syllabus:row.is_syllabus===null ? false : row.is_syllabus,
          partial_ocr: row.status==='failed' && row.partial_ocr!==undefined ? partialCoverage(row.partial_ocr) : null}
      }, signal)
      if (signal.aborted) return
      loaded = true
      const processing = documents.some(row => row.status === 'processing')
      const paused = processing && remaining-- <= 0
      onMaterials({documents,paused})
      setSnapshot({documents,paused,generation})
      const retry=citationRefresh.current
      if(retry?.generation===generation){
        citationRefresh.current=null
        if(documents.some(row=>partialSource(row)?.sourceKey===retry.key))setInvalidPartial(previous=>{
          if(previous.get(retry.key)!=='citation_unavailable')return previous
          const next=new Map(previous);next.delete(retry.key);return next
        })
      }
      if (processing && !paused) {
        timer = setTimeout(() => load().catch(failed), interval)
        interval = Math.min(interval + 600, 4500)
        return
      }
    }
    load().catch(failed)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [client, courseId, denied, onMaterials, generation])

  // Leave uploads and polling mounted, but cancel a reader opened from a pane we left.
  const reader = useRef(null)
  useLayoutEffect(() => {
    if (!active) return
    const view = new AbortController()
    reader.current = view
    return () => view.abort()
  }, [active])

  async function showSource(event, documentId, original) {
    closePartial(false)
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
    closePartial(false)
    openMutation(event, 'delete-document:' + row.id, {
      title:t('deleteDoc'), text:row.title + ' · ' + t('confirmServiceDoc'), action:t('deleteDoc'),
    }, () => null, (_, options) => client.deleteDocument(row.id,options), data => {
      if (data?.status !== 'deleted') throw new Error('Invalid delete receipt')
      // The server may also remove derived deadlines and redact chat history.
      documentRemoved()
    }, 'serviceSaveError', 'removed')
  }

  function declare(event,row) {
    closePartial(false)
    openMutation(event,'declare-syllabus:'+row.id,{
      title:t('declareSyllabus'),text:row.title+' · '+t('confirmSyllabus'),action:t('declareSyllabus'),
    },()=>({syllabus:true}),(_,options)=>client.declareSyllabus(row.id,options),data=>{
      if (data?.id!==row.id || data?.status!=='ready' || data?.is_syllabus!==true || data?.version!==row.version)
        throw new Error('Invalid syllabus declaration receipt')
      // Read fresh inventory rather than optimistically marking or resending.
      documentDeclared()
    },'serviceSaveError','syllabusSaved')
  }

  function decide(event, row, confirm) {
    closePartial(false)
    const action = confirm ? 'confirm' : 'reject'
    openMutation(event, action + ':' + row.id, {
      title: t(action), text: confirm ?
        row.title + ' · ' + formatDemoDate(row.date, locale) + '. ' + t('candidateDateOnly') : row.title,
      action: t(action),
    }, () => null, (_, options) => confirm ? client.confirmCandidate(row.id, options)
      : client.rejectCandidate(row.id, options), data => {
      if (confirm) updateDeadline(data)
      else if (data?.status !== 'rejected') throw new Error('Invalid decision')
      setDecided(previous => new Set(previous).add(row.id))
    }, 'serviceSaveError', confirm ? 'saved' : 'rejected')
  }

  const count = snapshot?.documents.length
  const ready = snapshot?.documents.some(row=>row.status==='ready')
  const adding = draft.expanded || draft.file || draft.problem || count === 0
  const candidatesReady = active && snapshot?.generation===generation && ready &&
    (snapshot.paused || !snapshot.documents.some(row=>row.status==='processing'))
  return <Card className="sc-work-pane" id="documents">
    <div className="sc-heading">
      <h2 ref={materialsHeading} tabIndex={-1}>{t('documents')}{snapshot && ' (' + count + ')'}</h2>
      {!!count && !draft.file && !draft.problem && <Action aria-expanded={!!adding} onClick={()=>{closePartial(false);if(adding&&draft.recoveryMaterial)draft.clear();else draft.setExpanded(!adding)}}>
        <Glyph n="plus"/>{t(adding?'cancel':'addMaterial')}
      </Action>}
    </div>
    {adding && upload}
    {ready && !hasHistory && !adding && <div className="sc-ready" role="status">
      <Glyph n="check"/>{t('ready')}<Action onClick={ask}>{t('askNow')}</Action>
    </div>}
    {snapshot?.paused && <Action onClick={()=>{closePartial(false);setAttempt(n=>n+1)}}>{t('refreshDocs')}</Action>}
    {problem && <p role="alert" className="sc-error">{t(problem)}</p>}
    {!snapshot && !problem && <Loading>{t('loading')}</Loading>}
    {problem === 'serviceDocumentsError' && <Action onClick={() => setAttempt(value => value + 1)}>{t('retry')}</Action>}
    {snapshot && <>
      <ul className="sc-work-list">
        {snapshot.documents.map(row => {
          const scope=partialScope(row),selected=!!scope&&selectedPartial?.viewKey===scope.viewKey
          const blocked=scope&&invalidPartial.get(scope.sourceKey)
          return <li key={row.id}>
          <div><small className="sc-file-type">{/\.(pdf|docx)$/i.exec(row.title)?.[1].toUpperCase() ?? t('serviceDocument')}</small>
            <strong dir="auto">{row.title}</strong>
            {row.is_syllabus!==undefined && <small className="sc-muted">{t(row.is_syllabus?'syllabusType':'materialType')}</small>}</div>
          <span key={row.status} className="sc-document-state" role="status">{t(row.partial_ocr?'partialOcrStatus':
            ['uploaded','uploading'].includes(row.status)?'reserved':row.status)}</span>
          <div className="sc-actions">
            {row.status === 'ready' && <>
              <Action disabled={pending} onClick={event => showSource(event, row.id)}>{t('source')}</Action>
              {row.is_syllabus===false && <Action disabled={pending} onClick={event=>declare(event,row)}>{t('declareSyllabus')}</Action>}
            </>}
            <MoreActions label={t('fileActions')+' — '+row.title}>
              <Action className="sc-danger" disabled={pending} onClick={event=>remove(event,row)}>{t('deleteDoc')}</Action>
            </MoreActions>
          </div>
          {row.partial_ocr && <div className="sc-partial-ocr">
            <p className="sc-partial-coverage"><strong>{t('partialOcrRecovered')}: {row.partial_ocr.page_count-row.partial_ocr.missing_pages.length}/{row.partial_ocr.page_count}</strong><br/>
              <span>{t('partialOcrMissing')}: {row.partial_ocr.missing_pages.join(', ')}</span></p>
            <p>{t(scope&&!blocked?'partialOcrLookupAvailable':'partialOcrUnavailable')}</p>
            {active&&!selectedPartial && <PartialDocumentExcerpts {...{client,row,t,denied}} onSelected={()=>closePartial(false)}/>}
            {scope&&!blocked&&<Action id={'sc-partial-launch-'+scope.id} className="sc-partial-launch" aria-expanded={selected}
              onClick={event=>selected?closePartial(true):launchPartial(event,scope)}>
              {pt('launch')}</Action>}
            {scope&&blocked&&!selected&&<div className="sc-partial-invalid">
              <p role="status">{pt(blocked)}</p>
              {blocked!=='citation_unavailable'&&<p>{pt('blockedVersion')}</p>}
              <Action id={'sc-partial-refresh-'+scope.id} onClick={()=>refreshPartial(scope)}>{pt('refresh')}</Action>
            </div>}
            {selected&&<PartialOcrLookup key={scope.viewKey} {...{client,courseId,scope,locale,denied}}
              onClose={closePartial} onRefresh={()=>refreshPartial(scope)}
              onInvalidated={kind=>setInvalidPartial(previous=>new Map(previous).set(scope.sourceKey,kind))}/>}
            {active&&!selected&&<details className="sc-partial-recovery">
              <summary>{t('partialOcrRecoveryTitle')}</summary>
              <p>{t('partialOcrRecoveryHint')}</p>
              {!pending&&!draft.file&&!draft.problem&&!draft.transfer.current&&
                <Action onClick={()=>{
                  if(!draft.startMaterialRecovery())return
                  closePartial(false)
                  requestAnimationFrame(()=>document.querySelector('#documents [data-document-picker]')?.focus())
                }}>{t('partialOcrRecoveryAction')}</Action>}
            </details>}
          </div>}
        </li>})}
      </ul>
      {candidatesReady && <CandidateSuggestions documents={snapshot.documents}
        {...{client,courseId,decided,locale,t,denied,pending,showSource,decide}}/>}
    </>}
  </Card>
}

import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {createPortal} from 'react-dom'
import {AnswerText,ChatSheet,CopyAnswer,v3text} from './ChatV3.jsx'
import {localChoice,statusFor} from './chatV3State.js'
import { Glyph } from '../../app/Glyph.jsx'
import { Action, Loading, Reader } from '../../app/components.jsx'
import { publicAxForgeEnabled, v2Routes } from '../../app/v2Routes.js'
import { assistantFailure, messageRow, sourceRow, threadRow } from './chatClient.js'
import {AssistantPanel, useAssistant} from './AssistantPanel.jsx'
import {GroqPrivacy} from './GroqPrivacy.jsx'
import {AxForgePublicPanel} from './AxForgePublicPanel.jsx'
import {assistantLabel,providerLabel} from './assistantCopy.js'
import {useUploadDraft} from '../documents/UploadDraft.jsx'
import './workspace-chat.css'
import './chat-v3.css'

const courseHref = id => v2Routes.course.path.replace(':id', id)
const threadHref = (courseId, threadId) => v2Routes.thread.path
  .replace(':courseId', courseId).replace(':threadId', threadId)

const probeLabels = Object.freeze({rate:'Prepare 429 limit test',
  unavailable:'Prepare known 503 test',opaque:'Prepare opaque 503 test'})

async function readRows(list, parse, signal) {
  const rows = new Map()
  const cursors = new Set()
  let cursor
  do {
    const { data } = await list({ cursor, limit: 50, signal })
    if (!Array.isArray(data?.items) || (data.next_cursor !== null &&
        (typeof data.next_cursor !== 'string' || !data.next_cursor || cursors.has(data.next_cursor)))) {
      throw new Error('Invalid chat page')
    }
    for (const item of data.items) {
      const row = parse(item)
      rows.set(row.id, row)
    }
    cursor = data.next_cursor
    cursors.add(cursor)
  } while (cursor !== null)
  return [...rows.values()]
}

function readThreads(client, courseId, signal) {
  return readRows(options => client.listThreads(courseId, options), row => threadRow(row, courseId), signal)
}

function accessProblem(error) {
  if (error.code === 'provider_privacy_revoked') return ''
  if (error.status === 401 || error.status === 403) return 'denied'
  if (error.status === 404) return 'chatMissing'
  return ''
}

export function shortTitle(text) {
  const clean = text.trim().replace(/\s+/gu, ' ')
  const chars = typeof Intl.Segmenter === 'function'
    ? Array.from(new Intl.Segmenter().segment(clean), item=>item.segment) : [...clean]
  if (chars.length <= 54) return clean
  const prefix = chars.slice(0,53).join('')
  return (prefix.replace(/\s+\S*$/u,'') || prefix) + '…'
}

function navigate(url, replace=false, fresh=false) {
  window.history[replace?'replaceState':'pushState'](fresh ? {fresh:true} : null, '', url)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

function sourceLabel(locator, t) {
  return locator.split(',').map(part => {
    const match = /^(page|table|row|cell|paragraph):(\d+)$/.exec(part)
    return match ? t('locator_' + match[1]) + ' ' + match[2] : part
  }).join(' · ')
}

function VerifiedSource({ client, citation, t, onDenied, number, documentTitle, modal=false }) {
  const [result, setResult] = useState(null)
  const [trigger, setTrigger] = useState(null)
  const controller = useRef(null)
  useEffect(() => () => controller.current?.abort(), [])

  function close() {
    controller.current?.abort()
    // The non-modal reader leaves the transcript scrollable. Keep its current position.
    setTrigger(null)
  }

  async function open(event) {
    if (!trigger) setTrigger(event.currentTarget)
    else event.currentTarget.closest('dialog')?.querySelector('.sc-reader-title button')?.focus({preventScroll:true})
    controller.current?.abort()
    const scope = new AbortController()
    controller.current = scope
    setResult(null)
    try {
      const { data } = await client.getSource(citation.document_id, { chunkId: citation.chunk_id, signal: scope.signal })
      const source = sourceRow(data)
      if (citation.chunk_id !== source.chunk_id || citation.document_id !== source.document_id ||
          citation.page_or_section !== source.page_or_section || !source.quote.includes(citation.quote)) throw new Error('Source mismatch')
      if (!scope.signal.aborted) setResult({ source })
    } catch (error) {
      if (scope.signal.aborted) return
      if ([401, 403].includes(error.status)) onDenied()
      else setResult({ unavailable: true })
    }
  }

  const quote = result?.source?.quote
  const start = quote?.indexOf(citation.quote)
  return <>
    <Action className="sc-v3-source" aria-haspopup="dialog" aria-expanded={!!trigger} onClick={open}
      aria-label={[t('chatOpenSource'),number,documentTitle,sourceLabel(citation.page_or_section,t)].filter(Boolean).join(' · ')}
      title={[documentTitle,sourceLabel(citation.page_or_section,t)].filter(Boolean).join(' · ')}>
      <Glyph n="file"/><span><mark>[{number}]</mark> {documentTitle && <bdi>{documentTitle} · </bdi>}{sourceLabel(citation.page_or_section,t)}</span>
    </Action>
    {trigger && <Reader {...{t,trigger,close,number,modal}}>
      {documentTitle && <p className="sc-v3-reader-file"><bdi>{documentTitle}</bdi></p>}
      {!result && <p role="status">{t('loading')}</p>}
      {result?.unavailable && <>
        <p role="alert">{t('chatSourceUnavailable')}</p>
        <Action onClick={open}>{t('retry')}</Action>
      </>}
      {quote && <>
        <strong>{sourceLabel(result.source.page_or_section,t)}</strong>
        <blockquote dir="auto">{quote.slice(0,start)}<mark>{citation.quote}</mark>{quote.slice(start+citation.quote.length)}</blockquote>
      </>}
    </Reader>}
  </>
}

function Usage({ client, t, sending }) {
  const [usage, setUsage] = useState(undefined)
  const [attempt, retry] = useState(0)
  useEffect(() => {
    if (sending) return
    let timer
    let read
    async function refresh() {
      clearTimeout(timer)
      read?.abort()
      read = new AbortController()
      const { signal } = read
      try {
        const next = await client.chatUsage({ signal })
        if (signal.aborted) return
        setUsage(next)
        timer = setTimeout(refresh, next.resetIn + 100)
      } catch {
        if (!signal.aborted) setUsage(null)
      }
    }
    refresh()
    window.addEventListener('focus', refresh)
    return () => {
      clearTimeout(timer)
      read?.abort()
      window.removeEventListener('focus', refresh)
    }
  }, [client, sending, attempt])
  const exhausted = usage && usage.used >= usage.limit
  const near = usage && !exhausted && usage.used >= .8 * usage.limit
  return <div className="sc-usage" aria-live="polite">
    {usage ? <details>
      <summary>
        {t('chatUsage').replace('{used}', usage.used).replace('{limit}', usage.limit)}
        {near && <strong className="sc-warm">{t('chatNearLimit')}</strong>}
      </summary>
      <small>
        {t('chatRemaining').replace('{remaining}', Math.max(0, usage.limit - usage.used))}{' '}
        {t('chatReset')}
      </small>
    </details> : usage === undefined ? t('chatUsagePending') : <>
      {t('chatUsageUnknown')}
      <Action className="sc-link" disabled={sending} onClick={() => {
        setUsage(undefined)
        retry(n => n+1)
      }}>{t('chatUsageRetry')}</Action>
    </>}
    {exhausted && <small className="sc-warm">{t('chatExhausted')}</small>}
    {sending && <span role="status">{t('chatSending')}</span>}
  </div>
}

const providerErrors = new Set(['provider_unavailable', 'provider_timeout', 'provider_rate_limit', 'provider_invalid_response', 'provider_privacy_revoked'])

function AddMaterial({t, upload, close, trigger}) {
  const dialog = useRef(null)
  const {file,problem} = useUploadDraft()
  useLayoutEffect(()=>{
    const node = dialog.current
    const previous = trigger.current
    node.showModal()
    node.querySelector('[data-document-picker]')?.focus()
    return ()=>{
      node.close()
      previous?.focus({preventScroll:true})
    }
  },[trigger])
  return <dialog ref={dialog} className="sc-dialog sc-attachment" aria-labelledby="attach-heading"
    onCancel={event=>{event.preventDefault(); close()}}>
    <h2 id="attach-heading">{t('attach')}</h2>
    {upload}
    {!file && !problem && <Action onClick={close}>{t('cancel')}</Action>}
  </dialog>
}

export function CourseChat({client, courseId, requested, t, locale, draftRef, materials, ready,
  upload, openMaterials, retryMaterials, setHasHistory, chatToolbar}) {
  const draft = useUploadDraft()
  const [history, setHistory] = useState([])
  const [historyPhase,setHistoryPhase]=useState('loading')
  const [active, setActive] = useState(null)
  const transcript = useRef(null)
  const [messages, setMessages] = useState(null)
  const [problem, setProblem] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [question, setQuestion] = useState('')
  const [sending, setSending] = useState(false)
  const [retrying, setRetrying] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const controller = useRef(null)
  const slot = useRef(null)
  const routeId = useRef()
  const menu = useRef(null)
  const [sheet,setSheet] = useState('')
  const sheetTrigger=useRef(null)
  const openSheet=(name,event)=>{sheetTrigger.current=event.currentTarget;setSheet(name)}
  const addButton = useRef(null)
  const [options, setOptions] = useState(false)
  const keyFor = id => courseId + '/' + (id ?? 'new')
  const lastKey = courseId + '/last'
  function editQuestion(text) {
    slot.current.text = text
    setQuestion(text)
  }

  useEffect(() => {
    function close(event) {
      if (options && !menu.current?.contains(event.target)) setOptions(false)
    }
    document.addEventListener('pointerdown',close)
    document.addEventListener('focusin',close)
    return () => {
      document.removeEventListener('pointerdown',close)
      document.removeEventListener('focusin',close)
    }
  },[options])

  const [assistantProblem,setAssistantProblem] = useState('')
  const [provisional,setProvisional] = useState(null)
  const [armedDrill,setArmedDrill] = useState(null)
  const usedDrills = useRef(new Set())
  // The slot survives URL promotion but changes on a real conversation switch.
  const pending = slot.current?.intent
  const titles=useMemo(()=>new Map(materials?.documents?.map(doc=>[doc.id,doc.title])),[materials?.documents])
  const readyVersion = JSON.stringify(ready.map(row=>[row.id,row.version]).sort())
  const assistant = useAssistant({client,courseId,conversation:slot.current,readRows,readyVersion,readyDocuments:ready,
    pendingSourceId:pending?.fullSyllabus ? pending.input.document_id : undefined,
    pendingOrdinary:pending?.fullSyllabus===false})
  const localDocument=localChoice(ready,assistant.localSelected,assistant.selectedDoc)

  // Follow replies only while the student is reading the end. A tab hidden
  // with display:none has no scroll geometry and must not reset the anchor.
  const follow = useRef(true)
  const alignTranscript = useRef(null)
  const questionField = useRef(null)
  useEffect(() => {
    const viewport = window.visualViewport
    function revealComposer() {
      const field = questionField.current
      if (field && document.activeElement === field && viewport?.scale === 1 && viewport.height <= 480) {
        field.closest('.sc-thread').scrollIntoView({block:'end'})
      }
    }
    viewport?.addEventListener('resize', revealComposer)
    return () => viewport?.removeEventListener('resize', revealComposer)
  }, [])
  useLayoutEffect(()=>{
    const field=questionField.current
    if (!field) return
    let width
    const fit=()=>{
      field.style.height='auto'
      field.style.height=Math.min(field.scrollHeight,104)+'px'
      width=field.clientWidth
      // The temporary auto height can clamp scrollTop even if the final
      // transcript dimensions are unchanged (no ResizeObserver event).
      // Record the final anchor in this layout pass, before scroll events.
      alignTranscript.current?.()
    }
    fit()
    const obs=new ResizeObserver(()=>{if (field.clientWidth!==width) fit()})
    obs.observe(field)
    return ()=>obs.disconnect()
  }, [question,!!messages,materials?.documents?.length])
  const opened = useRef(false)
  useLayoutEffect(() => {
    const list = transcript.current
    if (!messages) return
    if (!opened.current && matchMedia('(max-height:480px)').matches) {
      document.querySelector('.sc-thread')?.scrollIntoView({block:'end'})
    }
    opened.current = true
    if (!list) return
    const measure = () => ({width:list.clientWidth,height:list.clientHeight,
      extent:list.scrollHeight,top:list.scrollTop})
    let previous
    const align = () => {
      if (!list.clientHeight) return
      // Let native anchoring preserve a manually selected passage, but avoid
      // competing browser anchor adjustments while we own the follow position.
      list.style.overflowAnchor = follow.current?'none':'auto'
      if (follow.current) {
        const latest = list.querySelector('.sc-chat-transcript > li:last-child')
        // Keep the beginning of long explanations visible above the source links.
        if (latest?.querySelector('.sc-answer-status') && latest.offsetHeight>list.clientHeight) {
          list.scrollTop += latest.getBoundingClientRect().top-list.getBoundingClientRect().top
        } else list.scrollTop = list.scrollHeight
      }
      // Store the actual, clamped position after the programmatic alignment.
      // Its deferred scroll event must not count as a student's gesture.
      previous = measure()
    }
    const track = () => {
      const now = measure()
      if (!now.height) return
      // Keyboard, composer and viewport reflow can move the browser's scroll
      // anchor before ResizeObserver runs. Preserve the prior reading intent
      // when geometry changes, including while intentionally reading history.
      if (!previous || now.width!==previous.width || now.height!==previous.height || now.extent!==previous.extent) {
        align()
        return
      }
      if (Math.abs(now.top-previous.top)>1) {
        follow.current = now.extent-now.height-now.top<16
        list.style.overflowAnchor = follow.current?'none':'auto'
      }
      previous = now
    }
    alignTranscript.current = align
    align()
    const size = new ResizeObserver(align)
    size.observe(list)
    list.addEventListener('scroll', track)
    return () => {
      alignTranscript.current = null
      list.removeEventListener('scroll', track)
      size.disconnect()
    }
  }, [messages,provisional,problem,assistantProblem])

  async function loadMessages(id, signal, operation) {
    // A successful HTTP envelope is not a receipt. The key belongs to
    // one send, and an acknowledgement is meaningful only on its own page.
    let acknowledged
    const rows = await readRows(async options => {
      const response = await client.listMessages(id, {...options, idempotencyKey:operation?.key})
      const {items,acknowledged_id:ack} = response.data
      if (operation && ack && items.some(row=>row.id===ack && row.role==='assistant')) {
        if (acknowledged && ack!==acknowledged) throw new Error('Conflicting receipts')
        acknowledged = ack
      }
      return response
    }, messageRow, signal)
    signal.throwIfAborted()
    const receipt = operation?.receipt
    if (receipt && acknowledged && receipt!==acknowledged) throw new Error('Receipt mismatch')
    const confirmed = rows.some(row=>row.role==='assistant' && row.id===(acknowledged ?? receipt))
    if (receipt && !confirmed) throw new Error('Missing receipt')
    return {rows,confirmed}
  }

  function confirm(entry) {
    setProvisional(null)
    entry.text = ''
    entry.intent = null
    setQuestion('')
    setRetrying(false)
    setAssistantProblem('')
    setProblem('')
  }

  function remember(rows, id) {
    const first = rows.find(row=>row.role==='user')
    if (first) setHistory(previous=>previous.map(row=>row.id===id ? {...row,preview:first.text} : row))
    setMessages(rows)
  }

  // A canonical URL promotion belongs to the running operation. Only a real
  // conversation switch should cancel it and read a different transcript.
  useEffect(()=>()=>controller.current?.abort(),[])
  useEffect(()=>{setSheet('')},[courseId,requested])
  useEffect(() => {
    if (requested === routeId.current && controller.current && !controller.current.signal.aborted) return
    controller.current?.abort()
    const scope = new AbortController()
    const {signal} = scope
    controller.current = scope
    routeId.current = requested
    setHistoryPhase('loading')
    setHistory([])
    setMessages(null)
    setProvisional(null)
    setProblem('')
    setOptions(false)
    setAssistantProblem('')
    setSending(false)
    setRefreshing(false)
    follow.current = true
    async function load() {
      const threads = await readThreads(client, courseId, signal)
      signal.throwIfAborted()
      threads.sort((a,b)=>a.rank-b.rank)
      setHasHistory(!!threads.length)
      setHistory(threads)
      const fresh = window.history.state?.fresh || draftRef.current.get(keyFor(null))?.intent
      const last = draftRef.current.get(lastKey)
      const fallback = threads.every(row=>!Number.isFinite(row.rank)) && threads.find(row=>row.id===last)
      const id = requested ?? (fresh ? null : fallback?.id ?? threads[0]?.id ?? null)
      if (id && !threads.some(thread=>thread.id===id)) {
        deny('chatMissing')
        return
      }
      const entry = draftRef.current.get(keyFor(id)) ?? {text:''}
      draftRef.current.set(keyFor(id),entry)
      slot.current = entry
      setActive(id)
      if (id) draftRef.current.set(lastKey,id)
      if (id && !requested) promote(id)
      const result = id ? await loadMessages(id, signal, entry.intent) : {rows:[]}
      signal.throwIfAborted()
      if (result.confirmed) confirm(entry)
      setRetrying(!!entry.intent)
      if (entry.intent?.fullSyllabus && id) setAssistantProblem(entry.intent.localFallback ?
        entry.intent.localFailure ?? 'localRetry' : 'pending')
      else if (entry.intent) setProblem(id?'chatRetryPending':'chatCreateFailed')
      setQuestion(entry.text)
      remember(result.rows,id)
      setHistoryPhase('ready')
    }
    load().catch(error=>{
      if (signal.aborted) return
      const access=accessProblem(error)
      if (access) return deny(access)
      setHistory([])
      setHistoryPhase('error')
      setProblem('chatHistoryUnavailable')
    })
  }, [client, courseId, requested, attempt])

  function promote(id) {
    routeId.current = id
    navigate(threadHref(courseId,id),true)
  }

  function deny(reason) {
    controller.current?.abort()
    setHistory([])
    setHasHistory(false)
    setHistoryPhase('denied')
    setActive(null)
    setQuestion('')
    setProvisional(null)
    for (const [key,value] of draftRef.current) {
      if (value===slot.current) draftRef.current.delete(key)
    }
    slot.current=null
    setMessages(null)
    setProblem(reason)
    setSending(false)
    setRefreshing(false)
  }

  async function refreshHistory(id=active) {
    const entry = slot.current
    if (entry.reading) return
    const {signal} = controller.current
    entry.reading = true
    setRefreshing(true)
    setHistoryPhase('loading')
    setProblem('')
    try {
      const {rows,confirmed} = await loadMessages(id, signal, entry.intent)
      if (confirmed) confirm(entry)
      remember(rows,id)
      setHistoryPhase('ready')
    } catch (error) {
      if (signal.aborted) return
      const access = accessProblem(error)
      if (access) deny(access)
      else {setHistoryPhase('error');setProblem('chatHistoryUnavailable')}
    } finally {
      entry.reading = false
      if (!signal.aborted) setRefreshing(false)
    }
  }

  async function recoverLocal(entry,operation,id,signal,observing=false) {
    // Read-only bounded reconciliation. No external Assistant POST is ever
    // repeated after a possibly dispatched request.
    if (!observing) setAssistantProblem('localChecking')
    const live=()=>!signal.aborted && slot.current===entry && entry.intent===operation
    for (const delay of observing ? [0] : [0, 350, 750, 1400]) {
      if (delay) await new Promise(resolve=>setTimeout(resolve, delay))
      if (!live()) return
      let status
      const checkSignal=AbortSignal.any([signal,AbortSignal.timeout(3000)])
      try {
        const checked=await loadMessages(id,checkSignal,operation)
        if (!live()) return
        remember(checked.rows,id)
        if (checked.confirmed) return confirm(entry)
        status=await client.localAnswerStatus(id,{signal:checkSignal,idempotencyKey:operation.key})
        if (!live()) return
      } catch (error) {
        if (!live()) return
        const access=accessProblem(error)
        if (access && error.status!==404) return deny(access)
        continue
      }
      if (status.state==='saved') {
        setProvisional(null)
        operation.receipt=status.id
        await refreshHistory(id)
        return
      }
      if (status.state==='no_evidence') {
        setProvisional(null)
        operation.localFailure='localNoEvidence'
        return setAssistantProblem(operation.localFailure)
      }
      if (status.state!=='ready' || operation.localDispatched) continue
      if (!ready.some(row=>row.id===operation.input.document_id)) {
        operation.localFailure='localUnavailable'
        return setAssistantProblem(operation.localFailure)
      }
      // One automatic local action per stable original key. If its ACK is
      // lost, the next iterations only read the durable local/original state.
      setProvisional(null)
      operation.localDispatched=true
      try {
        const receipt=await client.sendLocalAnswer(id,operation.input,{signal,idempotencyKey:operation.key})
        if (!live()) return
        operation.receipt=receipt.id
        await refreshHistory(id)
        return
      } catch (error) {
        if (!live()) return
        const access=accessProblem(error)
        if (access && error.status!==404) return deny(access)
        if (error.code==='assistant_local_no_evidence') operation.localFailure='localNoEvidence'
        else if ([404,422,429].includes(error.status) || ['assistant_operation_closed','text_incomplete',
          'resource_missing','idempotency_conflict','invalid_request'].includes(error.code)) {
          operation.localFailure='localUnavailable'
        }
        if (operation.localFailure) return setAssistantProblem(operation.localFailure)
      }
    }
    if (!live() || observing) return
    setAssistantProblem(operation.localDispatched ? 'localRetry' : 'pending')
    if (!operation.provisionalEligible || operation.provisionalDispatched || operation.localDispatched ||
        operation.localFailure || !operation.notice ||
        !ready.some(row=>row.id===operation.input.document_id && row.version===operation.version)) return
    operation.provisionalDispatched=true
    const epoch=assistant.consentEpoch.current
    let excerpt
    try {
      excerpt=await client.provisionalExcerpt(id,operation.input,{idempotencyKey:operation.key,
        noticeVersion:operation.notice,signal:AbortSignal.any([signal,AbortSignal.timeout(4500)])})
    } catch {
      return // No proof, stale consent, or storage outage: remain honestly pending.
    }
    if (!live() || epoch!==assistant.consentEpoch.current || operation.receipt) return
    setProvisional({key:operation.key,thread:id,document:operation.input.document_id,notice:operation.notice,
      version:operation.version,...excerpt})
    // This is a bounded, foreground-only check of the *same* stable key.
    // The excerpt is never inserted in the conversation or in a draft store.
    void (async ()=>{
      const expiry=AbortSignal.timeout(55000)
      for (const delay of [2000,4000,8000,15000,20000]) {
        await new Promise(resolve=>setTimeout(resolve,delay))
        if (!live() || expiry.aborted || epoch!==assistant.consentEpoch.current ||
            operation.receipt || operation.localFailure) break
        if (operation.running || entry.reading) continue
        operation.running=true
        try { await recoverLocal(entry,operation,id,AbortSignal.any([signal,expiry]),true) }
        catch { /* No automatic second send from a readback failure. */ }
        finally { operation.running=false }
      }
      setProvisional(previous=>previous?.key===operation.key ? null : previous)
    })()
  }

  async function send(event) {
    event.preventDefault()
    const entry = slot.current
    if (!ready.length || entry.intent?.running || entry.intent?.receipt || entry.reading || composerLocked) return
    if (entry.intent?.localFallback) {
      const operation=entry.intent
      if (!active || operation.localFailure || !controller.current || controller.current.signal.aborted) return
      const {signal}=controller.current
      operation.running=true
      setSending(true)
      try { await recoverLocal(entry,operation,active,signal) }
      finally {
        operation.running=false
        if (!signal.aborted) setSending(false)
      }
      return
    }
    if (!question.trim() || [...question.trim()].length > 600) {
      setProblem('chatInvalidQuestion')
      return
    }
    const {signal} = controller.current
    if (signal.aborted) return
    const retry = !!entry.intent
    if (!retry && assistant.resolvingDefault) return
    const fullSyllabus = retry ? entry.intent.fullSyllabus : assistant.active
    if (fullSyllabus && (!selectedReady || (retry ? !assistantRetryAllowed : !assistant.canSend))) return
    if (!retry && assistant.status?.qaOnly && (!fullSyllabus || !drillKey || usedDrills.current.has(drillKey))) return
    const operation = entry.intent ??= {
      threadKey:crypto.randomUUID(), key:drillKey ?? crypto.randomUUID(), fullSyllabus,
      notice:fullSyllabus ? assistant.status.noticeVersion : undefined,
      version:fullSyllabus ? assistant.selectedDoc.version : undefined,
      input:fullSyllabus ? {
        question:question.trim(),locale,document_id:assistant.selectedDoc.id,
        include_recent_context:assistant.status.followUp && assistant.status.consent.recent && assistant.includeRecent,
      } : {question:question.trim(),locale,...(assistant.localOnly ? {local_only:true,...(localDocument ? {local_document_id:localDocument} : {})} : {})},
    }
    if (!retry && drillKey) {
      usedDrills.current.add(drillKey)
      setArmedDrill(null)
    }
    const consentEpoch = assistant.consentEpoch.current
    operation.running = true
    if (!retry && fullSyllabus && assistant.includeRecent) assistant.choose({includeRecent:false})
    setAssistantProblem('')
    setSending(true)
    setProblem('')
    let id = active
    try {
      if (!id) {
        // Never guess which new row is ours after a lost response.
        if (retry) await readThreads(client,courseId,signal)
        signal.throwIfAborted()
        const {data} = await client.createThread(courseId,{signal,idempotencyKey:operation.threadKey})
        signal.throwIfAborted()
        const row = threadRow(data,courseId)
        id = row.id
        draftRef.current.delete(keyFor(null))
        draftRef.current.set(keyFor(id),entry)
        setActive(id)
        draftRef.current.set(lastKey,id)
        setHistory(previous=>[row,...previous.filter(item=>item.id!==id)])
        setHasHistory(true)
        promote(id)
      }
      if (operation.dispatched) {
        // A failed history check never changes the send outcome or its key.
        try {
          const {rows,confirmed} = await loadMessages(id,signal,operation)
          remember(rows,id)
          if (confirmed) return confirm(entry)
        } catch (error) {
          if (signal.aborted) return
          if (accessProblem(error)) return deny(accessProblem(error))
          if (fullSyllabus) setAssistantProblem('pending')
          else setProblem('chatRetryPending')
          return
        }
      }
      signal.throwIfAborted()
      // Revocation remains possible while the new thread is being created.
      if (fullSyllabus && consentEpoch !== assistant.consentEpoch.current) {
        entry.intent = null
        setRetrying(false)
        setAssistantProblem('needConsent')
        return
      }
      operation.dispatched = true
      const options = {signal,idempotencyKey:operation.key}
      const response = await (fullSyllabus ? client.sendAssistantMessage(id,operation.input,options)
        : client.sendMessage(id,operation.input,options))
      signal.throwIfAborted()
      const receipt = messageRow(response.data)
      if (receipt.role!=='assistant') throw new Error('Invalid receipt')
      operation.receipt = receipt.id
      await refreshHistory(id)
    } catch (error) {
      if (signal.aborted) return
      const access = accessProblem(error)
      if (access && (!fullSyllabus || !operation.dispatched || error.status!==404)) return deny(access)
      const outcome = fullSyllabus && operation.dispatched ? assistantFailure(error) : null
      const provider = providerErrors.has(error.code)
      const uncertain = outcome ? outcome.retry : !provider && (!error.status || error.status >= 500 ||
        error.status===408 || error.code==='protocol' || error.code==='send_pending')
      const eligibleForReadback = ['assistant_delivery_uncertain','assistant_invalid_output','assistant_unavailable',
        'assistant_busy','assistant_rate_limit','assistant_daily_limit','assistant_provider_limit',
        'assistant_provider_minute_limit','assistant_provider_daily_limit'].includes(error.code)
      if (fullSyllabus && id && operation.dispatched && (uncertain || eligibleForReadback)) {
        operation.localFallback=true
        operation.provisionalEligible=error?.name==='TimeoutError' ||
          (!error.status && ['network','protocol'].includes(error.code)) ||
          ([503,504].includes(error.status) && ['http','protocol','assistant_unavailable','assistant_timeout'].includes(error.code))
        setRetrying(true)
        await recoverLocal(entry,operation,id,signal)
        return
      }
      if (uncertain && id && operation.dispatched) {
        try {
          const {rows,confirmed} = await loadMessages(id,signal,operation)
          remember(rows,id)
          if (confirmed) return confirm(entry)
        } catch (readError) {
          if (signal.aborted) return
          if (accessProblem(readError)) return deny(accessProblem(readError))
        }
      }
      if (!uncertain) entry.intent = null
      setRetrying(uncertain)
      if (outcome) {
        setAssistantProblem(outcome.key)
        if (outcome.key==='changed') assistant.clearDocs()
        return
      }
      setProblem(error.code==='provider_privacy_revoked'?'groqPrivacyRevoked':
        error.code==='chat_rate_limit'?'chatSlow':error.code==='chat_limit'?'chatAiLimit':
        error.status===429?'chatLimit':!id?'chatCreateFailed':provider?'chatProviderUnavailable':
          uncertain?'chatRetryPending':'chatSendFailed')
    } finally {
      operation.running = false
      if (!signal.aborted) {
        setSending(false)
        if (fullSyllabus && operation.dispatched) assistant.recheck()
      }
    }
  }

  function choosePrompt(key) {
    editQuestion(t(key))
    questionField.current.focus()
  }
  function pickMaterial() {
    setOptions(false)
    draft.setExpanded('chat')
  }
  function retryHistory(){
    if (messages && slot.current) refreshHistory()
    else {routeId.current=undefined;setAttempt(n=>n+1)}
  }
  const historyUnavailable = problem==='chatHistoryUnavailable'
  const composerLocked = sending || refreshing || historyUnavailable
  const selectedReady = ready.some(row=>row.id===assistant.selectedDoc?.id && row.version===assistant.selectedDoc?.version)
  const assistantRetryAllowed = !!pending?.fullSyllabus && !assistant.checking && !assistant.write.pending &&
    !assistant.write.revokedRequested && assistant.status?.available===true && assistant.status.consent.current===true &&
    assistant.status.noticeVersion===pending?.notice && assistant.selectedDoc?.status==='ready' &&
    assistant.selectedDoc.id===pending.input.document_id && assistant.selectedDoc.version===pending.version &&
    (!pending.input.include_recent_context || (assistant.status.followUp && assistant.status.consent.recent))
  const localFallback = pending?.localFallback === true
  const showProvisional=provisional && provisional.key===pending?.key && !pending?.receipt &&
    !pending?.localFailure && provisional.thread===active && assistant.status?.consent.current===true &&
    provisional.notice===assistant.status.noticeVersion && !assistant.write.revokedRequested &&
    ready.some(row=>row.id===provisional.document && row.version===provisional.version)
  const assistantPending = retrying && pending?.fullSyllabus && !localFallback
  const plan = assistant.status?.qaRecovery
  const scopedDrill = assistant.status?.qaOnly && assistant.canSend && locale==='en' &&
    plan?.thread===active && plan?.course===courseId && plan?.document===assistant.selectedDoc?.id ? plan : null
  const drillKey = scopedDrill && armedDrill && armedDrill.conversation===slot.current &&
    armedDrill.notice===assistant.status.noticeVersion && armedDrill.epoch===assistant.consentEpoch.current &&
    armedDrill.version===assistant.selectedDoc.version && scopedDrill.operations[armedDrill.mode]===armedDrill.key &&
    question.trim()===scopedDrill.question && !usedDrills.current.has(armedDrill.key) ? armedDrill.key : null
  const submitBlocked = !ready.length || composerLocked ||
    (assistant.status?.qaOnly && !pending && !drillKey) ||
    (localFallback ? !!pending.localFailure || !!pending.receipt || !active :
      pending ? pending.fullSyllabus && (!assistantRetryAllowed || !selectedReady) :
      assistant.resolvingDefault || (assistant.active && (!assistant.canSend || !selectedReady)))
  const a = key=>assistantLabel(locale,key)

  const waiting = materials?.documents?.filter(row=>row.status!=='ready') ?? []
  const processing = waiting.some(row=>row.status==='processing') || draft.progress !== null
  const empty = materials?.documents?.length===0 && draft.progress === null && !draft.status && !active && !question
  const attaching = draft.expanded==='chat' && !draft.transfer.current
  const adding = !attaching && !!(draft.file || draft.problem || draft.automatic.current)
  const first = !!messages && (empty || (waiting.length > 0 && !processing && !ready.length && !active && !question))
  const showEditor = messages && materials && !empty && (!materials.error || !!active || !!question)
  const v=key=>v3text(locale,key)
  const statusKey=statusFor(assistant,{pending,sending,error:assistantProblem,readyCount:ready.length})
  const sheetTitle=sheet==='history' ? t('savedChats') : v('settings')
  const toolbar=<div className="sc-v3-toolbar">
    <Action className="sc-v3-history" aria-label={t('savedChats')} title={t('savedChats')} onClick={event=>openSheet('history',event)}
      aria-haspopup="dialog"><Glyph n="history"/><span className="sc-v3-toolbar-label">{t('savedChats')}</span></Action>
    <Action aria-label={t('newChat')} title={t('newChat')} disabled={sending || !active} onClick={()=>navigate(courseHref(courseId),false,true)}>
      <Glyph n="plus"/><span className="sc-v3-toolbar-label">{t('newChat')}</span></Action>
  </div>
  return <div className="sc-workspace-chat sc-thread sc-chat-v3">
    {chatToolbar ? createPortal(toolbar,chatToolbar) : toolbar}
    <section className="sc-conversation-body" aria-busy={refreshing || undefined}>
      <div className="sc-conversation-scroll" ref={transcript} tabIndex={0} role="region" aria-label={t('chatTranscript')}>
      {!messages && problem && <p role="alert" className="sc-error">{t(problem)}</p>}
      {(!messages && !problem || !materials) && <Loading>{t('loading')}</Loading>}
      {historyUnavailable && <Action onClick={retryHistory}>{t('retry')}</Action>}
      {materials?.error && <div role="alert" className="sc-error">
        {t('serviceDocumentsError')} <Action onClick={retryMaterials}>{t('retry')}</Action>
      </div>}
      {first && <div className="sc-first-material"><h2>{t('firstMaterial')}</h2><p>{t('introFile')}</p></div>}
      {attaching && upload && <AddMaterial t={t} upload={upload} trigger={addButton} close={draft.clear}/>}
      {!attaching && (first || adding) && upload}
      {materials && !materials.error && !empty && (waiting.length>0 || processing || !ready.length || materials.paused) && <div className="sc-availability" role="status" id="sc-chat-status">
        {!!ready.length && <Action onClick={openMaterials}><Glyph n="check"/>
          <bdi>{ready.length===1 ? ready[0].title : t('documents')+' ('+ready.length+')'}</bdi>
        </Action>}
        {waiting.map(row=><span key={row.id}><bdi>{row.title}</bdi> · {t(row.status==='failed'?'failed':row.status==='processing'?'processing':'reserved')}</span>)}
        {materials.paused && <Action onClick={retryMaterials}>{t('refreshDocs')}</Action>}
        {!!ready.length && (waiting.length>0 || processing) && <span>{t('onlyReady')}</span>}
        {!ready.length && <span>{t(processing?'draftNow':'needReady')}</span>}
        {!!waiting.length && !ready.length && <Action onClick={openMaterials}>{t('viewFiles')}</Action>}
      </div>}
      {showEditor && <>
        {!!messages.length && <ol className="sc-chat-transcript" role="list" aria-label={t('chatTranscript')}>
          {messages.map(message => <li key={message.id} data-role={message.role}>
            <strong>{t(message.role === 'user' ? 'chatYou' : 'chatAssistant')}</strong>
            {/* The API supplies citations but no answer offsets. Preserve
                literal brackets and number only verified source controls. */}
            {message.role==='assistant' ? <AnswerText text={message.text} lang={message.locale}/> : <p dir="auto">{message.text}</p>}
            {message.assistant && <div className="sc-answer-status">
              <span>{a('explanation')}</span> · <span>{a(`outcome_${message.assistant.outcome}`)}</span>
            </div>}
            {!!message.citations?.length && <div className="sc-chat-sources" role="group" aria-label={t('chatOpenSource')}>
              {message.citations.map((citation, index) => <VerifiedSource key={citation.chunk_id + ':' + index}
                client={client} citation={citation} t={t} number={index+1}
                documentTitle={titles.get(citation.document_id)}
                onDenied={() => deny('denied')} />)}
            </div>}
            {message.role==='assistant' && <div className="sc-v3-meta"><CopyAnswer text={message.text} locale={locale}/>
              {message.assistant && <details className="sc-assistant-receipt"><summary>{a('details')}</summary>
                <span>{providerLabel[message.assistant.provider]} · </span><code>{message.assistant.model}</code>
              </details>}</div>}
          </li>)}
        </ol>}
        {!messages.length && !!ready.length && !adding && <div className="sc-prompts sc-v3-prompts">
          <h2>{t('promptTitle')}</h2>
          {['gradePrompt','topicPrompt','taskPrompt'].map(key=>
            <Action key={key} disabled={composerLocked || retrying} onClick={()=>choosePrompt(key)}>{t(key)}</Action>)}
        </div>}
        {assistant.status?.qaOnly && <section aria-label="Protected no-transport rehearsal">
          <p>Protected Preview rehearsal. No request goes to any AI provider.</p>
          {scopedDrill && Object.entries(scopedDrill.operations).map(([mode,key])=>
            <Action key={key} disabled={composerLocked || retrying || !!pending || usedDrills.current.has(key) ||
              (!!question.trim() && question.trim()!==scopedDrill.question)} onClick={()=>{
                if (!slot.current || slot.current.intent || usedDrills.current.has(key)) return
                setArmedDrill({mode,key,conversation:slot.current,notice:assistant.status.noticeVersion,
                  epoch:assistant.consentEpoch.current,version:assistant.selectedDoc.version})
                editQuestion(scopedDrill.question)
              }}>{probeLabels[mode]}</Action>)}
        </section>}
        {showProvisional && <section role="status" className="sc-provisional-excerpt" aria-label={a('temporaryExcerpt')}>
          <strong>{a('temporaryExcerpt')}</strong>
          <p>{a(provisional.status==='no_matching_excerpt'?'temporaryMissing':'temporaryDetail')}</p>
          {provisional.citations.map((citation,index)=>
            <div key={citation.chunk_id+':'+index}>
              <blockquote dir="auto">{citation.quote}</blockquote>
              <VerifiedSource client={client} citation={citation} t={t} onDenied={()=>deny('denied')}
                number={index+1} documentTitle={titles.get(citation.document_id)}/>
            </div>)}
        </section>}
        {localFallback && !composerLocked && !pending.receipt && <>
          <Action onClick={()=>{
            slot.current.intent=null
            setProvisional(null)
            editQuestion('')
            setRetrying(false)
            setAssistantProblem('')
          }}>{a('localDismiss')}</Action>
        </>}
        {assistantPending && !composerLocked && <Action onClick={()=>{
          slot.current.intent=null
          editQuestion(question)
          setRetrying(false)
          setAssistantProblem('')
          setProblem('')
          assistant.choose({active:false,includeRecent:false})
        }}>{a('dismissPending')}</Action>}
        {problem && <p role="alert" className="sc-error">{t(problem)}</p>}
        {assistantProblem && <p role="alert" className="sc-error">
          {['closed','unverified','unavailable','uncertain'].includes(assistantProblem) && a('technical')+' '}
          {a(assistantProblem)}
        </p>}
      </>}
      </div>
      {(showEditor || messages && assistant.status?.consent.hasUnrevoked) && <div className="sc-dock sc-v3-footer" data-sending={sending}>
        <div className="sc-v3-context">
          <Action className="sc-v3-status" aria-haspopup="dialog" data-state={statusKey}
            title={v('settings')} onClick={event=>openSheet('settings',event)}>
            <Glyph n="settings"/><span>{v(statusKey)}</span>
            {statusKey==='active' && <small>{assistant.status.used}/{assistant.status.limit}</small>}
          </Action>
          {!!ready.length && !(assistant.active && selectedReady) && <button type="button" className="sc-v3-document" onClick={openMaterials}
            title={ready.length===1 ? ready[0].title : v('courseMaterials')}><Glyph n="file"/><bdi>
              {ready.length===1 ? ready[0].title : t('documents')+' ('+ready.length+')'}</bdi></button>}
          {assistant.active && selectedReady && <button type="button" className="sc-v3-document"
            onClick={event=>openSheet('settings',event)} title={assistant.selectedDoc.title}><Glyph n="file"/><bdi>{assistant.selectedDoc.title}</bdi></button>}
        </div>
        {showEditor && assistant.localOnly && !pending && ready.length>1 && <label className="sc-v3-source-choice">
          <span>{a('localSource')}</span><select value={localDocument} onChange={event=>{
            const row=ready.find(item=>item.id===event.target.value)
            assistant.choose({localSelected:row?{id:row.id,version:row.version}:null})
          }}>
            <option value="">{a('localSourceChoose')}</option>
            {ready.map(row=><option key={row.id} value={row.id}>{row.title}</option>)}
          </select></label>}
        {showEditor && <form className="sc-chat-composer" onSubmit={send}>
          <div ref={menu} className="sc-attach" onKeyDown={event=>{
            if (event.key==='Escape' && options) {
              setOptions(false)
              addButton.current.focus()
            }
          }}>
            <button disabled={!!draft.transfer.current} ref={addButton} className="sc-action" type="button" aria-label={t('attach')}
              aria-expanded={options} onClick={()=>setOptions(!options)}><Glyph n="plus"/></button>
            {options && <div className="sc-options">
              <Action onClick={pickMaterial}>{t('attachFile')}</Action>
              <Action onClick={()=>{setOptions(false); openMaterials()}}>{t('viewFiles')}</Action>
              <small>{t('attach')}</small>
            </div>}
          </div>
          <label className="sc-sr" htmlFor="sc-chat-question">{t('chatQuestion')}</label>
          <textarea ref={questionField} id="sc-chat-question" rows="1" aria-describedby={ready.length || materials.error ? undefined : 'sc-chat-status'} placeholder={t('askCourse')} value={question}
            onKeyDown={event=>{
              if (event.key==='Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229 &&
                  matchMedia('(pointer:fine)').matches && !submitBlocked && question.trim()) {
                event.preventDefault()
                if (!event.repeat) event.currentTarget.form.requestSubmit()
              }
            }}
            readOnly={composerLocked || retrying} onChange={event => editQuestion(event.target.value)} />
          <Action type="submit" primary disabled={submitBlocked || !question.trim()}
            aria-label={t(retrying ? 'retry' : 'send')}>
            <Glyph n={retrying?'replay':'send'}/>{retrying && t('retry')}
          </Action>
        </form>}
        {sending && <span className="sc-sr" role="status">{t('chatSending')}</span>}
      </div>}
    </section>
    <ChatSheet open={!!sheet} close={()=>setSheet('')} title={sheetTitle} closeLabel={t('close')} kind={sheet} trigger={sheetTrigger}>
      <div hidden={sheet!=='history'} className="sc-v3-history-state" data-state={historyPhase}>
        {historyPhase==='loading' ? <p role="status">{t('loading')}</p> :
         historyPhase==='denied' ? <p role="alert">{t(problem==='chatMissing'?'chatMissing':'denied')}</p> :
         historyPhase==='error' ? <><p role="alert">{t('chatHistoryUnavailable')}</p><Action onClick={retryHistory}>{t('retry')}</Action></> :
         history.length ? <nav aria-label={t('savedChats')} className="sc-v3-history-list">{history.map(row=>
          <a key={row.id} href={threadHref(courseId,row.id)} aria-current={active===row.id?'page':undefined}
            onClick={event=>{
              if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
              event.preventDefault();setSheet('');navigate(threadHref(courseId,row.id))
            }}><Glyph n="chat"/><bdi>{row.title || shortTitle(row.preview) || t('emptyTitle')}</bdi></a>)}</nav> :
          <p>{v('historyEmpty')}</p>}
      </div>
      <div className="sc-v3-settings-content" hidden={sheet==='history'}>
        {assistant.localOnly && <p role="status">{a('offlineLocalMode')}</p>}
        {!assistant.status && !assistant.checking && <p role="status">{v('unknownDetail')}</p>}
        <Action disabled={assistant.checking || assistant.write.pending || sending} onClick={assistant.recheck}>{v('refresh')}</Action>
        {(showEditor || messages && assistant.status?.consent.hasUnrevoked) && <AssistantPanel value={assistant} locale={locale} locked={!showEditor || composerLocked || retrying}/>}
        {!assistant.status?.qaOnly && assistant.active && selectedReady && assistant.selectedDoc?.status==='ready' && assistant.status?.recipients.length>0 &&
          <p className="sc-assistant-dispatch" dir="auto">
            {a('dispatch')}{' '}
            {assistant.status.recipients.map(({provider,operator})=>providerLabel[provider]+' · '+operator).join(' → ')}
          </p>}
        {showEditor && publicAxForgeEnabled && active && <AxForgePublicPanel key={active} client={client} thread={active}
          readyDocuments={ready}
          selectedDocumentId={selectedReady && assistant.selectedDoc?.status==='ready' ? assistant.selectedDoc.id : null}
          locale={locale} locked={composerLocked || retrying}
          renderSource={(citation,index)=><VerifiedSource client={client} citation={citation} t={t} number={index+1}
            documentTitle={titles.get(citation.document_id)} modal onDenied={()=>deny('denied')}/>}
          onReceipt={async (operation, receipt, signal)=>{
            const verified = await loadMessages(active, signal, {key:operation,receipt})
            signal.throwIfAborted()
            if (!verified.confirmed) throw new Error('Missing public assistant history receipt')
            remember(verified.rows,active)
          }}
          onCheck={async (operation,signal)=>{
            const verified=await loadMessages(active,signal,{key:operation})
            signal.throwIfAborted()
            if (!verified.confirmed) return false
            remember(verified.rows,active)
            return true
          }} />}
        {showEditor && !assistant.active && <>
            {upload && <Usage client={client} t={t} sending={sending}/>}
            <GroqPrivacy client={client} locale={locale} courseId={courseId} readyVersion={readyVersion} localOnly={assistant.localOnly}
              draftLocked={submitBlocked || retrying || !!pending || !!question.trim()}
              onChooseQuestion={value => {
                if (!slot.current || slot.current.intent || slot.current.text?.trim() ||
                    assistant.active || submitBlocked || retrying) return
                editQuestion(value)
                setSheet('')
                requestAnimationFrame(()=>questionField.current?.focus())
              }}/>
        </>}
      </div>
    </ChatSheet>
  </div>
}

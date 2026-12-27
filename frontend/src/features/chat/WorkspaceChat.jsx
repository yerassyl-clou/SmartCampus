import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {createPortal} from 'react-dom'
import {AnswerText,ChatSheet,CopyAnswer,v3text} from './ChatV3.jsx'
import {CompactAiBudget,AiBudgetDetails} from './ChatAiBudget.jsx'
import {budgetClock,budgetWindowCurrent,captureBudgetReceipt} from './budgetFreshness.js'
import {autoChoice,localChoice,statusFor} from './chatV3State.js'
import {openChatMode,promoteChatMode,mayShareChatMode,closeChatMode,chatModeChannel,matchesChatModeKey} from './chatModePreference.js'
import { Glyph } from '../../app/Glyph.jsx'
import { Action, Loading, Reader } from '../../app/components.jsx'
import { autoTurnsEnabled, geminiMainEnabled, geminiPrivacyEnabled, publicAxForgeEnabled, publicAxForgePrivacyEnabled, v2Routes } from '../../app/v2Routes.js'
import { assistantFailure, messageRow, sourceRow, threadRow, ordinaryGroqHelpQuestion } from './chatClient.js'
import {AssistantPanel, useAssistant} from './AssistantPanel.jsx'
import {GroqPrivacy} from './GroqPrivacy.jsx'
import {GeminiPrivacy} from './GeminiPrivacy.jsx'
import {useGeminiReadiness} from './useGeminiReadiness.js'
import {AxForgePublicPanel} from './AxForgePublicPanel.jsx'
import {AxForgePrivacyPanel} from './AxForgePrivacyPanel.jsx'
import {assistantLabel,providerLabel} from './assistantCopy.js'
import {PrivacyModeChoice,PrivacyPolicyLink,privacyMenuText} from '../auth/AIPrivacyMenu.jsx'
import {useUploadDraft} from '../documents/UploadDraft.jsx'
import './workspace-chat.css'
import './chat-v3.css'

// RC2 also persisted this provenance line. Preserve partial and safety warnings.
const localHeaders = [
  'From the course materials (local search, no external AI).',
  'По материалам курса (локальный поиск, без внешнего ИИ).',
  'Курс материалдарынан (жергілікті іздеу, сыртқы ЖИ қолданылмады).',
]
function displayAnswer(message) {
  if (message.role!=='assistant' || message.assistant || !message.citations?.length) return message.text
  const header=localHeaders.find(line=>message.text.startsWith(line+'\n'))
  return header ? message.text.slice(header.length+1) : message.text
}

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
  const [usageView, setUsage] = useState(undefined)
  const [attempt, retry] = useState(0)
  useEffect(() => {
    if (sending) {setUsage(undefined);return}
    let timer,expiry,watchdog,read,checkReceipt
    let alive=true
    function clearTimers() {
      clearTimeout(timer);clearTimeout(expiry);clearInterval(watchdog)
      checkReceipt=null
    }
    async function refresh() {
      if (!alive) return
      clearTimers()
      read?.abort()
      read = new AbortController()
      const { signal } = read
      setUsage(undefined)
      try {
        const next = await client.chatUsage({ signal })
        if (signal.aborted) return
        const receipt=captureBudgetReceipt(next),clock=budgetClock(receipt)
        if (!clock||!budgetWindowCurrent(next.resetsAt,receipt)) {setUsage(null);return}
        setUsage({...next,receipt})
        const at=Date.parse(next.resetsAt)
        checkReceipt=()=>{
          if (signal.aborted||!alive) return
          const current=budgetClock(receipt)
          if (!current) {clearTimers();setUsage(null)}
          else if (current.now>=at) {
            clearTimeout(expiry);clearInterval(watchdog);setUsage(null)
          }
        }
        expiry=setTimeout(checkReceipt,Math.ceil(Math.max(0,at-clock.now)))
        watchdog=setInterval(checkReceipt,1000)
        // Reuse the existing reset read, not a periodic network poll. An
        // expired/untrusted response above cannot schedule the same read.
        timer=setTimeout(refresh,Math.ceil(Math.max(0,at+100-clock.serverNow)))
      } catch {
        if (!signal.aborted) setUsage(null)
      }
    }
    function onVisibility(){if (!document.hidden) checkReceipt?.()}
    refresh()
    window.addEventListener('focus', refresh)
    document.addEventListener('visibilitychange',onVisibility)
    return () => {
      alive=false
      clearTimers()
      read?.abort()
      window.removeEventListener('focus', refresh)
      document.removeEventListener('visibilitychange',onVisibility)
    }
  }, [client, sending, attempt])
  const usage=usageView===undefined?undefined:usageView&&budgetWindowCurrent(usageView.resetsAt,usageView.receipt)?usageView:null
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
  upload, openMaterials, retryMaterials, setHasHistory, chatToolbar, preferenceUser}) {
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
  const [turnRevision, reviseTurn] = useState(0)
  const redrawTurn = () => reviseTurn(n=>n+1)
  const [refreshing, setRefreshing] = useState(false)
  const controller = useRef(null)
  const slot = useRef(null)
  const routeId = useRef(),newConversationIntent=useRef(false),initialEntry=useRef(true)
  const menu = useRef(null)
  const [sheet,setSheet] = useState('')
  const sheetTrigger=useRef(null), syllabusDisclosure=useRef(null), axDisclosure=useRef(null)
  useEffect(()=>{
    if(sheet!=='settings' && axDisclosure.current) axDisclosure.current.open=false
  },[sheet])
  const openSheet=(name,event)=>{sheetTrigger.current=event.currentTarget;setSheet(name)}
  const addButton = useRef(null)
  const [options, setOptions] = useState(false)
  const keyFor = id => courseId + '/' + (id ?? 'new')
  const lastKey = courseId + '/last'
  function editQuestion(text) {
    if (text!==ordinaryGroqHelpQuestion) slot.current.groqHelpDraft=false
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

  const [provisional,setProvisional] = useState(null)
  const [ordinaryExcerpt,setOrdinaryExcerpt] = useState(null)
  const [armedDrill,setArmedDrill] = useState(null)
  const usedDrills = useRef(new Set())
  // The slot survives URL promotion but changes on a real conversation switch.
  const turn = slot.current?.intent
  const pending = turn && !turn.terminal ? turn : null
  const retrying = !!pending && !sending
  const assistantProblem = turn?.issue?.assistant ? turn.issue.key : ''
  const titles=useMemo(()=>new Map(materials?.documents?.map(doc=>[doc.id,doc.title])),[materials?.documents])
  const readyVersion = JSON.stringify(ready.map(row=>[row.id,row.version,row.is_syllabus,row.title]).sort())
  const liveScope=useRef(null)
  const assistant = useAssistant({client,courseId,preferenceUser,thread:active,conversation:slot.current,readRows,readyVersion,readyDocuments:ready,
    pendingSourceId:pending?.fullSyllabus ? pending.input.document_id : undefined,
    pendingOrdinary:!!pending && !pending.autoCandidate && pending.fullSyllabus===false})
  const {sourcePin,sourceChanged}=assistant
  const localDocument=localChoice(ready,sourcePin,assistant.selectedDoc)
  const autoBuild=autoTurnsEnabled && assistant.status?.qaOnly!==true
  const autoReady=autoBuild && !assistant.checking
  // The choice belongs to this conversation's in-memory unsent draft.
  // It is not an inference about the question, nor a permission grant.
  const explicitFull=autoBuild && !assistant.scopeLocal && slot.current?.answerMode==='full'
  const autoCandidate=autoReady && !explicitFull
  const staleAutoSource=autoCandidate && sourceChanged
  // The primary Ready list remains authoritative while the secondary
  // assistant inventory is reloading. Never infer a substitute for a pin.
  const autoDocument=sourceChanged?'':autoChoice(ready,assistant.active,
    assistant.eligible(assistant.selectedDoc)?assistant.selectedDoc:null,sourcePin)
  liveScope.current={requested,ready,readyVersion,sourcePin,sourceChanged}
  const autoProbe=slot.current?.autoProbe
  const autoReadbackSettled=autoProbe?.id===active && autoProbe.settled===true
  // Recover any earlier Auto receipt independent of the next chosen
  // namespace. A failed read is not proof that no prior turn exists.
  const autoHydrating=autoReady && !!active && !pending && !autoReadbackSettled
  const autoReadbackFailed=autoReady && !!active && !pending && autoReadbackSettled && autoProbe.failed===true
  // Independent Gemini readiness is not the full-syllabus recipient-set
  // status. Bind the informational read to the verified current scope.
  const geminiScope=useMemo(()=>({client,courseId,preferenceUser,thread:active,conversation:slot.current}),[client,courseId,preferenceUser,active,slot.current])
  const geminiCanCheck=!!slot.current && geminiMainEnabled && autoReady && !!assistant.status &&
    assistant.status.qaOnly!==true && (active?autoReadbackSettled&&autoProbe.enabled===true&&(!requested||active===requested):requested===null)
  const gemini=useGeminiReadiness({client,scope:geminiScope,discover:geminiCanCheck&&(sheet==='settings'||!assistant.scopeLocal&&!explicitFull),
    visible:sheet==='settings',suspended:sending||autoHydrating||assistant.checking})
  const cfAutoMayShare=!!assistant.status?.available && assistant.status.consent.current && assistant.active && !assistant.localOnly
  const geminiAutoMayShare=geminiCanCheck && !assistant.scopeLocal && !explicitFull && gemini.current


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
  }, [messages,provisional,problem,turnRevision])

  async function loadMessages(id, signal, operation) {
    // A successful HTTP envelope is not a receipt. The key belongs to
    // one send, and an acknowledgement is meaningful only on its own page.
    let acknowledged
    const rows = await readRows(async options => {
      const response = await client.listMessages(id, {...options, idempotencyKey:operation?.auto?undefined:operation?.key})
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
    const confirmed = rows.some(row=>row.role==='assistant' && row.id===(acknowledged ?? receipt)) &&
      (!operation?.auto || rows.some(row=>row.role==='user' && row.id===operation.userReceipt))
    if (receipt && !confirmed) throw new Error('Missing receipt')
    return {rows,confirmed}
  }

  function confirm(entry, operation) {
    if (slot.current!==entry || !operation || entry.intent!==operation) return
    setProvisional(null)
    setOrdinaryExcerpt(null)
    entry.intent = null
    // The current text is a different draft, even if it is identical.
    redrawTurn()
    setProblem('')
  }

  function noteTurn(operation,key,assistant=false,{terminal=false,status=false}={}) {
    operation.issue={key,assistant,status}
    operation.terminal=terminal
    redrawTurn()
  }

  function dismissTurn(entry,operation) {
    if (slot.current!==entry || entry.intent!==operation || operation.running || entry.reading) return
    entry.intent=null
    if (operation.autoId) entry.dismissedAutoId=operation.autoId
    setProvisional(null)
    setOrdinaryExcerpt(null)
    // Dismiss is only a local UI action; a possibly sent request remains on the server.
    redrawTurn()
    requestAnimationFrame(()=>questionField.current?.focus({preventScroll:true}))
  }

  function remember(rows, id) {
    const first = rows.find(row=>row.role==='user')
    if (first) setHistory(previous=>previous.map(row=>row.id===id ? {...row,preview:first.text} : row))
    setMessages(rows)
  }

  // A canonical URL promotion belongs to the running operation. Only a real
  // conversation switch should cancel it and read a different transcript.
  useEffect(()=>()=>{closeChatMode(slot.current);controller.current?.abort()},[])
  useEffect(()=>{setSheet('')},[courseId,requested])
  useEffect(() => {
    if (requested === routeId.current && controller.current && !controller.current.signal.aborted) return
    const explicitlyFresh=requested===null && newConversationIntent.current
    newConversationIntent.current=false
    closeChatMode(slot.current)
    controller.current?.abort()
    const scope = new AbortController()
    const {signal} = scope
    controller.current = scope
    routeId.current = requested
    setHistoryPhase('loading')
    setHistory([])
    setMessages(null)
    setProvisional(null)
    setOrdinaryExcerpt(null)
    setProblem('')
    setOptions(false)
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
      const existed=draftRef.current.has(keyFor(id))
      const entry = draftRef.current.get(keyFor(id)) ?? {text:''}
      const firstDocumentEntry=initialEntry.current&&!existed
      initialEntry.current=false
      // A restored thread without a verified in-memory opt-in stays local.
      // A reload/back-forward into an unsaved draft is not a fresh entry.
      const navType=performance.getEntriesByType?.('navigation')?.[0]?.type
      openChatMode(entry,preferenceUser,courseId,id,!id && (explicitlyFresh || firstDocumentEntry&&navType==='navigate'))
      draftRef.current.set(keyFor(id),entry)
      slot.current = entry
      setActive(id)
      if (id) draftRef.current.set(lastKey,id)
      if (id && !requested) promote(id)
      const operation=entry.intent
      const result = id ? await loadMessages(id, signal, operation) : {rows:[]}
      signal.throwIfAborted()
      if (result.confirmed) confirm(entry,operation)
      else if (operation && !operation.issue && !operation.terminal) {
        noteTurn(operation,operation.dispatched ?
          (operation.fullSyllabus ? 'pending' : 'sendPending') : 'chatCreateFailed',
          operation.dispatched && operation.fullSyllabus)
      }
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
  }, [client, courseId, requested, attempt, preferenceUser])

  useEffect(()=>{
    const close=entry=>{
      if (!entry?.chatMode) return
      closeChatMode(entry)
      entry.answerMode='auto'
      entry.groqHelpDraft=false
      redrawTurn()
    }
    const sync=event=>{
      const entry=slot.current
      if (!entry?.chatMode || (event.key!==null && !matchesChatModeKey(entry,event.key))) return
      // A queued restrictive event must close the live grant even when a
      // later removal has already happened. Removal never grants access.
      if (event.key===null || event.newValue!==null) close(entry)
    }
    const restored=event=>{if(event.persisted)close(slot.current)}
    let channel
    try {
      channel=new BroadcastChannel(chatModeChannel)
      channel.onmessage=event=>{
        const entry=slot.current
        if(event.data?.local===true && entry?.chatMode?.key && event.data.key===entry.chatMode.key) close(entry)
      }
    } catch { /* storage events remain available when storage writes work */ }
    window.addEventListener('storage',sync)
    window.addEventListener('pageshow',restored)
    return ()=>{window.removeEventListener('storage',sync);window.removeEventListener('pageshow',restored);channel?.close()}
  },[client,courseId,preferenceUser])

  function probeAuto(entry,id,signal) {
    const known=entry.autoProbe
    if (known?.id===id && known.pending) return known.pending
    if (known?.id===id && known.settled && !known.failed) return Promise.resolve({enabled:known.enabled,items:known.items??[]})
    const checkSignal=AbortSignal.any([signal,AbortSignal.timeout(4500)])
    const probe=entry.autoProbe={id,settled:false}
    probe.pending=client.listAutoTurns(id,{signal:checkSignal}).catch(error=>{
      // Old/disabled APIs are distinguishable from network uncertainty. A
      // mixed-version submission below can only fall back to local-only.
      if (error.status===404 && ['http','not_found','resource_missing','auto_turns_disabled'].includes(error.code))
        return {enabled:false,items:[]}
      throw error
    }).then(result=>{
      probe.enabled=result.enabled
      probe.items=result.items
      return result
    },error=>{
      probe.failed=true
      throw error
    }).finally(()=>{
      probe.settled=true
      probe.pending=null
      if (!signal.aborted && slot.current===entry) redrawTurn()
    })
    return probe.pending
  }

  useEffect(()=>{
    if (!autoReady || !active || !slot.current || !controller.current) return
    const entry=slot.current,{signal}=controller.current
    let live=true
    void probeAuto(entry,active,signal).then(result=>{
      if (!live || signal.aborted || slot.current!==entry) return
      if (entry.intent && !entry.intent.terminal) return
      const rows=result.items.filter(row=>row.id!==entry.dismissedAutoId)
      if (entry.autoProbe?.id===active) entry.autoProbe.items=[]
      // An unresolved server turn also takes priority over a terminal
      // client bubble. Do not hide an outstanding Auto receipt by picking
      // full-syllabus mode while hydrating the conversation.
      const row=rows.find(item=>['generating','uncertain'].includes(item.state))??(!entry.intent?rows[0]:null)
      if (!row) return
      // Recovered question text is an authorised, no-store server response,
      // not a locally persisted draft or a match by text/approximate time.
      const operation=entry.intent={
        key:row.id,autoId:row.id,auto:true,autoCandidate:true,dispatched:true,autoRoute:row.route,
        input:Object.freeze({question:row.question,locale:row.locale}),
      }
      applyAutoIssue(operation,row)
    }).catch(error=>{
      if (live && !signal.aborted && slot.current===entry && [401,403].includes(error.status)) deny('denied')
    })
    return ()=>{live=false}
  },[client,courseId,active,autoReady,!!pending])

  function applyAutoIssue(operation,row) {
    if (row.state==='generating') {
      return noteTurn(operation,row.route==='external'?'autoGenerating':'autoSearching',false,{status:true})
    }
    if (row.state==='uncertain') return noteTurn(operation,'sendPending')
    const hints={auto_source_ambiguous:'autoChooseSource',auto_source_conflict:'autoConflict',
      auto_source_missing:'autoSourceMissing',auto_no_evidence:'autoNoEvidence',auto_busy:'autoBusy',
      assistant_invalid_output:'autoInvalidOutput',auto_turns_disabled:'autoUnavailable'}
    // local_only is a next action. Preserve the server's reason (quota,
    // consent, busy, etc.) instead of collapsing it to a generic outage.
    const hint=hints[row.errorCode]??({choose_source:'autoChooseSource',wait_source:'autoWaitSource'})[row.nextAction]
    // A frozen/receipted source or a sole ready material cannot be solved
    // by telling the student to choose between unavailable alternatives.
    // Do not rebind the accepted turn or repeat the request.
    const hasSource=!!(operation.autoInput?.document_id || row.documentId)
    const display=hasSource && hint==='autoChooseSource' ? 'autoSourceUnresolved' :
      hasSource && hint==='autoNoEvidence' ? 'autoSelectedNoEvidence' : hint
    if (display) return noteTurn(operation,display,false,{terminal:true})
    const typed=({upload_original:'unverifiedSource',grant_consent:'needConsent'})[row.nextAction] ??
      assistantFailure({status:409,code:row.errorCode}).key
    return noteTurn(operation,typed,true,{terminal:true})
  }

  async function acceptAutoRow(entry,operation,id,row,signal) {
    if (signal.aborted || slot.current!==entry || entry.intent!==operation) return
    if (operation.autoId && operation.autoId!==row.id) throw new Error('Auto turn receipt changed')
    operation.autoId=row.id
    operation.autoRoute=row.route
    if (row.state==='completed') {
      operation.receipt=row.assistantId
      operation.userReceipt=row.userId
      await refreshHistory(id)
    } else if (row.state==='rejected' && row.question===null && row.errorCode==='resource_missing') {
      const oldIds=new Set([operation.receipt,operation.userReceipt].filter(Boolean))
      operation.input=Object.freeze({question:null,locale:row.locale})
      operation.autoInput=undefined
      operation.receipt=null
      operation.userReceipt=null
      if (oldIds.size) setMessages(previous=>previous?.filter(message=>!oldIds.has(message.id))??previous)
      noteTurn(operation,'autoResultRemoved',false,{terminal:true})
      await refreshHistory(id)
    } else applyAutoIssue(operation,row)
  }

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
    setOrdinaryExcerpt(null)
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
    if (!entry || entry.reading || !id) return
    const {signal} = controller.current
    const operation=entry.intent
    entry.reading = true
    setRefreshing(true)
    setHistoryPhase('loading')
    setProblem('')
    try {
      const {rows,confirmed} = await loadMessages(id, signal, operation)
      if (confirmed) confirm(entry,operation)
      else if (operation && !operation.terminal) {
        noteTurn(operation,operation.fullSyllabus?'pending':'sendPending',operation.fullSyllabus)
      }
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

  async function recoverLocal(entry,operation,id,signal,{observing=false,readOnly=false}={}) {
    // Readback and the one separately authorised local answer use the same
    // original key. The explicit status control never calls a POST.
    if (!observing) noteTurn(operation,'localChecking',true,{status:true})
    const live=()=>!signal.aborted && slot.current===entry && entry.intent===operation
    for (const delay of observing || readOnly ? [0] : [0,350,750,1400]) {
      if (delay) await new Promise(resolve=>setTimeout(resolve,delay))
      if (!live()) return
      let status
      const checkSignal=AbortSignal.any([signal,AbortSignal.timeout(3000)])
      try {
        const checked=await loadMessages(id,checkSignal,operation)
        if (!live()) return
        if (checked.confirmed) confirm(entry,operation)
        remember(checked.rows,id)
        if (checked.confirmed) return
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
        return noteTurn(operation,operation.localFailure,true,{terminal:true})
      }
      if (status.state!=='ready' || operation.localDispatched) continue
      if (!ready.some(row=>row.id===operation.input.document_id && row.version===operation.version)) {
        operation.localFailure='localUnavailable'
        return noteTurn(operation,operation.localFailure,true,{terminal:true})
      }
      if (readOnly) {
        operation.localReady=true
        return noteTurn(operation,'localReady',false,{status:true})
      }
      // One automatic local action per stable original key. If its ACK is
      // lost, subsequent iterations only read the same original state.
      setProvisional(null)
      operation.localReady=false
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
        if (operation.localFailure) return noteTurn(operation,operation.localFailure,true,{terminal:true})
      }
    }
    if (!live() || observing) return
    operation.localReady=false
    if (operation.budgetDenied && !operation.localDispatched) {
      // A typed personal-budget denial is pre-wire. The lookup did not
      // authorise a local write, so don't represent it as unknown delivery.
      return noteTurn(operation,'personalBudgetLimit',true,{terminal:true})
    }
    noteTurn(operation,operation.localDispatched?'localRetry':'pending',true)
    if (readOnly || !operation.provisionalEligible || operation.provisionalDispatched || operation.localDispatched ||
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
    // Bounded foreground-only reconciliation of the same key. A temporary
    // excerpt is never inserted in the conversation or draft store.
    void (async ()=>{
      const expiry=AbortSignal.timeout(55000)
      for (const delay of [2000,4000,8000,15000,20000]) {
        await new Promise(resolve=>setTimeout(resolve,delay))
        if (!live() || expiry.aborted || epoch!==assistant.consentEpoch.current ||
            operation.receipt || operation.localFailure) break
        if (operation.running || entry.reading) continue
        operation.running=true
        try { await recoverLocal(entry,operation,id,AbortSignal.any([signal,expiry]),{observing:true}) }
        catch { /* Do not retry the provider. */ }
        finally { operation.running=false; if (live()) redrawTurn() }
      }
      setProvisional(previous=>previous?.key===operation.key ? null : previous)
    })()
  }

  function showOrdinaryExcerpt(entry,operation,id,excerpt) {
    if (slot.current!==entry || entry.intent!==operation || operation.fullSyllabus || operation.auto) return false
    const doc=ready.find(row=>row.id===excerpt.citations[0].document_id)
    if (!doc) return false
    operation.observeGroq=true
    setOrdinaryExcerpt({...excerpt,thread:id,key:operation.key,version:doc.version})
    setProblem('')
    noteTurn(operation,'sendPending')
    return true
  }

  async function observeOrdinary(entry,operation,id,signal) {
    operation.observeGroq=true
    try {
      const {rows,confirmed}=await loadMessages(id,signal,operation)
      if (signal.aborted || slot.current!==entry || entry.intent!==operation) return
      remember(rows,id)
      if (confirmed) return confirm(entry,operation)
    } catch (error) {
      if (signal.aborted) return
      if (accessProblem(error)) return deny(accessProblem(error))
    }
    try {
      const excerpt=await client.ordinaryGroqLocalExcerpt(id,{signal,idempotencyKey:operation.key})
      if (!signal.aborted && showOrdinaryExcerpt(entry,operation,id,excerpt)) return
    } catch (error) {
      if (signal.aborted) return
      const access=accessProblem(error)
      if (access && error.status!==404) return deny(access)
    }
    if (!signal.aborted && entry.intent===operation) {
      setOrdinaryExcerpt(null)
      noteTurn(operation,'sendPending')
    }
  }

  async function checkTurn({finishLocal=false}={}) {
    const entry=slot.current, operation=entry?.intent, id=active
    const signal=controller.current?.signal
    if (!id || !signal || signal.aborted || !operation || operation.terminal ||
        operation.running || entry.reading || !operation.dispatched) return
    if (finishLocal && !operation.localReady) return
    operation.running=true
    setSending(true)
    try {
      if (operation.auto) {
        try {
          const lookup=operation.autoId ? {turnId:operation.autoId} : {idempotencyKey:operation.key}
          const row=await client.readAutoTurn(id,{...lookup,signal})
          await acceptAutoRow(entry,operation,id,row,signal)
        } catch(error) {
          if (signal.aborted || slot.current!==entry || entry.intent!==operation) return
          if ([401,403].includes(error.status)) return deny('denied')
          noteTurn(operation,'sendPending')
        }
      } else if (operation.observeGroq && !operation.receipt) {
        await observeOrdinary(entry,operation,id,signal)
      } else if (operation.localFallback && !operation.receipt) {
        await recoverLocal(entry,operation,id,signal,{readOnly:!finishLocal})
      } else {
        await refreshHistory(id)
      }
    } finally {
      operation.running=false
      if (!signal.aborted && slot.current===entry) setSending(false)
    }
  }

  function chooseAnswerMode(value) {
    const entry=slot.current
    if (!entry || entry.reading || !autoBuild || assistant.checking || assistant.write.pending ||
        composerLocked || pending || autoHydrating || !['auto','full','local'].includes(value)) return
    if (value==='local') {
      chooseLocalAnswerMode()
      assistant.choose({active:false,includeRecent:false})
      return
    }
    if (assistant.scopeLocal && !externalModeAvailable) return
    if (value==='full' && (!assistant.status?.available || assistant.write.revokedRequested)) return
    entry.groqHelpDraft=false
    entry.answerMode=value
    assistant.choose(value==='full' || assistant.scopeLocal ? {active:true,includeRecent:false} : {includeRecent:false})
    redrawTurn()
  }

  function chooseLocalAnswerMode() {
    // Explicit privacy/ordinary-mode action changes only the next draft;
    // a running or accepted operation keeps its frozen namespace.
    if (slot.current) {
      slot.current.groqHelpDraft=false
      slot.current.answerMode='auto'
      redrawTurn()
    }
  }

  function send(event) {
    event.preventDefault()
    const entry=slot.current
    if (!entry || entry.intent?.running || entry.reading || submitBlocked || !controller.current) return
    const draftText=entry.text
    const text=draftText.trim()
    if (!text || [...text].length>600 ||
        [...text].some(char=>/[\p{Cc}\p{Cs}\u202a-\u202e\u2066-\u2069]/u.test(char) && !['\n','\t'].includes(char))) {
      setProblem('chatInvalidQuestion')
      return
    }
    const {signal}=controller.current
    if (signal.aborted || assistant.resolvingDefault || (entry.intent && !entry.intent.terminal)) return
    // Freeze the user's explicit route selection before the first await.
    // No text inspection, and no Auto response can trigger a legacy send.
    const mayShare=mayShareChatMode(entry,preferenceUser,courseId,active)
    if (!mayShare && (entry.groqHelpDraft || autoBuild && entry.answerMode==='full')) {
      entry.groqHelpDraft=false
      entry.answerMode='auto'
      redrawTurn()
      return
    }
    const groqHelp=mayShare && entry.groqHelpDraft===true && locale==='en' && text===ordinaryGroqHelpQuestion && !assistant.status?.qaOnly
    const selectedFull=mayShare && !groqHelp && autoBuild && entry.answerMode==='full'
    const sendAuto=!groqHelp && autoReady && !selectedFull
    const fullSyllabus=mayShare && !groqHelp && (selectedFull || (!autoBuild && assistant.active))
    if (autoBuild && active) {
      const probe=entry.autoProbe
      if (!probe?.settled || probe.failed || probe.id!==active ||
          probe.items?.some(row=>row.id!==entry.dismissedAutoId && ['generating','uncertain'].includes(row.state))) return
    }
    if (autoBuild && !groqHelp && !sendAuto && !selectedFull) return
    if (fullSyllabus && (!selectedReady || !assistant.canSend)) return
    if (assistant.status?.qaOnly && (!fullSyllabus || !drillKey || usedDrills.current.has(drillKey))) return
    // All required inputs and both keys exist before the first await. The
    // composer owns a separate ref-backed draft that a receipt cannot clear.
    if (sendAuto && (sourceChanged || (sourcePin && autoDocument!==sourcePin.id))) return
    const autoSource=autoDocument||undefined
    // Auto admission is decided by the server per recipient (including
    // independently consented Gemini); a missing syllabus consent is not a
    // blanket provider veto. A scoped Local choice is always a hard veto.
    const autoLocal=!mayShare || !assistant.status || !(cfAutoMayShare||geminiAutoMayShare) || assistant.write.revokedRequested || !!assistant.write.pending
    const operation=entry.intent={
      threadKey:crypto.randomUUID(),key:drillKey??crypto.randomUUID(),fullSyllabus,autoCandidate:sendAuto,ordinaryGroqHelp:groqHelp,
      modeGrant:mayShare?entry.chatMode.grant:null,
      autoMayShare:sendAuto && !autoLocal,
      localReason:sendAuto && autoLocal ? (!mayShare ? 'scopeLocalModeHelp' :
        !assistant.status ? 'unknown' : !assistant.status.available ? 'offlineLocalMode' :
        !assistant.status.consent.current ? 'consent' : null) : null,
      geminiRequired:sendAuto && !autoLocal && !cfAutoMayShare && geminiAutoMayShare,
      sourcePin:sendAuto?sourcePin:undefined,
      autoSourceVersion:sendAuto&&autoSource?ready.find(row=>row.id===autoSource)?.version:undefined,
      autoReadyVersion:sendAuto?readyVersion:undefined,
      autoInput:sendAuto ? Object.freeze({question:text,locale,
        ...(autoSource?{document_id:autoSource}:{}),local_only:!!autoLocal,
        include_recent_context:!autoLocal && cfAutoMayShare && assistant.status?.followUp===true &&
          assistant.status.consent.current && assistant.status.consent.recent && assistant.includeRecent,
      }) : undefined,
      notice:fullSyllabus ? assistant.status.noticeVersion : undefined,
      version:fullSyllabus ? assistant.selectedDoc.version : undefined,
      input:Object.freeze(fullSyllabus ? {
        question:text,locale,document_id:assistant.selectedDoc.id,
        include_recent_context:assistant.status.followUp && assistant.status.consent.recent && assistant.includeRecent,
      } : {question:text,locale,...(!groqHelp && (sendAuto || !mayShare || assistant.localOnly) ?
        {local_only:true,...(sendAuto && autoSource ? {local_document_id:autoSource} :
          localDocument ? {local_document_id:localDocument} : {})} : {})}),
    }
    if (drillKey) {
      usedDrills.current.add(drillKey)
      setArmedDrill(null)
    }
    setProvisional(null)
    setOrdinaryExcerpt(null)
    entry.groqHelpDraft=false
    if (entry.text===draftText) editQuestion('')
    follow.current=true
    redrawTurn()
    if ((fullSyllabus || sendAuto) && assistant.includeRecent) assistant.choose({includeRecent:false})
    void dispatchTurn(entry,operation,signal)
  }

  function retryBeforeDispatch() {
    const entry=slot.current, operation=entry?.intent, signal=controller.current?.signal
    if (!operation || operation.terminal || operation.running || operation.dispatched || entry.reading ||
        !signal || signal.aborted || composerLocked ||
        (operation.fullSyllabus && (!selectedReady || !assistantRetryAllowed))) return
    void dispatchTurn(entry,operation,signal)
  }

  async function dispatchTurn(entry,operation,signal) {
    if (entry.intent!==operation || operation.running || operation.dispatched || signal.aborted) return
    const {fullSyllabus}=operation, consentEpoch=assistant.consentEpoch.current
    operation.running=true
    operation.issue=null
    redrawTurn()
    setSending(true)
    setProblem('')
    let id=active
    const mayCallExternal=fullSyllabus || operation.autoMayShare ||
      (!operation.autoCandidate && operation.input.local_only!==true)
    const checkModeBeforeWire=()=>{
      if(signal.aborted||controller.current?.signal!==signal||slot.current!==entry||entry.intent!==operation||operation.dispatched||
          (requested?liveScope.current.requested!==requested:liveScope.current.requested&&liveScope.current.requested!==id))
        throw Object.assign(new Error('Question scope changed before dispatch'),{code:'mode_local_hold'})
      if (mayCallExternal && !mayShareChatMode(entry,preferenceUser,courseId,id,operation.modeGrant))
        throw Object.assign(new Error('Scoped mode changed before dispatch'),{code:'mode_local_hold'})
      if ((fullSyllabus||operation.autoMayShare) && consentEpoch!==assistant.consentEpoch.current)
        throw Object.assign(new Error('Consent changed before dispatch'),{code:'mode_consent_hold'})
    }
    const beforeDispatch=({geminiLocalFallback=false}={})=>{
      checkModeBeforeWire()
      if(operation.autoCandidate){
        const live=liveScope.current
        if(live.sourceChanged || live.sourcePin!==operation.sourcePin ||
            (!operation.sourcePin && operation.autoReadyVersion!==live.readyVersion) ||
            operation.autoInput?.document_id && !live.ready.some(row=>
            row.id===operation.autoInput.document_id&&row.version===operation.autoSourceVersion))
          throw Object.assign(new Error('Source changed before local dispatch'),{code:'mode_source_hold'})
      }
      if(geminiLocalFallback){
        operation.autoRoute='local'
        noteTurn(operation,'geminiLocalFallback',true,{status:true})
      }
      operation.dispatched=true
    }
    try {
      if (mayCallExternal && !mayShareChatMode(entry,preferenceUser,courseId,id,operation.modeGrant)) return noteTurn(operation,'modeLocalHold',true,{terminal:true})
      if (!id) {
        // Reuse only our idempotent thread-creation key. No question POST
        // has begun, and another conversation is never guessed from history.
        const {data}=await client.createThread(courseId,{signal,idempotencyKey:operation.threadKey})
        signal.throwIfAborted()
        const row=threadRow(data,courseId)
        id=row.id
        promoteChatMode(entry,preferenceUser,courseId,id)
        draftRef.current.delete(keyFor(null))
        draftRef.current.set(keyFor(id),entry)
        setActive(id)
        draftRef.current.set(lastKey,id)
        setHistory(previous=>[row,...previous.filter(item=>item.id!==id)])
        setHasHistory(true)
        promote(id)
      }
      signal.throwIfAborted()
      // A preference change before the first wire dispatch closes the
      // external operation; a dispatched/accepted key is only observed.
      // Revocation remains possible while a new thread is being created.
      if ((fullSyllabus || operation.autoMayShare) && consentEpoch!==assistant.consentEpoch.current) {
        noteTurn(operation,'needConsent',true,{terminal:true})
        return
      }
      if (mayCallExternal && !mayShareChatMode(entry,preferenceUser,courseId,id,operation.modeGrant)) return noteTurn(operation,'modeLocalHold',true,{terminal:true})
      if (operation.autoCandidate) {
        let verified
        try {
          verified=await probeAuto(entry,id,signal)
        } catch (error) {
          if (signal.aborted) return
          if ([401,403].includes(error.status)) return deny('denied')
          return noteTurn(operation,'autoUnavailable',false,{terminal:true})
        }
        signal.throwIfAborted()
        if (operation.autoMayShare && consentEpoch!==assistant.consentEpoch.current) {
          return noteTurn(operation,'needConsent',true,{terminal:true})
        }
        if (operation.autoMayShare && !mayShareChatMode(entry,preferenceUser,courseId,id,operation.modeGrant)) return noteTurn(operation,'modeLocalHold',true,{terminal:true})
        if (verified.enabled) {
          // Pin the namespace before invoking its POST. Neither an HTTP
          // error nor missing readback may retry or switch to legacy.
          operation.auto=true
          const row=await client.sendAutoTurn(id,operation.autoInput,{signal,idempotencyKey:operation.key,beforeDispatch,
            beforePreflight:checkModeBeforeWire,geminiRequired:operation.geminiRequired===true})
          await acceptAutoRow(entry,operation,id,row,signal)
          return
        }
        // Feature off/older API before any Auto attempt: the already-frozen
        // legacy input is explicitly local-only. Never use ordinary Groq.
      }
      const options={signal,idempotencyKey:operation.key,beforeDispatch}
      const response=await (fullSyllabus ? client.sendAssistantMessage(id,operation.input,options)
        : client.sendMessage(id,operation.input,options))
      signal.throwIfAborted()
      if (!fullSyllabus && response.data?.status==='ordinary_groq_provisional_excerpt') {
        if (!showOrdinaryExcerpt(entry,operation,id,response.data)) throw new Error('Unavailable local excerpt')
        return
      }
      const receipt=messageRow(response.data)
      if (receipt.role!=='assistant') throw new Error('Invalid receipt')
      operation.receipt=receipt.id
      await refreshHistory(id)
    } catch (error) {
      if (signal.aborted) return
      if (!operation.dispatched && error?.code==='mode_source_hold') {
        // Keep a newer draft intact if the user typed during thread creation.
        if (entry===slot.current && !entry.text) editQuestion(operation.input.question)
        return noteTurn(operation,'autoChangedSource',false,{terminal:true})
      }
      if (!operation.dispatched && ['mode_local_hold','mode_consent_hold','gemini_preflight_unavailable'].includes(error?.code))
        return noteTurn(operation,error.code==='mode_local_hold'?'modeLocalHold':error.code==='gemini_preflight_unavailable'?'geminiPreflightHold':'needConsent',true,{terminal:true})
      const access=accessProblem(error)
      if (operation.auto) {
        if ([401,403].includes(error.status)) return deny('denied')
        if (error.code==='auto_turns_disabled') return noteTurn(operation,'autoUnavailable',false,{terminal:true})
        if (error.status===429 && error.code==='chat_rate_limit')
          return noteTurn(operation,'chatSlow',false,{terminal:true})
        if (error.status===429 && error.code==='auto_busy')
          return noteTurn(operation,'autoBusy',false,{terminal:true})
        if ([400,409,422,429].includes(error.status) && ['invalid_input','invalid-input','invalid_request',
          'idempotency_conflict','operation_conflict','assistant_personal_budget_limit',
          'assistant_consent_required','text_incomplete'].includes(error.code)) {
          return noteTurn(operation,error.code==='idempotency_conflict'?'changed':assistantFailure(error).key,
            true,{terminal:true})
        }
        return noteTurn(operation,'sendPending')
      }
      if (access && (!fullSyllabus || !operation.dispatched || error.status!==404)) return deny(access)
      const outcome=fullSyllabus && operation.dispatched ? assistantFailure(error) : null
      const provider=providerErrors.has(error.code)
      const uncertain=outcome ? outcome.retry : !provider && (!error.status || error.status>=500 ||
        error.status===408 || error.code==='protocol' || error.code==='send_pending')
      const eligibleForReadback=['assistant_delivery_uncertain','assistant_invalid_output','assistant_unavailable',
        'assistant_busy','assistant_rate_limit','assistant_daily_limit','assistant_personal_budget_limit',
        'assistant_provider_limit','assistant_provider_minute_limit','assistant_provider_daily_limit'].includes(error.code)
      if (fullSyllabus && id && operation.dispatched && (uncertain || eligibleForReadback)) {
        operation.localFallback=true
        operation.originalIssue=outcome?.key
        operation.budgetDenied=error.status===429 && error.code==='assistant_personal_budget_limit'
        operation.provisionalEligible=error?.name==='TimeoutError' ||
          (!error.status && ['network','protocol'].includes(error.code)) ||
          ([503,504].includes(error.status) && ['http','protocol','assistant_unavailable','assistant_timeout'].includes(error.code))
        await recoverLocal(entry,operation,id,signal)
        return
      }
      if (!fullSyllabus && id && operation.dispatched && operation.input.locale==='en' &&
          operation.input.question===ordinaryGroqHelpQuestion && !operation.input.local_only &&
          (uncertain || provider)) {
        await observeOrdinary(entry,operation,id,signal)
        return
      }
      if (uncertain && id && operation.dispatched) {
        try {
          const {rows,confirmed}=await loadMessages(id,signal,operation)
          if (confirmed) confirm(entry,operation)
          remember(rows,id)
          if (confirmed) return
        } catch (readError) {
          if (signal.aborted) return
          if (accessProblem(readError)) return deny(accessProblem(readError))
        }
      }
      if (outcome) {
        noteTurn(operation,outcome.key,true,{terminal:!uncertain})
        if (outcome.key==='changed') assistant.clearDocs()
        return
      }
      noteTurn(operation,error.code==='provider_privacy_revoked'?'groqPrivacyRevoked':
        error.code==='chat_rate_limit'?'chatSlow':error.code==='chat_limit'?'chatAiLimit':
        error.status===429?'chatLimit':!id?'chatCreateFailed':provider?'chatProviderUnavailable':
          uncertain?'sendPending':'chatSendFailed',false,{terminal:!uncertain})
    } finally {
      operation.running=false
      if (!signal.aborted) {
        setSending(false)
        if (operation.dispatched && (fullSyllabus || operation.auto && operation.autoRoute!=='local')) assistant.recheck()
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
  const showProvisional=provisional && provisional.key===pending?.key && !pending?.receipt &&
    !pending?.localFailure && provisional.thread===active && assistant.status?.consent.current===true &&
    provisional.notice===assistant.status.noticeVersion && !assistant.write.revokedRequested &&
    ready.some(row=>row.id===provisional.document && row.version===provisional.version)
  const showOrdinary=ordinaryExcerpt && ordinaryExcerpt.thread===active && ordinaryExcerpt.key===pending?.key &&
    pending?.observeGroq && !pending.receipt &&
    ready.some(row=>row.id===ordinaryExcerpt.citations[0].document_id && row.version===ordinaryExcerpt.version)
  const plan = assistant.status?.qaRecovery
  const scopedDrill = assistant.status?.qaOnly && assistant.canSend && locale==='en' &&
    plan?.thread===active && plan?.course===courseId && plan?.document===assistant.selectedDoc?.id ? plan : null
  const drillKey = scopedDrill && armedDrill && armedDrill.conversation===slot.current &&
    armedDrill.notice===assistant.status.noticeVersion && armedDrill.epoch===assistant.consentEpoch.current &&
    armedDrill.version===assistant.selectedDoc.version && scopedDrill.operations[armedDrill.mode]===armedDrill.key &&
    question.trim()===scopedDrill.question && !usedDrills.current.has(armedDrill.key) ? armedDrill.key : null
  const submitBlocked = staleAutoSource || !ready.length || composerLocked ||
    (assistant.status?.qaOnly && !pending && !drillKey) ||
    !!pending || autoHydrating || autoReadbackFailed || (autoBuild && assistant.checking) ||
    assistant.resolvingDefault || (!autoCandidate && (explicitFull || assistant.active) && (!assistant.canSend || !selectedReady))
  const a = key=>assistantLabel(locale,key)

  const waiting = materials?.documents?.filter(row=>row.status!=='ready') ?? []
  const hasFailed = waiting.some(row=>row.status==='failed')
  const hasPartial = waiting.some(row=>row.status==='failed' && row.partial_ocr)
  const processing = waiting.some(row=>row.status==='processing') || draft.progress !== null
  const empty = materials?.documents?.length===0 && draft.progress === null && !draft.status && !active && !question && !turn
  const attaching = draft.expanded==='chat' && !draft.transfer.current
  const adding = !attaching && !!(draft.file || draft.problem || draft.automatic.current)
  const first = !!messages && (empty || (waiting.length > 0 && !hasFailed && !processing && !ready.length && !active && !question))
  const showEditor = messages && materials && !empty && (!materials.error || !!active || !!question || !!turn)
  const v=key=>v3text(locale,key)
  const undeclaredReady=ready.length>0 && ready.every(row=>row.is_syllabus===false)
  const sourceBadge=row=>row?.is_syllabus===true?v('sourceSyllabus'):row?.is_syllabus===false?v('sourceMaterial'):null
  const selectedSourceRow=ready.find(row=>row.id===(autoCandidate?autoDocument:assistant.selectedDoc?.id))
  const toolbarRow=autoCandidate || (assistant.active && selectedReady) ? selectedSourceRow : ready.length===1 ? ready[0] : null
  const toolbarTitle=toolbarRow?.title || t('documents')+' ('+ready.length+')'
  const useSyllabusPicker=assistant.active && assistant.status?.available && sourcePin?.syllabus!==false &&
    (!staleAutoSource || assistant.readySyllabuses.length>0)
  const showAutoPicker=showEditor && autoCandidate && useSyllabusPicker && (assistant.readySyllabuses.length>1 || staleAutoSource)
  const setupAI=showEditor && autoCandidate && !pending && !sending && assistant.status?.available &&
    !assistant.status.consent.current && !assistant.write.pending && !assistant.write.revokedRequested
  function openSyllabusSettings(event) {
    if (syllabusDisclosure.current) syllabusDisclosure.current.open=true
    openSheet('settings',event)
  }
  const declarationIssue=issue=>undeclaredReady && ['autoChooseSource','autoSourceUnresolved','autoNoEvidence','autoSelectedNoEvidence'].includes(issue?.key)
  const issueText=issue=>{
    if (declarationIssue(issue)) return v('autoDeclareSyllabus')
    // A cold turn may arrive before the ready inventory. Update only its
    // presentation as that inventory loads; never change the saved receipt.
    if (['autoNoEvidence','autoSelectedNoEvidence'].includes(issue.key) && turn?.autoInput?.local_only && turn.localReason) {
      const reason=turn.localReason
      return v(issue.key)+' '+(['unknown','consent'].includes(reason) ? v(reason) : a(reason))
    }
    const key=ready.length===1 && issue.key==='autoChooseSource' ? 'autoSourceUnresolved' :
      ready.length===1 && issue.key==='autoNoEvidence' ? 'autoSelectedNoEvidence' : issue.key
    return issue.assistant ? a(key) :
      ['sendPending','localReady'].includes(key) || key.startsWith('auto') ? v(key) : t(key)
  }
  const cfStatusKey=statusFor(assistant,{pending,sending,error:assistantProblem,readyCount:ready.length})
  const statusKey=autoCandidate&&geminiAutoMayShare&&!cfAutoMayShare&&ready.length&&!pending&&!sending&&!assistantProblem&&!assistant.write.pending&&!assistant.write.revokedRequested&&
    ['local','ordinary','consent','unknown'].includes(cfStatusKey)?'active':cfStatusKey
  const statusLabel=statusKey==='needReady' && !ready.length && hasFailed ? (hasPartial?'needPartial':'needReadable') :
    statusKey==='needReady' && undeclaredReady ? 'needDeclaration' : autoBuild && !explicitFull ?
    ['ordinary','local'].includes(statusKey) ? 'local' :
      statusKey==='active' ? (autoReadbackFailed ? 'retry' : autoReadbackSettled && autoProbe.enabled===false ? 'local' :
        autoReadbackSettled && autoProbe.enabled===true ? 'autoEligible' : 'autoMode') : statusKey : statusKey
  const autoModeHelp=assistant.scopeLocal ? 'scopeLocalModeHelp' :
    autoReadbackSettled && autoProbe.enabled===false ? 'autoAnswerModeOffHelp' :
    !cfAutoMayShare && !geminiAutoMayShare && !assistant.checking ? 'localNowHelp' : 'autoAnswerModeHelp'
  const modeHelp=explicitFull ? 'fullAnswerModeHelp' : autoModeHelp
  const sendWaiting=!composerLocked && !pending && !autoReadbackFailed && !!question.trim() && (
    autoHydrating || (autoBuild && assistant.checking) || assistant.resolvingDefault)
  const fullSetup=!composerLocked && !pending && !autoReadbackFailed && !sendWaiting && !!question.trim() &&
    explicitFull && (!assistant.canSend || !selectedReady)
  const composerNote=autoReadbackFailed || sendWaiting || fullSetup
  const p=key=>privacyMenuText(locale,key)
  const sheetTitle=sheet==='history' ? t('savedChats') : p('title')
  const privacyModeLocked=!showEditor || composerLocked || retrying
  const independentAutoAvailable=geminiCanCheck&&gemini.ready
  const externalModeAvailable=(!!assistant.status?.available || independentAutoAvailable) && !assistant.checking &&
    !assistant.write.pending && !assistant.write.revokedRequested
  const localSelection=['autoAnswerModeOffHelp','localNowHelp'].includes(autoModeHelp)
  const modeSelection=assistant.resolvingDefault ? null : !assistant.scopeLocal
  const syllabusAvailable=assistant.checking ? p('checking') : !assistant.status ? p('unknown') :
    p(assistant.status.available?'available':'unavailable')+' · '+p(assistant.status.consent.current?'accepted':
      assistant.status.consent.hasUnrevoked?'stale':'noConsent')
  // A route can change before its saved-thread inventory is verified.
  // Never offer a privacy action for the previous chat under the new URL.
  const axControls=active&&(!requested||active===requested)&&(publicAxForgePrivacyEnabled || showEditor&&publicAxForgeEnabled)
  const canShareNow=()=>{
    const allowed=mayShareChatMode(slot.current,preferenceUser,courseId,active)
    if(!allowed)redrawTurn()
    return allowed
  }
  const toolbar=<div className="sc-v3-toolbar">
    <Action className="sc-v3-history" aria-label={t('savedChats')} title={t('savedChats')} onClick={event=>openSheet('history',event)}
      aria-haspopup="dialog"><Glyph n="history"/><span className="sc-v3-toolbar-label">{t('savedChats')}</span></Action>
    <Action aria-label={t('newChat')} title={t('newChat')} disabled={sending || !active} onClick={()=>{newConversationIntent.current=true;navigate(courseHref(courseId),false,true)}}>
      <Glyph n="plus"/><span className="sc-v3-toolbar-label">{t('newChat')}</span></Action>
  </div>
  return <div className="sc-workspace-chat sc-thread sc-chat-v3">
    {chatToolbar ? createPortal(toolbar,chatToolbar) : toolbar}
    <section className="sc-conversation-body" aria-busy={refreshing || undefined}>
      <div className="sc-conversation-scroll" ref={transcript} tabIndex={0} role="region" aria-label={t('chatTranscript')}>
      {!messages && problem && !historyUnavailable && <p role="alert" className="sc-error">{t(problem)}</p>}
      {(!messages && !problem || !materials) && <Loading>{t('loading')}</Loading>}
      {historyUnavailable && <><p role="alert" className="sc-error">{t(problem)}</p><Action onClick={retryHistory}>{t('retry')}</Action></>}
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
        {waiting.map(row=><span key={row.id}><bdi>{row.title}</bdi> · {t(row.partial_ocr?'partialOcrStatus':row.status==='failed'?'failed':row.status==='processing'?'processing':'reserved')}</span>)}
        {materials.paused && <Action onClick={retryMaterials}>{t('refreshDocs')}</Action>}
        {!!ready.length && (waiting.length>0 || processing) && <span>{t('onlyReady')}</span>}
        {hasPartial && <span>{t('partialOcrChatUnavailable')}</span>}
        {!ready.length && (processing || !hasPartial) && <span>{t(processing?'draftNow':hasFailed?'unreadableChat':'needReady')}</span>}
        {!!waiting.length && !ready.length && <Action onClick={openMaterials}>{t('viewFiles')}</Action>}
      </div>}
      {showEditor && <>
        {(!!messages.length || !!turn) && <ol className="sc-chat-transcript" role="list" aria-label={t('chatTranscript')}>
          {messages.map(message => <li key={message.id} data-role={message.role}>
            <strong>{t(message.role === 'user' ? 'chatYou' : 'chatAssistant')}</strong>
            {/* The API supplies citations but no answer offsets. Preserve
                literal brackets and number only verified source controls. */}
            {message.role==='assistant' ? <AnswerText text={displayAnswer(message)} lang={message.locale}
              unverified={message.assistant?.outcome==='unverified'}/> : <p dir="auto">{message.text}</p>}
            {message.assistant && <div className="sc-answer-status">
              <span>{a('explanation')}</span> · <span>{a(`outcome_${message.assistant.outcome}`)}</span>
            </div>}
            {!!message.citations?.length && <div className="sc-chat-sources" role="group" aria-label={t('chatOpenSource')}>
              {message.citations.map((citation, index) => <VerifiedSource key={citation.chunk_id + ':' + index}
                client={client} citation={citation} t={t} number={index+1}
                documentTitle={titles.get(citation.document_id)}
                onDenied={() => deny('denied')} />)}
            </div>}
            {message.role==='assistant' && <div className="sc-v3-meta"><CopyAnswer text={displayAnswer(message)} locale={locale}/>
              {displayAnswer(message)!==message.text && <small>{v('local')}</small>}
              {message.assistant && <details className="sc-assistant-receipt"><summary>{a('details')}</summary>
                <span>{providerLabel[message.assistant.provider]} · </span><code>{message.assistant.model}</code>
              </details>}</div>}
          </li>)}
          {turn && <li key={'turn:'+turn.key} data-role="user" data-turn-state={turn.terminal?'rejected':sending?'sending':'pending'}>
            <strong>{t('chatYou')}</strong>{turn.input.question!==null && <p dir="auto">{turn.input.question}</p>}
            <div className="sc-v3-turn">
              {turn.issue ? <p role={turn.issue.status?'status':'alert'}>{
                turn.localFailure && turn.originalIssue==='unverified' ? a('localUnverified') : issueText(turn.issue)
              }</p> : <p role="status">{t('chatSending')}</p>}
              {turn.localFailure && ['globalLimit','providerDailyLimit','providerMinuteLimit','personalBudgetLimit'].includes(turn.originalIssue) &&
                <p>{a(turn.originalIssue)}</p>}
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
              {showOrdinary && <section role="status" className="sc-provisional-excerpt" aria-label="Temporary local excerpt">
                <strong>Temporary local excerpt</strong>
                <p>{ordinaryExcerpt.delivery_unconfirmed ? 'External answer or usage is not confirmed. No new AI request was sent.' :
                  'The result was not saved. No new AI request was sent.'}</p>
                <blockquote dir="auto">{ordinaryExcerpt.citations[0].quote}</blockquote>
                <VerifiedSource client={client} citation={ordinaryExcerpt.citations[0]} t={t} onDenied={()=>deny('denied')}
                  number={1} documentTitle={titles.get(ordinaryExcerpt.citations[0].document_id)}/>
                <p>This is not a saved answer.</p>
              </section>}
              {!sending && !refreshing && (turn.issue || turn.receipt) && <div className="sc-v3-turn-actions">
                {!turn.terminal && (turn.dispatched ?
                  <Action onClick={()=>void checkTurn()}>{v('checkTurn')}</Action> :
                  <Action disabled={composerLocked || (turn.fullSyllabus && (!selectedReady || !assistantRetryAllowed))}
                    onClick={retryBeforeDispatch}>{t('retry')}</Action>)}
                {!turn.terminal && turn.localReady &&
                  <Action onClick={()=>void checkTurn({finishLocal:true})}>{v('finishLocal')}</Action>}
                {turn.terminal && turn.issue?.key==='needConsent' && <Action onClick={openSyllabusSettings}>{v('aiPrivacy')}</Action>}
                {turn.terminal && (declarationIssue(turn.issue) || turn.issue?.key==='unverifiedSource') && <Action onClick={openMaterials}>{t('viewFiles')}</Action>}
                {!turn.receipt && <Action onClick={()=>dismissTurn(slot.current,turn)}>{a('localDismiss')}</Action>}
              </div>}
            </div>
          </li>}
        </ol>}
        {!messages.length && !turn && !!ready.length && !adding && <div className="sc-prompts sc-v3-prompts">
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
        {problem && !historyUnavailable && <p role="alert" className="sc-error">{t(problem)}</p>}
      </>}
      </div>
      {(showEditor || messages && assistant.status?.consent.hasUnrevoked) && <div className="sc-dock sc-v3-footer" data-sending={sending}>
        <div className="sc-v3-context">
          <Action className="sc-v3-status" aria-haspopup="dialog" data-state={statusKey}
            title={v('settings')} onClick={openSyllabusSettings}>
            <Glyph n="settings"/><span>{statusLabel==='local' && !assistant.scopeLocal && assistant.status?.available===false ? a('unavailableShort') : v(statusLabel)}</span>
          </Action>
          {showEditor && autoBuild && <span className="sc-v3-mode">
            <span className="sc-v3-mode-face" aria-hidden="true">{a(explicitFull?'fullAnswerModeShort':assistant.scopeLocal?'localShort':localSelection?'localNow':'autoAnswerModeShort')}</span>
            <select aria-label={a('answerMode')} aria-describedby="sc-v3-answer-mode-detail"
              title={a(modeHelp)} value={explicitFull?'full':assistant.scopeLocal?'local':'auto'}
              disabled={composerLocked || !!pending || autoHydrating || assistant.checking || assistant.write.pending}
              onChange={event=>{
                chooseAnswerMode(event.target.value)
                if(event.target.value==='auto' && !assistant.status?.consent.current && !independentAutoAvailable)
                  openSyllabusSettings(event)
              }}>
              <option value="local">{a('localChoice')}</option>
              <option value="auto" disabled={!externalModeAvailable || autoReadbackSettled && autoProbe.enabled===false}>
                {a(assistant.scopeLocal?'allowAuto':localSelection?'localNowHelp':'autoAnswerMode')}</option>
              <option value="full" disabled={!assistant.status?.available || assistant.write.revokedRequested}>{a('fullAnswerMode')}</option>
            </select>
            <span id="sc-v3-answer-mode-detail" className="sc-sr">{a(modeHelp)}</span>
          </span>}
          {showEditor && !pending && !sending && assistant.status?.available && !assistant.status.consent.current && !assistant.status.qaOnly && !composerNote &&
            <Action className="sc-v3-privacy-shortcut" aria-label={v('aiPrivacy')} title={v('aiPrivacy')}
              aria-haspopup="dialog" onClick={openSyllabusSettings}>
              <Glyph n="shield"/>
            </Action>}
          {showAutoPicker ? <label className="sc-v3-document sc-v3-auto-picker">
            <Glyph n="file"/><bdi>{selectedSourceRow?.title || v('chooseSyllabus')}</bdi>
            <select aria-label={v('chooseSyllabus')} value={autoDocument}
              disabled={composerLocked || !!pending || autoHydrating || retrying || assistant.write.pending}
              onChange={event=>{
                const row=assistant.readySyllabuses.find(item=>item.id===event.target.value)
                assistant.selectSource(row)
              }}>
              <option value="" disabled={!!sourcePin}>{v('chooseSyllabus')}</option>
              {assistant.readySyllabuses.map(row=><option key={row.id} value={row.id}>{row.title}</option>)}
            </select>
          </label> : !!ready.length && <button type="button" className="sc-v3-document"
              onClick={assistant.active && selectedReady ? openSyllabusSettings : openMaterials}
              title={[sourceBadge(toolbarRow),toolbarTitle,toolbarRow?.is_syllabus===false?v('needDeclaration'):null].filter(Boolean).join(' · ')}>
              <Glyph n="file"/>{sourceBadge(toolbarRow) && <small className="sc-v3-doc-kind">{sourceBadge(toolbarRow)}</small>}<bdi>{toolbarTitle}</bdi></button>}
        </div>
        {setupAI && !composerNote && <button type="button" className="sc-v3-ai-setup" aria-haspopup="dialog"
          onClick={openSyllabusSettings}><Glyph n="shield"/>{v('setupAI')}</button>}
        {showEditor && <CompactAiBudget value={assistant} locale={locale}/>}
        {showEditor && staleAutoSource && !pending &&
          <p className="sc-v3-composer-note" role="status">{v('autoConfirmChange')}</p>}
        {showEditor && composerNote && <div className="sc-v3-composer-note">
          <span id="sc-v3-composer-note" role="status">{a(autoReadbackFailed?'autoReadbackFailed':
            sendWaiting?'composerChecking':'fullModeSetup')}</span>
          {autoReadbackFailed && <Action disabled={composerLocked || assistant.checking}
            onClick={assistant.recheck}>{v('checkTurn')}</Action>}
          {fullSetup && <Action aria-haspopup="dialog"
            onClick={openSyllabusSettings}>{v('settings')}</Action>}
        </div>}
        {showEditor && !explicitFull && (assistant.localOnly || autoCandidate && !useSyllabusPicker) && !pending && (ready.length>1 || staleAutoSource) && <label className="sc-v3-source-choice">
          <span>{a('localSource')}</span><select value={autoCandidate?autoDocument:localDocument}
            disabled={composerLocked || autoHydrating || assistant.write.pending} onChange={event=>{
              const row=ready.find(item=>item.id===event.target.value)
              assistant.selectSource(row)
            }}>
            <option value="" disabled={!!sourcePin}>{a('localSourceChoose')}</option>
            {ready.map(row=><option key={row.id} value={row.id}>{row.title}</option>)}
          </select></label>}
        {showEditor && slot.current?.groqHelpDraft===true && locale==='en' && question===ordinaryGroqHelpQuestion &&
          <p role="status" className="sc-v3-composer-note">Optional Groq public help · only this reviewed English question.</p>}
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
          <textarea ref={questionField} id="sc-chat-question" rows="1" aria-describedby={pending ? 'sc-chat-next-draft' :
            composerNote ? 'sc-v3-composer-note' : ready.length || materials.error ? undefined : 'sc-chat-status'} placeholder={t('askCourse')} value={question}
            onKeyDown={event=>{
              if (event.key==='Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229 &&
                  matchMedia('(pointer:fine)').matches && !submitBlocked && question.trim()) {
                event.preventDefault()
                if (!event.repeat) event.currentTarget.form.requestSubmit()
              }
            }}
            onChange={event => editQuestion(event.target.value)} />
          <Action type="submit" primary disabled={submitBlocked || !question.trim()} aria-label={t('send')}
            aria-describedby={composerNote ? 'sc-v3-composer-note' : undefined}>
            <Glyph n="send"/>
          </Action>
        </form>}
        {pending && <span id="sc-chat-next-draft" className="sc-sr">{v('nextDraft')}</span>}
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
        <PrivacyModeChoice locale={locale} active={modeSelection} checking={assistant.checking}
          canChooseExternal={externalModeAvailable} locked={privacyModeLocked}
          onLocal={()=>{chooseLocalAnswerMode();assistant.choose({active:false,includeRecent:false})}}
          onExternal={()=>{
            if(!externalModeAvailable)return
            if(!assistant.status?.available&&independentAutoAvailable){
              // Explicit Gemini-only selection is for Auto; never silently
              // turn an unavailable Full draft into a different send.
              chooseLocalAnswerMode();assistant.choose({active:true,includeRecent:false})
            }else{assistant.choose({active:true,includeRecent:false});if(syllabusDisclosure.current)syllabusDisclosure.current.open=true}
          }}/>
        {!assistant.status?.available&&geminiCanCheck&&<p role="status">{a(gemini.checking?'geminiReadinessChecking':gemini.current?'geminiAutoOnlyReady':gemini.ready?'geminiAutoOnlyConsent':'geminiAutoOnlyUnavailable')}</p>}
        {assistant.scopeLocal&&<p role="status">{a(assistant.modeStorageError?'modeStorageError':'scopeLocalModeHelp')}</p>}
        <PrivacyPolicyLink locale={locale} recipients={assistant.status?.qaOnly?[]:assistant.status?.recipients}/>
        <div className="sc-ai-menu-providers">
        <h3>{p('providerTitle')}</h3><p className="sc-muted">{p('providerNote')}</p>
        <details ref={syllabusDisclosure} className="sc-ai-menu-provider">
          <summary>{p('syllabus')}<span className="sc-ai-menu-state">{syllabusAvailable}</span></summary>
          {!assistant.scopeLocal&&assistant.localOnly&&!geminiAutoMayShare&&<p role="status">{a('offlineLocalMode')}</p>}
          {(showEditor || messages && assistant.status?.consent.hasUnrevoked) && <AssistantPanel value={assistant} locale={locale} auto={autoCandidate && slot.current?.autoProbe?.enabled===true}
            autoAvailable={autoBuild} onChooseLocal={chooseLocalAnswerMode} locked={privacyModeLocked} hideModeControls/>}
          {!assistant.status?.qaOnly && assistant.active && selectedReady && assistant.selectedDoc?.status==='ready' && assistant.status?.recipients.length>0 &&
            <p className="sc-assistant-dispatch" dir="auto">{a('dispatch')}{' '}
              {assistant.status.recipients.map(({provider,operator})=>providerLabel[provider]+' · '+operator).join(' → ')}</p>}
        </details>
        {geminiPrivacyEnabled && <GeminiPrivacy client={client} locale={locale}
          readiness={gemini} wireEnabled={geminiCanCheck && !explicitFull}
          locked={!showEditor || assistant.scopeLocal || !geminiCanCheck || explicitFull || composerLocked || retrying}
          draftLocked={submitBlocked || retrying || !!pending || !!question.trim()}
          onChooseQuestion={value => {
            if (!canShareNow() || !geminiAutoMayShare || assistant.status?.qaOnly || explicitFull || !autoCandidate || (active && slot.current?.autoProbe?.enabled!==true) ||
                !slot.current || slot.current.intent || slot.current.text?.trim() || submitBlocked || retrying) return
            editQuestion(value);setSheet('')
            requestAnimationFrame(()=>questionField.current?.focus())
          }}/>}
        {axControls&&<details ref={axDisclosure} className="sc-ai-menu-provider" key={'ax:'+active} onToggle={event=>{
          if (event.target===event.currentTarget && !event.currentTarget.open)
            event.currentTarget.querySelectorAll(':scope > details[open]').forEach(disclosure=>{disclosure.open=false})
        }}>
        <summary>AxForge<span className="sc-ai-menu-state">{p('axScope')}</span></summary>
        {publicAxForgePrivacyEnabled && <AxForgePrivacyPanel key={'privacy:'+active} client={client} thread={active} locale={locale} accordionName={'ax-controls-'+active}/>}
        {showEditor && publicAxForgeEnabled && <AxForgePublicPanel key={'public:'+active} client={client} thread={active} accordionName={'ax-controls-'+active}
          lazyOffer separateWithdrawal={publicAxForgePrivacyEnabled}
          readyDocuments={ready}
          selectedDocumentId={selectedReady && assistant.selectedDoc?.status==='ready' ? assistant.selectedDoc.id : null}
          locale={locale} locked={composerLocked || retrying || assistant.scopeLocal}
          canShareNow={canShareNow}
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
        </details>}
        {showEditor && <>
            {!assistant.active && upload && (!autoBuild || sheet==='settings') && <details><summary>{p('legacyBudget')}</summary>
              <Usage client={client} t={t} sending={sending}/></details>}
            <GroqPrivacy client={client} locale={locale} courseId={courseId} readyVersion={readyVersion} localOnly={assistant.status?.qaOnly===true} visible={sheet==='settings'}
              draftLocked={assistant.scopeLocal || composerLocked || retrying || !!pending || !!question.trim() || explicitFull || autoHydrating || autoReadbackFailed || assistant.checking}
              onChooseQuestion={value => {
                if (!canShareNow() || !slot.current || slot.current.intent || slot.current.text?.trim() ||
                    explicitFull || composerLocked || retrying || autoHydrating || autoReadbackFailed ||
                    assistant.checking || locale!=='en' || value!==ordinaryGroqHelpQuestion || assistant.status?.qaOnly) return
                editQuestion(value)
                slot.current.groqHelpDraft=true
                redrawTurn()
                setSheet('')
                requestAnimationFrame(()=>questionField.current?.focus())
              }}/>
        </>}
        </div>
        <Action href="/app/settings#ai-privacy" onClick={event=>{
          if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return
          event.preventDefault();setSheet('');navigate('/app/settings#ai-privacy')
        }}>{v('accountAIPrivacy')}</Action>
        {!assistant.status && !assistant.checking && <p role="status">{v('unknownDetail')}</p>}
        {showEditor && autoBuild && <details className="sc-v3-mode-guide">
          <summary>{a('answerModesGuide')}</summary>
          <p><strong>{a('autoAnswerMode')}:</strong> {a(autoModeHelp)}</p>
          <p><strong>{a('fullAnswerMode')}:</strong> {a('fullAnswerModeHelp')}</p>
        </details>}
        <Action disabled={assistant.checking || assistant.write.pending || sending} onClick={assistant.recheck}>{v('refresh')}</Action>
        <AiBudgetDetails value={assistant} locale={locale}/>
      </div>
    </ChatSheet>
  </div>
}

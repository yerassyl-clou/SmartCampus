import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Glyph } from '../../app/Glyph.jsx'
import { Action, Card, Loading, Reader } from '../../app/components.jsx'
import { v2Routes } from '../../app/v2Routes.js'
import { assistantFailure, messageRow, sourceRow, threadRow } from './chatClient.js'
import {AssistantPanel, useAssistant} from './AssistantPanel.jsx'
import {assistantLabel,providerLabel} from './assistantCopy.js'
import './workspace-chat.css'

const courseHref = id => v2Routes.course.path.replace(':id', id)
const threadHref = (courseId, threadId) => v2Routes.thread.path
  .replace(':courseId', courseId).replace(':threadId', threadId)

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
  if (error.status === 401 || error.status === 403) return 'denied'
  if (error.status === 404) return 'chatMissing'
  return ''
}

export function CourseChat(props) {
  const { client, courseId } = props
  const [scope, setScope] = useState({ client, courseId, version: 0 })
  if (scope.client !== client || scope.courseId !== courseId) {
    setScope({ client, courseId, version: scope.version + 1 })
    return null
  }
  return <CourseChatView key={scope.version} {...props} />
}

function CourseChatView({ client, courseId, t, materials, addMaterials }) {
  const [threads, setThreads] = useState(null)
  const [problem, setProblem] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [creating, setCreating] = useState(false)
  const controller = useRef(null)
  const creation = useRef(null)

  useEffect(() => {
    const scope = new AbortController()
    controller.current = scope
    setProblem('')
    readThreads(client, courseId, scope.signal).then(rows => {
      if (!scope.signal.aborted) setThreads(rows)
    }).catch(error => {
      if (!scope.signal.aborted) setProblem(accessProblem(error) || 'chatHistoryUnavailable')
    })
    return () => scope.abort()
  }, [client, courseId, attempt])

  useEffect(() => {
    function restore(event) {
      if (event.persisted && !creation.current) setCreating(false)
    }
    window.addEventListener('pageshow', restore)
    return () => window.removeEventListener('pageshow', restore)
  }, [])

  async function create() {
    if (creation.current?.running) return
    const { signal } = controller.current
    // The verified client, course and empty request body are fixed for this view.
    const operation = creation.current ?? { key: crypto.randomUUID() }
    creation.current = operation
    operation.running = true
    setCreating(true)
    setProblem('')
    let receivedEnvelope = false
    let row
    try {
      const { data } = await client.createThread(courseId, { signal, idempotencyKey: operation.key })
      receivedEnvelope = true
      row = threadRow(data, courseId)
    } catch (error) {
      if (signal.aborted) return
      const localValidation = !receivedEnvelope && error.code === 'invalid-input' && error.status === undefined
      const rejected = error.status >= 400 && error.status < 500 && error.status !== 408
      if (localValidation || rejected) creation.current = null
      else operation.running = false
      const access = accessProblem(error)
      if (access) setThreads(null)
      setProblem(access || (error.status === 429 ? 'chatLimit' : 'chatCreateFailed'))
      setCreating(false)
      return
    }
    if (signal.aborted) return
    creation.current = null
    location.assign(threadHref(courseId, row.id))
  }

  return <Card className="sc-workspace-chat" aria-labelledby="sc-saved-chats">
    {threads?.length===0 && materials===0 && <div className="sc-first">
      <p>{t('firstFile')}</p>
      <Action primary onClick={addMaterials}><Glyph n="file"/>{t('addFile')}</Action>
    </div>}
    <div className="sc-heading">
      <h2 id="sc-saved-chats">{t('savedChats')}</h2>
      {threads && <Action primary={!!(materials || threads.length)} disabled={creating} onClick={create}>
        <Glyph n="plus"/>{t(creating?'loading':'newChat')}
      </Action>}
    </div>
    {problem && <p role="alert" className="sc-error">{t(problem)}</p>}
    {!threads && !problem && <p role="status">{t('authChecking')}</p>}
    {!threads && problem === 'chatHistoryUnavailable' &&
      <Action onClick={() => setAttempt(value => value + 1)}>{t('retry')}</Action>}
    {threads && <>
      {!threads.length && <p>{t('emptyChats')}</p>}
      <ul className="sc-list">
        {threads.map((row, index) => <li key={row.id}>
          <a href={threadHref(courseId, row.id)}><Glyph n="chat"/>{t('chat')} {index + 1}</a>
        </li>)}
      </ul>

    </>}
  </Card>
}

function sourceLabel(locator, t) {
  return locator.split(',').map(part => {
    const match = /^(page|table|row|cell|paragraph):(\d+)$/.exec(part)
    return match ? t('locator_' + match[1]) + ' ' + match[2] : part
  }).join(' · ')
}

function VerifiedSource({ client, citation, t, onDenied, number, multiple }) {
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
    <Action aria-label={multiple ? undefined : t('chatOpenSource')} aria-haspopup="dialog" aria-expanded={!!trigger} onClick={open}>
      <Glyph n="file"/><span><mark>[{number}]</mark> {multiple ? sourceLabel(citation.page_or_section,t) : t('chatOpenSource')}</span>
    </Action>
    {trigger && <Reader {...{t,trigger,close,number}}>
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
      <small>{t('chatReset')}</small>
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

const providerErrors = new Set(['provider_unavailable', 'provider_timeout', 'provider_rate_limit', 'provider_invalid_response'])

export function ThreadChat({ embedded, client, route, locale, t, signOut, draftRef }) {
  const courseId = route.params.courseId.toLowerCase()
  const threadId = route.params.threadId.toLowerCase()
  const [history, setHistory] = useState([])
  const transcript = useRef(null)
  const [messages, setMessages] = useState(null)
  const [problem, setProblem] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [question, setQuestion] = useState(() => {
    const draft = draftRef?.current
    return draft?.threadId === threadId && draft.courseId === courseId ? draft.text : ''
  })
  function editQuestion(text) {
    if (draftRef) draftRef.current = text ? {courseId, threadId, text} : null
    setQuestion(text)
  }
  const initialDraft = draftRef?.current
  const savedIntent = initialDraft?.threadId===threadId && initialDraft?.courseId===courseId ? initialDraft.pending : null
  const [sending, setSending] = useState(false)
  const [retrying, setRetrying] = useState(()=>!!savedIntent)
  const [refreshing, setRefreshing] = useState(false)
  const controller = useRef(null)
  const intent = useRef(savedIntent ? {...savedIntent,running:false} : null)
  const acknowledgement = useRef(null)
  const assistant = useAssistant({client,courseId,threadId,readRows,
    pendingSourceId:savedIntent?.fullSyllabus ? savedIntent.input?.document_id : undefined})
  const [assistantProblem,setAssistantProblem] = useState(()=>savedIntent?'pending':'')

  // Follow replies only while the student is reading the end. A tab hidden
  // with display:none has no scroll geometry and must not reset the anchor.
  const follow = useRef(true)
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
  const opened = useRef(false)
  useLayoutEffect(() => {
    const list = transcript.current
    if (!messages) return
    if (!opened.current && matchMedia('(max-height:480px)').matches) {
      document.querySelector('.sc-thread')?.scrollIntoView({block:'end'})
    }
    opened.current = true
    if (!list) return
    const align = () => {
      if (list.clientHeight && follow.current) list.scrollTop = list.scrollHeight
    }
    const track = () => {
      if (list.clientHeight) follow.current = list.scrollHeight - list.clientHeight - list.scrollTop < 16
    }
    align()
    const size = new ResizeObserver(align)
    size.observe(list)
    list.addEventListener('scroll', track)
    return () => {
      list.removeEventListener('scroll', track)
      size.disconnect()
    }
  }, [messages])

  const loadMessages = signal => readRows(options => client.listMessages(threadId, options), messageRow, signal)

  useEffect(() => {
    const scope = new AbortController()
    const { signal } = scope
    controller.current = scope
    setProblem('')
    async function load() {
      const threads = await readThreads(client, courseId, signal)
      if (!threads.some(thread => thread.id === threadId)) {
        if (!signal.aborted) setProblem('chatMissing')
        return
      }
      const rows = await loadMessages(signal)
      if (!signal.aborted) {
        setHistory(threads)
        setMessages(rows)
      }
    }
    load().catch(error => {
      if (!signal.aborted) setProblem(accessProblem(error) || 'chatHistoryUnavailable')
    })
    return () => scope.abort()
  }, [client, courseId, threadId, attempt])

  function deny(problemKey) {
    controller.current?.abort()
    intent.current = null
    acknowledgement.current = null
    setMessages(null)
    editQuestion('')
    setSending(false)
    setRetrying(false)
    setRefreshing(false)
    setAssistantProblem('')
    setProblem(problemKey)
  }

  async function refreshHistory() {
    const receipt = acknowledgement.current
    if (!receipt || receipt.refreshing) return
    const { signal } = controller.current
    receipt.refreshing = true
    setRefreshing(true)
    setProblem('')
    try {
      const rows = await loadMessages(signal)
      if (signal.aborted) return
      if (receipt.assistantId && !rows.some(row => row.id === receipt.assistantId && row.role === 'assistant')) {
        throw new Error('Message not persisted')
      }
      setMessages(rows)
      acknowledgement.current = null
    } catch (error) {
      if (signal.aborted) return
      const access = accessProblem(error)
      if (access) deny(access)
      else setProblem('chatHistoryUnavailable')
    } finally {
      receipt.refreshing = false
      if (!signal.aborted) setRefreshing(false)
    }
  }

  async function send(event) {
    event.preventDefault()
    if (intent.current?.running || acknowledgement.current) return
    if (!question.trim() || [...question.trim()].length > 600) {
      setProblem('chatInvalidQuestion')
      return
    }
    const prior = intent.current
    const fullSyllabus = prior ? prior.fullSyllabus : assistant.active
    if (fullSyllabus && (!prior ? !assistant.canSend : !assistantRetryAllowed)) return
    const operation = prior ?? {
      key: crypto.randomUUID(), fullSyllabus, input: fullSyllabus ? {
        question:question.trim(),locale,document_id:assistant.selectedDoc.id,
        include_recent_context:assistant.status.followUp && assistant.status.consent.recent && assistant.includeRecent,
      } : { question: question.trim(), locale },
    }
    intent.current = operation
    operation.running = true
    // The opt-in is per question. A retry still uses its already-captured payload.
    if (!prior && fullSyllabus && assistant.includeRecent) assistant.choose({includeRecent:false})
    // A same-session verifier remount may recover the exact AI operation from
    // memory, not a fresh key or a different course's context.
    if (draftRef) draftRef.current = operation.fullSyllabus ? {
      courseId,threadId,text:operation.input.question,pending:{...operation,running:false},
    } : null
    const { signal } = controller.current
    setSending(true)
    setProblem('')
    setAssistantProblem('')
    let response
    try {
      const options = {signal,idempotencyKey:operation.key}
      response = await (operation.fullSyllabus ? client.sendAssistantMessage(threadId,operation.input,options)
        : client.sendMessage(threadId,operation.input,options))
    } catch (error) {
      if (signal.aborted) return
      const access = accessProblem(error)
      if (access && (!operation.fullSyllabus || error.status!==404)) {
        deny(access)
        return
      }
      if (operation.fullSyllabus) {
        const outcome = assistantFailure(error)
        operation.running = false
        intent.current = outcome.retry ? operation : null
        if (!outcome.retry) editQuestion(question)
        setRetrying(outcome.retry)
        setAssistantProblem(outcome.key)
        if (outcome.key==='changed') assistant.clearDocs()
        assistant.recheck()
        return
      }
      const provider = providerErrors.has(error.code)
      const uncertain = !provider && (!error.status || error.status >= 500 ||
        error.code === 'protocol' || error.code === 'send_pending')
      operation.running = false
      intent.current = uncertain ? operation : null
      if (!uncertain) editQuestion(question)
      setRetrying(uncertain)
      setProblem(error.code === 'chat_rate_limit' ? 'chatSlow' :
        error.code === 'chat_limit' ? 'chatAiLimit' : provider ? 'chatProviderUnavailable' : uncertain ? 'chatRetryPending' :
        error.status === 429 ? 'chatLimit' : 'chatSendFailed')
      return
    } finally {
      if (!signal.aborted) setSending(false)
    }
    if (signal.aborted) return

    let assistantId
    try {
      assistantId = messageRow({ ...response.data, role: 'assistant' }).id
    } catch {
      // A successful POST envelope acknowledges the write. Recover from canonical history.
    }
    acknowledgement.current = { assistantId, refreshing: false }
    if (operation.fullSyllabus) assistant.recheck()
    intent.current = null
    editQuestion('')
    setRetrying(false)
    await refreshHistory()
  }

  const historyUnavailable = problem === 'chatHistoryUnavailable'
  const composerLocked = sending || refreshing || historyUnavailable
  const assistantRetryAllowed = !assistant.checking && !assistant.write.pending &&
    !assistant.write.revokedRequested && assistant.status?.available===true && assistant.status.consent.current===true &&
    assistant.selectedDoc?.status==='ready' && assistant.selectedDoc.id===intent.current?.input.document_id
  const assistantPending = retrying && intent.current?.fullSyllabus
  const submitBlocked = composerLocked || (assistantPending && !assistantRetryAllowed) ||
    (!retrying && assistant.active && !assistant.canSend)
  const a = key=>assistantLabel(locale,key)

  return <div className="sc-workspace-chat sc-thread">
    {embedded ? <div className="sc-history">
      <a href={courseHref(courseId)}><Glyph n="history"/>{t('savedChats')}</a>
      {!!history.length && <strong>{t('chat')} {history.findIndex(row=>row.id===threadId)+1}</strong>}
    </div> : <div className="sc-heading">
      <div><a href={courseHref(courseId)}>{t('backCourse')}</a><h1>{t('chat')}</h1></div>
      <Action onClick={signOut}>{t('logout')}</Action>
    </div>}
    <Card aria-busy={refreshing || undefined}>
      {!messages && problem && <p role="alert" className="sc-error">{t(problem)}</p>}
      {!messages && !problem && <Loading>{t('loading')}</Loading>}
      {historyUnavailable && <Action onClick={() => {
        if (acknowledgement.current) refreshHistory()
        else setAttempt(value => value + 1)
      }}>{t('retry')}</Action>}
      {messages && <>
        {messages.length ? <ol ref={transcript} className="sc-chat-transcript" tabIndex="0" role="list" aria-label={t('chatTranscript')}>
          {messages.map(message => <li key={message.id} data-role={message.role}>
            <strong>{t(message.role === 'user' ? 'chatYou' : 'chatAssistant')}</strong>
            {/* The API supplies citations but no answer offsets. Preserve
                literal brackets and number only verified source controls. */}
            <p lang={message.locale} dir="auto">{message.text}</p>
            {message.assistant && <details className="sc-assistant-receipt">
              <summary>{a('details')}</summary>
              <span>{providerLabel[message.assistant.provider]} · </span><code>{message.assistant.model}</code>
              <div>{a(`outcome_${message.assistant.outcome}`)}</div>
            </details>}
            {!!message.citations?.length && <div className="sc-chat-sources" role="group" aria-label={t('chatOpenSource')}>
              {message.citations.map((citation, index) => <VerifiedSource key={citation.chunk_id + ':' + index}
                client={client} citation={citation} t={t} number={index+1} multiple={message.citations.length > 1}
                onDenied={() => deny('denied')} />)}
            </div>}
          </li>)}
        </ol> : <p className="sc-chat-empty">{t('chatEmpty')}</p>}
        <div className="sc-dock" data-sending={sending}>
        <AssistantPanel value={assistant} locale={locale} locked={composerLocked || retrying}/>
        {assistant.active && assistant.selectedDoc?.status==='ready' && assistant.status?.recipients.length>0 &&
          <p className="sc-assistant-dispatch" dir="auto">
            {a('chosenSend').replace('{document}',assistant.selectedDoc.title)}{ ' ' }
            {assistant.status.recipients.map(({provider,operator})=>providerLabel[provider]+' · '+operator).join(' → ')}
          </p>}
        {assistantPending && !sending && !refreshing && <Action onClick={()=>{
          intent.current=null
          editQuestion(question)
          setRetrying(false)
          setAssistantProblem('')
          assistant.choose({active:false,includeRecent:false})
        }}>{a('dismissPending')}</Action>}
        {problem && <p role="alert" className="sc-error">{t(problem)}</p>}
        {assistantProblem && <p role="alert" className="sc-error">{a(assistantProblem)}</p>}
        <form className="sc-chat-composer" onSubmit={send}>
          <label className="sc-sr" htmlFor="sc-chat-question">{t('chatQuestion')}</label>
          <textarea ref={questionField} id="sc-chat-question" rows="2" placeholder={t('askCourse')} value={question}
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
        </form>
        <Usage client={client} t={t} sending={sending}/>
        </div>
      </>}
    </Card>
  </div>
}

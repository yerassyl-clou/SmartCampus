import React, { useEffect, useRef, useState } from 'react'
import { Action, Card } from '../../app/components.jsx'
import { v2Routes } from '../../app/v2Routes.js'
import { messageRow, sourceRow, threadRow } from './chatClient.js'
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

function CourseChatView({ client, courseId, t }) {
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
    <h2 id="sc-saved-chats">{t('savedChats')}</h2>
    {problem && <p role="alert" className="sc-error">{t(problem)}</p>}
    {!threads && !problem && <p role="status">{t('authChecking')}</p>}
    {!threads && problem === 'chatHistoryUnavailable' &&
      <Action onClick={() => setAttempt(value => value + 1)}>{t('retry')}</Action>}
    {threads && <>
      {!threads.length && <p>{t('emptyChats')}</p>}
      <ul className="sc-list">
        {threads.map((row, index) => <li key={row.id}>
          <a href={threadHref(courseId, row.id)}>{t('chat')} {index + 1}</a>
        </li>)}
      </ul>
      <Action primary disabled={creating} onClick={create}>{t('newChat')}</Action>
    </>}
  </Card>
}

function sourceLabel(locator, t) {
  return locator.split(',').map(part => {
    const match = /^(page|table|row|cell|paragraph):(\d+)$/.exec(part)
    return match ? t('locator_' + match[1]) + ' ' + match[2] : part
  }).join(' · ')
}

function VerifiedSource({ client, citation, t, onDenied, number }) {
  const [result, setResult] = useState(null)
  const dialog = useRef(null)
  const trigger = useRef(null)
  const controller = useRef(null)

  useEffect(() => () => controller.current?.abort(), [])

  async function open(event) {
    trigger.current = event.currentTarget
    const scope = new AbortController()
    controller.current = scope
    setResult(null)
    dialog.current.showModal()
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

  return <>
    <Action onClick={open}>{number
      ? '[' + number + '] ' + sourceLabel(citation.page_or_section, t)
      : t('chatOpenSource')}</Action>
    <dialog ref={dialog} className="sc-dialog sc-reader" aria-label={t('source')} onClose={() => {
      controller.current?.abort()
      trigger.current?.focus()
    }}>
      <h2>{t('source')}</h2>
      {!result && <p role="status">{t('authChecking')}</p>}
      {result?.unavailable && <p role="alert" className="sc-error">{t('chatSourceUnavailable')}</p>}
      {result?.source && <>
        <p className="sc-muted">{result.source.page_or_section}</p>
        <blockquote>{result.source.quote.slice(0, result.source.quote.indexOf(citation.quote))}
          <mark>{citation.quote}</mark>
          {result.source.quote.slice(result.source.quote.indexOf(citation.quote) + citation.quote.length)}</blockquote>
      </>}
      <form method="dialog"><Action type="submit">{t('close')}</Action></form>
    </dialog>
  </>
}

function Usage({ client, t, sending }) {
  const [usage, setUsage] = useState(null)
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
  }, [client, sending])
  return <div className="sc-muted" aria-live="polite">
    {usage ? t('chatUsage').replace('{used}', usage.used).replace('{limit}', usage.limit)
      : t('chatUsageUnknown')}
    {usage && <div><small>{t(usage.used >= usage.limit ? 'chatExhausted' : 'chatReset')}</small></div>}
  </div>
}

const providerErrors = new Set(['provider_unavailable', 'provider_timeout', 'provider_rate_limit', 'provider_invalid_response'])

export function ThreadChat({ embedded, client, route, locale, t, signOut }) {
  const courseId = route.params.courseId.toLowerCase()
  const threadId = route.params.threadId.toLowerCase()
  const [messages, setMessages] = useState(null)
  const [problem, setProblem] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [question, setQuestion] = useState('')
  const [sending, setSending] = useState(false)
  const [retrying, setRetrying] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const controller = useRef(null)
  const intent = useRef(null)
  const acknowledgement = useRef(null)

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
      if (!signal.aborted) setMessages(rows)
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
    setQuestion('')
    setSending(false)
    setRetrying(false)
    setRefreshing(false)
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
    const operation = intent.current ?? {
      key: crypto.randomUUID(), input: { question: question.trim(), locale },
    }
    intent.current = operation
    operation.running = true
    const { signal } = controller.current
    setSending(true)
    setProblem('')
    let response
    try {
      response = await client.sendMessage(threadId, operation.input, { signal, idempotencyKey: operation.key })
    } catch (error) {
      if (signal.aborted) return
      const access = accessProblem(error)
      if (access) {
        deny(access)
        return
      }
      const provider = providerErrors.has(error.code)
      const uncertain = !provider && (!error.status || error.status >= 500 ||
        error.code === 'protocol' || error.code === 'send_pending')
      operation.running = false
      intent.current = uncertain ? operation : null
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
    intent.current = null
    setQuestion('')
    setRetrying(false)
    await refreshHistory()
  }

  const historyUnavailable = problem === 'chatHistoryUnavailable'
  const composerLocked = sending || refreshing || historyUnavailable

  return <div className="sc-workspace-chat">

    {embedded ? <h2>{t('chat')}</h2> : <div className="sc-heading">
      <div><a href={courseHref(courseId)}>{t('backCourse')}</a><h1>{t('chat')}</h1></div>
      <Action onClick={signOut}>{t('logout')}</Action>
    </div>}
    <Card aria-busy={refreshing || undefined}>
      {problem && <p role="alert" className="sc-error">{t(problem)}</p>}
      {!messages && !problem && <p role="status">{t('authChecking')}</p>}
      {historyUnavailable && <Action onClick={() => {
        if (acknowledgement.current) refreshHistory()
        else setAttempt(value => value + 1)
      }}>{t('retry')}</Action>}
      {messages && <>
        {messages.length ? <ol className="sc-chat-transcript" role="list" aria-label={t('chatTranscript')}>
          {messages.map(message => <li key={message.id} data-role={message.role}>
            <strong>{t(message.role === 'user' ? 'chatYou' : 'chatAssistant')}</strong>
            <p lang={message.locale}>{message.text}</p>
            {!!message.citations?.length && <div className="sc-chat-sources" role="group" aria-label={t('chatOpenSource')}>
              {message.citations.map((citation, index) => <VerifiedSource key={citation.chunk_id}
                client={client} citation={citation} t={t} number={message.citations.length > 1 ? index + 1 : null}
                onDenied={() => deny('denied')} />)}
            </div>}
          </li>)}
        </ol> : <p>{t('chatEmpty')}</p>}
        <Usage client={client} t={t} sending={sending} />
        <form className="sc-chat-composer" onSubmit={send}>
          <label htmlFor="sc-chat-question">{t('chatQuestion')}</label>
          <textarea id="sc-chat-question" rows="3" value={question}
            readOnly={composerLocked || retrying} onChange={event => setQuestion(event.target.value)} />
          <Action type="submit" primary disabled={composerLocked || !question.trim()}>
            {t(retrying ? 'retry' : 'send')}
          </Action>
          {sending && <p role="status">{t('chatSending')}</p>}
        </form>
      </>}
    </Card>
  </div>
}

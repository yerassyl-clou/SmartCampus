import React, {useEffect, useRef, useState} from 'react'
import {Action} from '../../app/components.jsx'

const labels = {
  en: ['Groq privacy', 'Allow optional Groq chat', 'Withdraw Groq consent',
    'Groq consent is active.', 'Local chat stays available.', 'Could not check Groq privacy.', 'Retry'],
  ru: ['Конфиденциальность Groq', 'Разрешить необязательный чат Groq', 'Отозвать согласие Groq',
    'Согласие на Groq действует.', 'Локальный чат остаётся доступен.', 'Не удалось проверить настройки Groq.', 'Повторить'],
  kk: ['Groq құпиялығы', 'Қосымша Groq чатына рұқсат беру', 'Groq келісімін кері алу',
    'Groq келісімі белсенді.', 'Жергілікті чат қолжетімді.', 'Groq құпиялығын тексеру сәтсіз.', 'Қайталау'],
}

function ApprovedPublicQuestions({client,courseId,locked,onChoose}) {
  const [items,setItems] = useState([])
  useEffect(() => {
    const controller = new AbortController()
    setItems([])
    client.ordinaryGroqQuestions(courseId,{signal:controller.signal}).then(value => {
      if (!controller.signal.aborted) setItems(value)
    }).catch(() => {})  // A hint outage never disables local chat.
    return () => controller.abort()
  },[client,courseId])
  if (!items.length) return null
  return <div>
    <p>Approved public questions. Select one to fill your draft. Nothing is sent until you choose Send.</p>
    <ul aria-label="Approved public questions">
      {items.map(({id,question}) => <li key={id}>
        <Action type="button" disabled={locked} onClick={() => onChoose(question)}>{question}</Action>
      </li>)}
    </ul>
  </div>
}

function PublicHelpInstall({client,courseId,onLinked}) {
  const [status,setStatus] = useState(null)
  const request = useRef(null)
  const operation = useRef(null)
  useEffect(() => () => request.current?.abort(),[])
  async function attach() {
    if (request.current || status === 'linked') return
    const controller = new AbortController()
    request.current = controller
    operation.current ??= crypto.randomUUID()
    setStatus('working')
    try {
      await client.installOrdinaryGroqPublicHelp(courseId,{idempotencyKey:operation.current,signal:controller.signal})
      if (!controller.signal.aborted) {
        setStatus('linked')
        onLinked()
      }
    } catch {
      if (!controller.signal.aborted) {
        operation.current = null
        setStatus('error')
      }
    } finally {
      if (request.current===controller) request.current=null
    }
  }
  return <details>
    <summary>Optional public SmartCampus help</summary>
    <p>Download the reviewed help file and add it to this course in Materials without marking it as a syllabus.
    Then link that exact file. This does not give Groq consent or send a request.</p>
    <a href="/smartcampus-public-groq-help-v1.docx" download>Download reviewed public help</a>
    <Action type="button" disabled={status==='working'||status==='linked'} onClick={attach}>Link reviewed help</Action>
    {status==='linked' && <p role="status">Public help attachment recorded. Groq privacy is separate.</p>}
    {status==='error' && <p role="status">Could not link public help. Check the exact file is Ready and not marked as a syllabus.</p>}
  </details>
}

export function GroqPrivacy({client,locale,courseId,readyVersion,draftLocked,onChooseQuestion,localOnly=false,visible=true}) {
  const text = labels[locale] || labels.en
  const [opened, setOpened] = useState(false)
  const [state, setState] = useState(undefined)
  const [problem, setProblem] = useState(false)
  const [pending, setPending] = useState(false)
  const current = useRef(null)
  const intent = useRef(null)
  async function read() {
    current.current?.abort()
    const controller = new AbortController()
    current.current = controller
    setProblem(false)
    try {
      const value = await client.ordinaryGroqPrivacy({signal:controller.signal})
      if (!controller.signal.aborted) setState(value)
    } catch {
      if (!controller.signal.aborted) setProblem(true)
    }
  }
  useEffect(() => {
    setState(undefined)
    setPending(false)
    setProblem(false)
    intent.current = null
    return () => current.current?.abort()
  }, [client])
  useEffect(() => {
    // The sheet is mounted for keyboard/history continuity; do not read an
    // optional recipient before the privacy UI is actually opened. Refresh
    // on each open and retain withdrawal when the wire is disabled.
    if (!visible) return
    read()
    return () => current.current?.abort()
  },[client,visible])
  async function change(accepted) {
    if (pending || !state?.configured || (accepted ? localOnly || !state.available : !state.withdrawable)) return
    setPending(true)
    setProblem(false)
    current.current?.abort()
    const controller = new AbortController()
    current.current = controller
    if (!intent.current || intent.current.accepted !== accepted || intent.current.digest !== state.notice_sha256 || intent.current.revision!==state.consent_revision)
      intent.current = {accepted,digest:state.notice_sha256,revision:state.consent_revision,key:crypto.randomUUID()}
    try {
      await client.ordinaryGroqConsent({
        accepted,notice_version:state.notice_version,notice_sha256:state.notice_sha256,
        expected_revision:intent.current.revision,
      }, {signal:controller.signal,idempotencyKey:intent.current.key})
      if (!controller.signal.aborted) {
        const next = await client.ordinaryGroqPrivacy({signal:controller.signal})
        if (!controller.signal.aborted) {
          intent.current = null
          setState(next)
        }
      }
    } catch {
      if (!controller.signal.aborted) setProblem(true)
    } finally {
      if (current.current === controller && !controller.signal.aborted) setPending(false)
    }
  }
  const install = !localOnly && state?.link_available === true && locale==='en' && courseId
    ? <PublicHelpInstall key={courseId} client={client} courseId={courseId} onLinked={read}/> : null
  if (!state?.configured) return install || null
  return <>{install}<details onToggle={event => {
    const open = event.currentTarget.open
    setOpened(open)
    if (open && !pending) read()
  }}>
    <summary>{text[0]}</summary>
    {opened && problem && <div role="status">{text[5]} <Action disabled={pending} onClick={read}>{text[6]}</Action></div>}
    {opened && state?.configured && <>
      {!localOnly && state.available && <p lang={locale}>{state.disclosure[locale] || state.disclosure.en}</p>}
      <p role="status">{state.accepted ? text[3] : text[4]}</p>
      {state.withdrawable
        ? <Action disabled={pending} onClick={() => change(false)}>{text[2]}</Action>
        : !localOnly && state.available && <Action disabled={pending} onClick={() => change(true)}>{text[1]}</Action>}
      {!localOnly && !problem && !pending && state.available && state.accepted && locale==='en' && courseId && onChooseQuestion &&
        <ApprovedPublicQuestions key={courseId+'/'+readyVersion} client={client} courseId={courseId}
          locked={draftLocked} onChoose={onChooseQuestion}/>}
    </>}
  </details></>
}

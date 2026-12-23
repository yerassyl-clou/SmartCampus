import React, {useEffect,useRef,useState} from 'react'
import {publicAxIntents} from './chatClient.js'

const copy = {
  en: {title:'Public syllabus excerpts',consent:'Allow AxForge for this public syllabus',revoke:'Withdraw AxForge consent',
    closed:'AxForge is not available for this material.',send:'Find excerpts',intent:'Syllabus topic',
    pending:'Availability or delivery could not be confirmed. No request will be resent automatically.',
    check:'Check saved answer',saved:'Answer verified in course chat history.',limited:'The shared limit was reached.',
    summary:'Overview',objective:'Objectives',assessment:'Grading',submission:'Deadlines',deliverable:'Final deliverable'},
  ru: {title:'Выдержки из открытого силлабуса',consent:'Разрешить AxForge для этого открытого силлабуса',
    revoke:'Отозвать согласие на AxForge',closed:'AxForge недоступен для этого материала.',send:'Найти выдержки',
    intent:'Раздел силлабуса',pending:'Не удалось подтвердить ответ. Запрос не будет отправлен повторно автоматически.',
    check:'Проверить сохранённый ответ',saved:'Ответ подтверждён в истории чата курса.',limited:'Общий лимит исчерпан.',
    summary:'Обзор',objective:'Цели',assessment:'Оценивание',submission:'Сроки',deliverable:'Итоговая работа'},
  kk: {title:'Ашық силлабустан үзінділер',consent:'Осы ашық силлабус үшін AxForge-қа рұқсат беру',
    revoke:'AxForge келісімін қайтарып алу',closed:'AxForge бұл материал үшін қолжетімді емес.',send:'Үзінділерді табу',
    intent:'Силлабус бөлімі',pending:'Жауап расталмады. Сұрау автоматты түрде қайталанбайды.',check:'Сақталған жауапты тексеру',
    saved:'Жауап курс чатының тарихында расталды.',limited:'Ортақ лимитке жеттіңіз.',
    summary:'Шолу',objective:'Мақсаттар',assessment:'Бағалау',submission:'Мерзімдер',deliverable:'Қорытынды жұмыс'},
}

export function AxForgePublicPanel({client,thread,locale,locked,onReceipt,onCheck}) {
  const lang=Object.hasOwn(copy,locale) ? locale : 'en'
  const t=copy[lang]
  const [scope,setScope]=useState(null)
  const [intent,setIntent]=useState('summary')
  const [status,setStatus]=useState('')
  const [busy,setBusy]=useState(false)
  const inflight=useRef(null)
  const pending=useRef(null)
  const life=useRef(null)

  useEffect(()=>{
    const span=new AbortController()
    life.current=span
    client.publicAxStatus(thread,{signal:span.signal}).then(next=>{
      if (!span.signal.aborted) setScope(next)
    }).catch(()=>{})
    return ()=>{span.abort();inflight.current?.abort();inflight.current=null}
  },[client,thread])

  async function perform(action) {
    if (!life.current || life.current.signal.aborted || inflight.current) return
    const span=new AbortController()
    inflight.current=span
    const signal=AbortSignal.any([span.signal,life.current.signal])
    setBusy(true)
    setStatus('')
    try { await action(signal) }
    catch { if (!signal.aborted) setStatus('pending') }
    finally {
      if (!signal.aborted) setBusy(false)
      if (inflight.current===span) inflight.current=null
    }
  }

  function consent(accepted) {
    if (!scope || (accepted && (!scope.available || scope.accepted || locked))) return
    perform(async signal=>{
      await client.publicAxConsent(thread,{accepted,notice_sha:scope.notice.sha256},{idempotencyKey:crypto.randomUUID(),signal})
      signal.throwIfAborted()
      if (accepted) setScope(await client.publicAxStatus(thread,{signal}))
      else setScope(old=>old && {...old,accepted:false,withdrawable:false})
    })
  }

  function send() {
    if (!scope?.available || !scope.accepted || locked || pending.current || inflight.current) return
    const key=crypto.randomUUID()
    pending.current=key
    perform(async signal=>{
      try {
        const message=await client.publicAxSend(thread,{intent,language:lang},{idempotencyKey:key,signal})
        await onReceipt(key,message.id,signal)
        signal.throwIfAborted()
        pending.current=null
        setScope(old=>old && {...old,available:false}) // one dated nonrenewing public account slot
        setStatus('saved')
      } catch(error) {
        if (signal.aborted) return
        if (['assistant_daily_limit','assistant_rate_limit','unavailable_before_mark','route_unverified','capacity_unverified','personal_window_refresh'].includes(error?.code)) {
          pending.current=null
          if (error.code==='capacity_unverified') setScope(old=>old && {...old,available:false})
          setStatus(error?.code?.endsWith('_limit') || error.code==='capacity_unverified'?'limited':'closed')
        } else setStatus('pending')
      }
    })
  }

  function check() {
    if (!pending.current) return
    perform(async signal=>{
      const key=pending.current
      if (await onCheck(key,signal)) {
        signal.throwIfAborted()
        pending.current=null
        setScope(old=>old && {...old,available:false}) // readback cannot re-arm the consumed slot
        setStatus('saved')
      } else setStatus('pending')
    })
  }

  if (!scope || (!scope.available && !scope.withdrawable)) return null
  return <details className="sc-assistant-panel">
    <summary>{t.title} · AxForge</summary>
    <p lang={lang}>{scope.notice.disclosure[lang]}</p>
    {scope.withdrawable && <button type="button" className="sc-action" disabled={busy} onClick={()=>consent(false)}>{t.revoke}</button>}
    {scope.accepted ? <>
      {scope.available && <>
        <label>{t.intent}{' '}
          <select value={intent} onChange={e=>setIntent(e.target.value)} disabled={locked || busy || !!pending.current}>
            {publicAxIntents.map(value=><option value={value} key={value}>{t[value]}</option>)}
          </select>
        </label>
        <button type="button" className="sc-action" disabled={locked || busy || !!pending.current} onClick={send}>{t.send}</button>
      </>}
    </> : <button type="button" className="sc-action" disabled={locked || busy || !scope.available} onClick={()=>consent(true)}>{t.consent}</button>}
    {!!pending.current && <button type="button" className="sc-action" disabled={busy} onClick={check}>{t.check}</button>}
    {!!status && <p role="status">{t[status]}</p>}
  </details>
}

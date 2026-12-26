import React,{useEffect,useRef,useState} from 'react'

const words={
  en:{title:'AxForge privacy',check:'Check consent',revoke:'Withdraw AxForge consent',off:'Keep AxForge off',
    on:'AxForge consent is recorded for this chat.',inactive:'No active AxForge consent for this chat.',
    pending:'Consent could not be confirmed. You can try withdrawing again.',saved:'AxForge consent withdrawn.'},
  ru:{title:'Конфиденциальность AxForge',check:'Проверить согласие',revoke:'Отозвать согласие на AxForge',
    off:'Оставить AxForge выключенным',on:'Для этого чата зарегистрировано согласие на AxForge.',
    inactive:'Активного согласия на AxForge для этого чата нет.',
    pending:'Не удалось подтвердить согласие. Можно повторно отозвать его.',saved:'Согласие на AxForge отозвано.'},
  kk:{title:'AxForge құпиялылығы',check:'Келісімді тексеру',revoke:'AxForge келісімін қайтарып алу',
    off:'AxForge өшірулі қалсын',on:'Осы чат үшін AxForge келісімі тіркелген.',
    inactive:'Осы чат үшін белсенді AxForge келісімі жоқ.',
    pending:'Келісім расталмады. Оны қайта қайтарып алуға болады.',saved:'AxForge келісімі қайтарып алынды.'}
}

/** Explicit privacy-only controls, independent of send availability.
 * No GET at mount, no provider status or source read, no positive action. */
export function AxForgePrivacyPanel({client,thread,locale,accordionName}){
  const t=words[locale] || words.en
  const [scope,setScope]=useState(null),[busy,setBusy]=useState(false),[status,setStatus]=useState('')
  const life=useRef(null),flight=useRef(null)
  useEffect(()=>{
    const span=new AbortController()
    life.current=span
    setScope(null);setStatus('');setBusy(false)
    return ()=>{span.abort();flight.current?.abort();flight.current=null}
  },[client,thread])

  async function perform(action){
    if (!life.current || life.current.signal.aborted || flight.current) return
    const span=new AbortController()
    flight.current=span
    const signal=AbortSignal.any([life.current.signal,span.signal])
    setBusy(true);setStatus('')
    try {await action(signal)}
    catch {if (!signal.aborted) setStatus('pending')}
    finally {
      if (!signal.aborted) setBusy(false)
      if (flight.current===span) flight.current=null
    }
  }
  async function read(signal){
    const next=await client.publicAxPrivacyStatus(thread,{signal})
    if (!signal.aborted) setScope(next)
  }
  function refresh(){perform(read)}
  function onToggle(event){
    // Read only on an explicit opening, including a revisit after a
    // separate positive-consent action. Never write from the disclosure.
    if (event.currentTarget.open && !flight.current) {setScope(null);refresh()}
  }
  function withdraw(){
    // Fresh withdrawal is permission-reducing even after a lost positive
    // ACK or an unavailable status read; native ordering fences stale posts.
    const revision=scope?.consent_revision ?? 0
    perform(async signal=>{
      await client.publicAxWithdraw(thread,revision,{idempotencyKey:crypto.randomUUID(),signal})
      signal.throwIfAborted()
      setScope(null);setStatus('saved')
      try {await read(signal)}
      catch {if (!signal.aborted) setStatus('saved')}
    })
  }
  return <details name={accordionName} className="sc-assistant-panel" onToggle={onToggle}>
    <summary>{t.title}</summary>
    {scope && <p role="status">{scope.withdrawable?t.on:t.inactive}</p>}
    <button type="button" className="sc-action" disabled={busy} onClick={withdraw}>{scope?.withdrawable?t.revoke:t.off}</button>
    <button type="button" className="sc-action" disabled={busy} onClick={refresh}>{t.check}</button>
    {status && <p role="status">{t[status]}</p>}
  </details>
}

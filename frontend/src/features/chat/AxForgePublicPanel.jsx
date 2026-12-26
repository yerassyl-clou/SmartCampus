import React, {useEffect,useRef,useState} from 'react'
import {publicAxIntents,publicAxQuestions} from './chatClient.js'

const copy = {
  en: {title:'Public syllabus excerpts',consent:'Allow AxForge for this public syllabus',revoke:'Withdraw AxForge consent',keepOff:'Keep AxForge off',
    closed:'AxForge is not available for this material.',send:'Find excerpts',intent:'Syllabus topic',
    pending:'Availability or delivery could not be confirmed. No request will be resent automatically.',
    check:'Check saved answer',saved:'Answer verified in course chat history.',savedLocal:'Local excerpts saved. The AxForge answer was not verified.',limited:'The shared limit was reached.',
    one:'One approved request for this public pilot.',repeated:'A new request is available only after the previous request is accounted for.',
    invalid:'No verified answer was saved. A completed request may still count toward your limit.',
    chooseSource:'Choose the reviewed public syllabus for AxForge before asking.',
    selectedSource:'AxForge selected public source',useSource:'Use this reviewed public syllabus',
    localLabel:'Temporary local excerpts (not an AI reply or saved history).',localInvalid:'AxForge did not return a verified answer; that completed request may count.',
    localCancelled:'The external request was cancelled before dispatch.'},
  ru: {title:'Выдержки из открытого силлабуса',consent:'Разрешить AxForge для этого открытого силлабуса',
    revoke:'Отозвать согласие на AxForge',keepOff:'Оставить AxForge выключенным',closed:'AxForge недоступен для этого материала.',send:'Найти выдержки',
    intent:'Раздел силлабуса',pending:'Не удалось подтвердить ответ. Запрос не будет отправлен повторно автоматически.',
    check:'Проверить сохранённый ответ',saved:'Ответ подтверждён в истории чата курса.',savedLocal:'Локальные выдержки сохранены. Ответ AxForge не был подтверждён.',limited:'Общий лимит исчерпан.',
    one:'Для этого пилота разрешён один запрос.',repeated:'Новый запрос доступен только после учёта предыдущего.',
    invalid:'Проверенный ответ не сохранён. Завершённый запрос всё равно может учитываться в лимите.',
    chooseSource:'Сначала выберите проверенный открытый силлабус для AxForge.',
    selectedSource:'Выбранный открытый источник AxForge',useSource:'Выбрать этот проверенный открытый силлабус',
    localLabel:'Временные локальные выдержки (не ответ ИИ и не сохранённая история).',localInvalid:'AxForge не вернул проверенный ответ; завершённый запрос может учитываться.',
    localCancelled:'Внешний запрос отменён до отправки.'},
  kk: {title:'Ашық силлабустан үзінділер',consent:'Осы ашық силлабус үшін AxForge-қа рұқсат беру',
    revoke:'AxForge келісімін қайтарып алу',keepOff:'AxForge өшірулі қалсын',closed:'AxForge бұл материал үшін қолжетімді емес.',send:'Үзінділерді табу',
    intent:'Силлабус бөлімі',pending:'Жауап расталмады. Сұрау автоматты түрде қайталанбайды.',check:'Сақталған жауапты тексеру',
    saved:'Жауап курс чатының тарихында расталды.',savedLocal:'Жергілікті үзінділер сақталды. AxForge жауабы расталмады.',limited:'Ортақ лимитке жеттіңіз.',
    one:'Осы сынаққа бір сұрауға рұқсат берілген.',repeated:'Алдыңғы сұрау есепке алынған соң ғана жаңа сұрау қолжетімді.',
    invalid:'Расталған жауап сақталмады. Аяқталған сұрау лимитке есептелуі мүмкін.',
    chooseSource:'Алдымен AxForge үшін тексерілген ашық силлабусты таңдаңыз.',
    selectedSource:'AxForge үшін таңдалған ашық дереккөз',useSource:'Осы тексерілген ашық силлабусты таңдау',
    localLabel:'Уақытша жергілікті үзінділер (AI жауабы немесе сақталған тарих емес).',localInvalid:'AxForge расталған жауап бермеді; аяқталған сұрау есепке алынуы мүмкін.',
    localCancelled:'Сыртқы сұрау жіберілмей тоқтатылды.'},
}

export function AxForgePublicPanel({client,thread,locale,locked,selectedDocumentId,readyDocuments=[],onReceipt,onCheck,renderSource,accordionName,lazyOffer=false,separateWithdrawal=false,canShareNow=()=>true}) {
  const lang=Object.hasOwn(copy,locale) ? locale : 'en'
  const t=copy[lang]
  const [scope,setScope]=useState(null)
  const [explicitSource,setExplicitSource]=useState(null)
  const [localExcerpt,setLocalExcerpt]=useState(null)
  // Public Ax never depends on the primary provider being available. Its
  // choices are limited to the one approved source also present in the
  // currently verified Ready course inventory. An independent choice is
  // explicit, tied to source version+thread, and stored only for this panel.
  const reviewed=readyDocuments.find(row=>row.id===scope?.document_id && typeof row.title==='string' &&
    Number.isSafeInteger(row.version) && row.version>=1)
  const exactSelection=!!reviewed && (reviewed.id===selectedDocumentId ||
    explicitSource?.thread===thread && explicitSource.document===reviewed.id &&
    explicitSource.version===reviewed.version && explicitSource.notice===scope.notice.sha256)
  const [intent,setIntent]=useState('summary')
  const [status,setStatus]=useState('')
  const [busy,setBusy]=useState(false)
  const inflight=useRef(null)
  const pending=useRef(null)
  const life=useRef(null)
  const offerFlight=useRef(null),offerOpen=useRef(false),refreshQueued=useRef(false)
  const [offerChecking,setOfferChecking]=useState(false)

  useEffect(()=>{
    const span=new AbortController()
    life.current=span
    if (lazyOffer) setScope(null)
    else client.publicAxStatus(thread,{signal:span.signal}).then(next=>{
      if (!span.signal.aborted) setScope(next)
    }).catch(()=>{})
    return ()=>{span.abort();inflight.current?.abort();inflight.current=null;offerFlight.current?.abort();offerFlight.current=null}
  },[client,thread,lazyOffer])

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
      if (!signal.aborted && refreshQueued.current) {
        refreshQueued.current=false
        if (offerOpen.current && !pending.current) readOffer()
        else setOfferChecking(false)
      }
    }
  }

  function consent(accepted) {
    if (!scope || (accepted && (!scope.available || !exactSelection || scope.accepted || locked || !canShareNow()))) return
    if (!accepted) { setExplicitSource(null); setLocalExcerpt(null) }
    const expected_revision=scope.consent_revision
    if (!Number.isSafeInteger(expected_revision) || expected_revision<0) return
    perform(async signal=>{
      // No automatic positive replay, even after a conflict or lost ACK.
      // Refresh authoritative revision; only a new explicit click may accept.
      try {
        await client.publicAxConsent(thread,{accepted,notice_sha:scope.notice.sha256,expected_revision,
          ...(accepted?{document_id:scope.document_id}:{})},{idempotencyKey:crypto.randomUUID(),signal})
        signal.throwIfAborted()
        if (!accepted) setScope(old=>old && {...old,accepted:false,available:false,withdrawable:false})
      } catch (error) {
        if (signal.aborted) return
        setStatus('pending')
      }
      try {
        const next=await client.publicAxStatus(thread,{signal})
        if (!signal.aborted) setScope(next)
      } catch {
        if (!signal.aborted) setScope(old=>old && {...old,accepted:false,available:false,withdrawable:true})
      }
    })
  }

  async function refreshAfterKnown(signal, clearCode) {
    // Never reopen from a stale offer or after unknown usage. Only a fresh
    // authenticated positive read can reopen a bounded recurring control.
    setScope(old=>old && {...old,available:false})
    setStatus(clearCode)
    if (scope?.capacity_mode!=='bounded_nonrenewing') return
    try {
      const next=await client.publicAxStatus(thread,{signal})
      if (!signal.aborted && next.capacity_mode==='bounded_nonrenewing') setScope(next)
    } catch {
      // Preserve the verified result/revoke option, keep the next send closed.
    }
  }

  function send() {
    if (!scope?.available || !scope.accepted || !exactSelection || locked || pending.current || inflight.current || !canShareNow()) return
    const key=crypto.randomUUID()
    setLocalExcerpt(null)
    pending.current=key
    perform(async signal=>{
      try {
        const message=await client.publicAxSend(thread,{intent,language:lang,document_id:scope.document_id},{idempotencyKey:key,signal})
        signal.throwIfAborted()
        if (message.kind==='local_public_saved') {
          await onReceipt(message.receiptKey,message.message.id,signal)
          signal.throwIfAborted()
          pending.current=null
          await refreshAfterKnown(signal,'savedLocal')
          return
        }
        if (message.kind==='local_public_excerpt') {
          // This is not an AssistantMessage, never write history or report an
          // AxForge success. Only the known native terminal reply clears pending.
          pending.current=null
          setLocalExcerpt({thread,document:reviewed.id,version:reviewed.version,notice:scope.notice.sha256,...message})
          if (message.reason==='known_invalid') await refreshAfterKnown(signal,'')
          else setScope(old=>old && {...old,available:false})
          return
        }
        await onReceipt(key,message.id,signal)
        signal.throwIfAborted()
        pending.current=null
        await refreshAfterKnown(signal,'saved')
      } catch(error) {
        if (signal.aborted) return
        if (['assistant_daily_limit','assistant_rate_limit','unavailable_before_mark','route_unverified','capacity_unverified','personal_window_refresh'].includes(error?.code)) {
          pending.current=null
          if (error.code==='capacity_unverified') setScope(old=>old && {...old,available:false})
          setStatus(error?.code?.endsWith('_limit') || error.code==='capacity_unverified'?'limited':'closed')
        } else if (error?.code==='invalid' || error?.code==='discarded') {
          pending.current=null  // definite settled native result, never automatic resend
          await refreshAfterKnown(signal,'invalid')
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
        await refreshAfterKnown(signal,'saved')
      } else setStatus('pending')
    })
  }

  // In the compact menu the positive offer is read only on explicit
  // disclosure, and rechecked after a visit to the separate privacy scope.
  // A reserved/uncertain send remains in its existing receipt namespace.
  async function readOffer() {
    if (!life.current || life.current.signal.aborted || !offerOpen.current || pending.current) return
    setOfferChecking(true)
    if (inflight.current) {refreshQueued.current=true;return}
    offerFlight.current?.abort()
    const span=new AbortController()
    offerFlight.current=span
    const signal=AbortSignal.any([span.signal,life.current.signal])
    setScope(null);setStatus('')
    try {
      const next=await client.publicAxStatus(thread,{signal})
      if (!signal.aborted) setScope(next)
    } catch {if (!signal.aborted) setScope(null)}
    finally {
      if (offerFlight.current===span) {offerFlight.current=null;setOfferChecking(false)}
    }
  }
  function onToggle(event) {
    if (!lazyOffer || event.target!==event.currentTarget) return
    offerOpen.current=event.currentTarget.open
    if (!offerOpen.current) {
      // Cancel reads only: never abort the consent/write/receipt operation
      // merely because a disclosure or its containing sheet was closed.
      offerFlight.current?.abort();offerFlight.current=null;refreshQueued.current=false
      setOfferChecking(false)
      if (!pending.current && !inflight.current) setScope(null)
    } else readOffer()
  }
  const canShow=!!scope&&!offerChecking&&(scope.available||scope.withdrawable)
  if (!canShow && !lazyOffer) return null
  const localVisible=localExcerpt && scope?.accepted && exactSelection &&
    localExcerpt.thread===thread && localExcerpt.document===reviewed?.id &&
    localExcerpt.version===reviewed.version && localExcerpt.notice===scope.notice.sha256
  const checking=({en:'Checking availability…',ru:'Проверяем доступность…',kk:'Қолжетімділік тексерілуде…'})[lang]
  const withdrawElsewhere=({en:'To withdraw consent, open AxForge privacy above.',ru:'Для отзыва согласия откройте «Конфиденциальность AxForge» выше.',kk:'Келісімді қайтару үшін жоғарыдағы AxForge құпиялылығын ашыңыз.'})[lang]
  return <details name={accordionName} className="sc-assistant-panel" onToggle={onToggle}>
    <summary>{t.title} · AxForge</summary>
    {!canShow ? <p role="status">{busy||offerChecking?checking:t.closed}</p> : <>
    <p lang={lang}>{scope.notice.disclosure[lang]}</p>
    {scope.capacity_mode==='bounded_nonrenewing' && <small>{t.repeated}</small>}
    {scope.capacity_mode==='single_use_no_rollover' && <small>{t.one}</small>}
    {(scope.withdrawable || scope.available) && (separateWithdrawal?<small>{withdrawElsewhere}</small>:
      <button type="button" className="sc-action" disabled={busy} onClick={()=>consent(false)}>{scope.withdrawable?t.revoke:t.keepOff}</button>)}
    {scope.available && reviewed && <>
      <p>{t.selectedSource}: <span dir="auto">{reviewed.title}</span></p>
      {!exactSelection && <button type="button" className="sc-action" disabled={busy || locked || !!pending.current}
        onClick={()=>setExplicitSource({thread,document:reviewed.id,version:reviewed.version,notice:scope.notice.sha256})}>
        {t.useSource}</button>}
    </>}
    {scope.available && !exactSelection && <p role="status">{t.chooseSource}</p>}
    {scope.accepted ? <>
      {scope.available && exactSelection && <>
        <label>{t.intent}{' '}
          <select value={intent} onChange={e=>setIntent(e.target.value)} disabled={locked || busy || !!pending.current}>
            {publicAxIntents.map(value=><option value={value} key={value}>{publicAxQuestions[lang][value]}</option>)}
          </select>
        </label>
        <button type="button" className="sc-action" disabled={locked || busy || !!pending.current} onClick={send}>{t.send}</button>
      </>}
    </> : <button type="button" className="sc-action" disabled={locked || busy || !scope.available || !exactSelection} onClick={()=>consent(true)}>{t.consent}</button>}
    {localVisible && <section aria-live="polite">
      <p><strong>{t.localLabel}</strong></p>
      <p>{localExcerpt.reason==='known_invalid'?t.localInvalid:t.localCancelled}</p>
      {localExcerpt.citations.map((citation,index)=><div key={citation.chunk_id}>
        <blockquote dir="auto">{citation.quote}</blockquote>
        <small>{citation.page_or_section}</small>
        {renderSource?.(citation,index)}
      </div>)}
    </section>}
    </>}
    {!!pending.current && <button type="button" className="sc-action" disabled={busy} onClick={check}>{t.check}</button>}
    {!!status && <p role="status">{t[status]}</p>}
  </details>
}

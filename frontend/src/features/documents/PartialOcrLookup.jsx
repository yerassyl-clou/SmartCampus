import React,{useId,useLayoutEffect,useRef,useState} from 'react'
import {Action} from '../../app/components.jsx'
import {validPartialQuestion,partialSearchResult,partialCitationResult} from './partialOcrContract.js'
import './partialOcrLookup.css'

const words={
  launch:['Search recovered PDF pages','Поиск по восстановленным страницам PDF','Қалпына келтірілген PDF беттерінен іздеу'],
  title:['Recovered PDF pages · local lookup','Восстановленные страницы PDF · локальный поиск','Қалпына келтірілген PDF беттері · жергілікті іздеу'],
  close:['Close local lookup','Закрыть локальный поиск','Жергілікті іздеуді жабу'],
  disclosure:['Only recovered PDF pages are available. Missing page(s): {pages}. Local excerpts, not a complete answer. Not saved.','Доступны только восстановленные страницы PDF. Отсутствуют: {pages}. Локальные фрагменты, не полный ответ. Не сохраняется.','PDF-тің тек қалпына келтірілген беттері қолжетімді. Жетіспейтін беттер: {pages}. Жергілікті үзінділер, толық жауап емес. Сақталмайды.'],
  prompt:['Question about these recovered pages','Вопрос по этим восстановленным страницам','Осы қалпына келтірілген беттер туралы сұрақ'],
  hint:['Search this file only. Original text; no external AI, no chat history.','Поиск только в этом файле. Исходный текст, без внешнего ИИ и истории чата.','Тек осы файлдан іздеу. Түпнұсқа мәтін, сыртқы ЖИ және чат тарихы жоқ.'],
  search:['Find local excerpts','Найти локальные фрагменты','Жергілікті үзінділерді табу'],
  busy:['Searching recovered pages…','Поиск по восстановленным страницам…','Қалпына келтірілген беттерден ізделуде…'],
  question:['Question','Вопрос','Сұрақ'],
  found:['Matching literal excerpts','Найденные дословные фрагменты','Сәйкес сөзбе-сөз үзінділер'],
  no_matching_excerpt:['No matching excerpt was found in the recovered pages. Missing pages were not searched.','На восстановленных страницах подходящих фрагментов не найдено. Поиск по отсутствующим страницам не выполнялся.','Қалпына келтірілген беттерден сәйкес үзінді табылмады. Жетіспейтін беттер ізделмеді.'],
  search_limited:['The local scan could not complete safely. No answer was produced. You may explicitly try again.','Не удалось безопасно завершить локальный поиск. Ответ не сформирован. Можно повторить поиск вручную.','Жергілікті іздеуді қауіпсіз аяқтау мүмкін болмады. Жауап жасалмады. Қолмен қайталап көре аласыз.'],
  page:['PDF page','Страница PDF','PDF беті'],
  reopen:['Verify excerpt again','Повторно проверить фрагмент','Үзіндіні қайта тексеру'],
  checking:['Verifying exact original excerpt…','Проверяем исходный фрагмент…','Түпнұсқа үзінді тексерілуде…'],
  verified:['Reverified excerpt','Повторно проверенный фрагмент','Қайта тексерілген үзінді'],
  original:['Original lookup question','Исходный вопрос поиска','Бастапқы іздеу сұрағы'],
  limit:['Enter 1–180 characters.','Введите от 1 до 180 символов.','1–180 таңба енгізіңіз.'],
  rate:['Local search is temporarily busy. This is not an AI quota. Try again manually.','Локальный поиск временно занят. Это не квота ИИ. Повторите поиск вручную.','Жергілікті іздеу уақытша бос емес. Бұл ЖИ квотасы емес. Қолмен қайталап көріңіз.'],
  unavailable:['The source could not be verified now. No answer was produced. Try again manually.','Сейчас не удалось проверить источник. Ответ не сформирован. Можно повторить вручную.','Қазір дереккөзді тексеру мүмкін болмады. Жауап жасалмады. Қолмен қайталап көріңіз.'],
  invalid_request:['The lookup request is invalid. Check the question and language, then try again manually.','Запрос поиска некорректен. Проверьте вопрос и язык, затем повторите вручную.','Іздеу сұрауы жарамсыз. Сұрақ пен тілді тексеріп, қолмен қайталаңыз.'],
  gone:['This recovered source is no longer available. Refresh Course materials and select the current file.','Этот восстановленный источник больше недоступен. Обновите материалы курса и выберите текущий файл.','Бұл қалпына келтірілген дереккөз енді қолжетімсіз. Курс материалдарын жаңартып, ағымдағы файлды таңдаңыз.'],
  changed:['The recovered PDF version changed. Previous temporary questions and excerpts were cleared. Refresh Course materials.','Версия восстановленного PDF изменилась. Предыдущие временные вопросы и фрагменты очищены. Обновите материалы курса.','Қалпына келтірілген PDF нұсқасы өзгерді. Бұрынғы уақытша сұрақтар мен үзінділер тазартылды. Курс материалдарын жаңартыңыз.'],
  incomplete:['The retained PDF content could not be verified. No excerpt was provided. Refresh Course materials.','Не удалось проверить сохранённое содержимое PDF. Фрагмент не предоставлен. Обновите материалы курса.','Сақталған PDF мазмұнын тексеру мүмкін болмады. Үзінді берілмеді. Курс материалдарын жаңартыңыз.'],
  citation_unavailable:['This exact excerpt proof is no longer available. Temporary results were cleared. Refresh Course materials to start a new lookup.','Подтверждение этого фрагмента больше недоступно. Временные результаты очищены. Обновите материалы курса для нового поиска.','Осы нақты үзіндінің дәлелі енді қолжетімсіз. Уақытша нәтижелер тазартылды. Жаңа іздеу үшін курс материалдарын жаңартыңыз.'],
  proof:['The response proof did not match this selected PDF. No excerpts are shown. Refresh Course materials.','Ответ не соответствует выбранному PDF. Фрагменты не показаны. Обновите материалы курса.','Жауап дәлелі таңдалған PDF-ке сәйкес келмеді. Үзінділер көрсетілмейді. Курс материалдарын жаңартыңыз.'],
  access:['Workspace access is no longer verified. Temporary results were cleared.','Доступ к рабочему пространству больше не подтверждён. Временные результаты очищены.','Жұмыс кеңістігіне қолжетімділік енді расталмаған. Уақытша нәтижелер тазартылды.'],
  blockedVersion:['Lookup remains off until a new verified receipt is available. You can select a different recovered PDF or re-upload the file.','Поиск отключён до появления нового подтверждённого источника. Можно выбрать другой восстановленный PDF или загрузить файл повторно.','Жаңа расталған дереккөз қолжетімді болғанша іздеу өшірулі. Басқа қалпына келтірілген PDF таңдауға немесе файлды қайта жүктеуге болады.'],
  refresh:['Refresh Course materials','Обновить материалы курса','Курс материалдарын жаңарту'],
  recent:['Only the last 12 temporary lookups are shown.','Показаны только последние 12 временных запросов.','Тек соңғы 12 уақытша сұрау көрсетіледі.'],
}
export function partialLookupLabel(locale,key,pages=[]){
  const lang=locale==='ru'?1:locale==='kk'?2:0
  return (words[key]?.[lang]??'').replace('{pages}',pages.join(', '))
}
function failure(error){
  const status=error?.status,code=error?.code
  if(status===401||status===403||error?.name==='AbortError')return 'access'
  if(status===404)return 'gone'
  if(status===409)return code==='partial_source_changed'?'changed':code==='text_incomplete'?'incomplete':code==='partial_citation_unavailable'?'citation_unavailable':'proof'
  if(status===429)return 'rate'
  if(status===422||code==='invalid_request')return 'invalid_request'
  if(status>=500||code==='network'||error?.name==='TimeoutError')return 'unavailable'
  return 'proof'
}
const invalidating=new Set(['access','gone','changed','incomplete','citation_unavailable','proof'])
const maxTurns=12

export default function PartialOcrLookup({client,courseId,scope,locale,denied,onClose,onInvalidated,onRefresh}){
  const id=useId(),heading=useRef(null),verifiedHeading=useRef(null),latestTurn=useRef(null),inputRef=useRef(null),flight=useRef(null),live=useRef(false),sequence=useRef(0),closing=useRef(onClose)
  closing.current=onClose
  const [question,setQuestion]=useState(''),[turns,setTurns]=useState([]),[busy,setBusy]=useState(false),[invalid,setInvalid]=useState(''),[evidence,setEvidence]=useState(null)
  const t=key=>partialLookupLabel(locale,key,scope.missing_pages)
  const count=[...question].length,valid=validPartialQuestion(question)
  function abort(){flight.current?.controller.abort();flight.current=null}
  function close(restore=true){abort();setQuestion('');setTurns([]);setEvidence(null);closing.current(restore)}
  useLayoutEffect(()=>{
    live.current=true;heading.current?.focus()
    const leave=()=>close(false)
    const restored=event=>{if(event.persisted)close(false)}
    window.addEventListener('popstate',leave);window.addEventListener('pagehide',leave);window.addEventListener('pageshow',restored)
    return ()=>{live.current=false;abort();window.removeEventListener('popstate',leave);window.removeEventListener('pagehide',leave);window.removeEventListener('pageshow',restored)}
  },[])
  useLayoutEffect(()=>{if(evidence?.citation)verifiedHeading.current?.focus()},[evidence])
  useLayoutEffect(()=>{
    const last=turns.at(-1)
    // Reveal the completed lookup on a phone without stealing focus or
    // scrolling away from the user's next question in progress.
    if(last&&last.status!=='waiting'&&!question&&document.activeElement!==inputRef.current)
      latestTurn.current?.scrollIntoView({block:'start'})
  },[turns])
  const isCurrent=req=>live.current&&!req.controller.signal.aborted&&flight.current===req
  function begin(){
    if(!live.current||invalid||flight.current)return null
    const req={controller:new AbortController(),generation:++sequence.current}
    flight.current=req;setBusy(true);return req
  }
  function finish(req){if(isCurrent(req)){flight.current=null;setBusy(false)}}
  function updateTurn(turnId,patch){setTurns(previous=>previous.map(turn=>turn.id===turnId?{...turn,...patch}:turn))}
  function invalidate(kind,error){
    setQuestion('');setTurns([]);setEvidence(null);setInvalid(kind)
    onInvalidated(kind)
    if(kind==='access'&&[401,403].includes(error?.status))denied(error)
  }
  async function search(event){
    event.preventDefault()
    if(!valid||invalid)return
    const req=begin();if(!req)return
    const original=Object.freeze({question,locale,receipt:scope.receipt})
    const turn={id:req.generation,original,status:'waiting',citations:[]}
    setTurns(previous=>[...previous.slice(-(maxTurns-1)),turn]);setQuestion('');setEvidence(null)
    try{
      const {data}=await client.searchPartialDocument(courseId,scope.id,original,{signal:req.controller.signal})
      if(!isCurrent(req))return
      const result=partialSearchResult(data,scope,original.locale)
      updateTurn(turn.id,result)
    }catch(error){
      if(!isCurrent(req))return
      const kind=failure(error)
      if(invalidating.has(kind))invalidate(kind,error)
      else updateTurn(turn.id,{status:kind,citations:[]})
    }finally{finish(req)}
  }
  async function reopen(turn,proof){
    const req=begin();if(!req)return
    const original=turn.original
    const input=Object.freeze({...original,chunk_index:proof.chunk_index,quote_start:proof.quote_start,quote_end:proof.quote_end,quote_sha256:proof.quote_sha256})
    setEvidence({turnId:turn.id,status:'checking'})
    try{
      const {data}=await client.openPartialCitation(courseId,scope.id,input,{signal:req.controller.signal})
      if(!isCurrent(req))return
      const citation=partialCitationResult(data,scope,original.locale,proof)
      setEvidence({turnId:turn.id,citation})
    }catch(error){
      if(!isCurrent(req))return
      const kind=failure(error)
      if(invalidating.has(kind))invalidate(kind,error)
      else setEvidence({turnId:turn.id,status:kind})
    }finally{finish(req)}
  }
  const disclosure=<p className="sc-partial-disclosure">{t('disclosure')}</p>
  return <section className="sc-partial-lookup" aria-labelledby={id+'-heading'} onKeyDown={event=>{
    if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close()}
  }}>
    <header className="sc-partial-lookup-header">
      <h3 id={id+'-heading'} ref={heading} tabIndex={-1}>{t('title')}</h3>
      <Action onClick={()=>close()}>{t('close')}</Action>
    </header>
    <p className="sc-partial-file"><bdi>{scope.title}</bdi></p>
    {disclosure}
    {invalid?<div className="sc-partial-invalid"><p role="alert">{t(invalid)}</p>
      {invalid!=='access'&&<Action onClick={()=>{abort();onRefresh()}}>{t('refresh')}</Action>}</div>:<>
      <form className="sc-partial-form" onSubmit={search}>
        <label htmlFor={id+'-question'}>{t('prompt')}</label>
        <p id={id+'-hint'}>{t('hint')}</p>
        <textarea ref={inputRef} id={id+'-question'} rows={3} value={question} onChange={event=>setQuestion(event.target.value)} dir="auto"
          autoComplete="off" aria-invalid={!!question&&!valid} aria-describedby={id+'-hint '+id+'-limit'}/>
        <div className="sc-partial-form-foot"><small id={id+'-limit'}>{count}/180 {!!question&&!valid&&t('limit')}</small>
          <Action primary type="submit" disabled={busy||!valid}>{busy?t('busy'):t('search')}</Action></div>
      </form>
      {!!turns.length&&<div className="sc-partial-turns" role="log" aria-label={t('title')} aria-live="polite">
        {turns.length===maxTurns&&<p>{t('recent')}</p>}
        {turns.map((turn,index)=><article key={turn.id} ref={index===turns.length-1?latestTurn:null} className="sc-partial-turn">
          <h4>{t('question')}</h4><p className="sc-partial-question" dir="auto">{turn.original.question}</p>
          {disclosure}
          {turn.status==='partial_excerpt'?<>
            <h4>{t('found')}</h4>
            {turn.citations.map(citation=><figure key={citation.quote_sha256} className="sc-partial-quote">
              <figcaption>{t('page')} {citation.page} · <code>{citation.locator}</code></figcaption>
              <blockquote dir="auto">{citation.quote}</blockquote>
              <Action disabled={busy} onClick={()=>reopen(turn,citation)} aria-label={t('reopen')+' · '+citation.locator}>{t('reopen')}</Action>
            </figure>)}
          </>:<p role={['waiting','no_matching_excerpt','search_limited'].includes(turn.status)?'status':'alert'}>{t(turn.status==='waiting'?'busy':turn.status)}</p>}
          {evidence?.turnId===turn.id&&<section className="sc-partial-evidence" aria-label={t('verified')}>
            {evidence.citation?<>
              <h4 tabIndex={-1} ref={verifiedHeading}>{t('verified')}</h4>
              <p>{t('original')}: <bdi>{turn.original.question}</bdi></p>
              {disclosure}
              <figure><figcaption>{t('page')} {evidence.citation.page} · <code>{evidence.citation.locator}</code></figcaption>
                <blockquote dir="auto">{evidence.citation.quote}</blockquote></figure>
            </>:<><p role="status">{t(evidence.status)}</p>{disclosure}</>}
          </section>}
        </article>)}
      </div>}
    </>}
  </section>
}

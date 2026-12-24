import React,{useEffect,useRef,useState} from 'react'
import {Action} from '../../app/components.jsx'

const labels={
  en:['Google Gemini Free privacy','Allow eligible Gemini questions','Withdraw Gemini consent','Accepted','Not accepted','Gemini is currently unavailable. Other eligible help remains available.','Could not check Gemini consent.','Retry'],
  ru:['Конфиденциальность Google Gemini Free','Разрешить допустимые запросы Gemini','Отозвать согласие Gemini','Согласие дано','Согласие не дано','Gemini сейчас недоступен. Другие допустимые способы помощи остаются.','Не удалось проверить согласие Gemini.','Повторить'],
  kk:['Google Gemini Free құпиялығы','Рұқсат етілген Gemini сұрақтарына келісу','Gemini келісімін қайтарып алу','Келісім берілді','Келісім берілген жоқ','Gemini қазір қолжетімсіз. Басқа рұқсат етілген көмек қолжетімді.','Gemini келісімін тексеру мүмкін болмады.','Қайталау'],
}
const prompts={
  en:['What is the grade breakdown?','Please summarize this syllabus.','Please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable.'],
  ru:['Какая разбалловка?','Расскажи о содержании курса.','Кратко изложи силлабус: цель курса, распределение баллов, срок сдачи и итоговое задание.'],
  kk:['Пәннің бағалау жүйесі?','Пәннің мазмұнын түсіндір.','Осы силлабусты қысқаша сипатта: пәннің мақсаты, ұпайлардың бөлінуі, тапсыру мерзімі және қорытынды тапсырма.'],
}
const suggestionLabel={en:'Auto questions (Gemini only when eligible)',ru:'Вопросы Auto (Gemini только при допуске)',kk:'Auto сұрақтары (Gemini тек рұқсат етілсе)'}
export function GeminiPrivacy({client,locale,locked=false,draftLocked=false,wireEnabled=false,onChooseQuestion}) {
  const t=labels[locale]||labels.en
  const [state,setState]=useState(null),[error,setError]=useState(false),[busy,setBusy]=useState(false)
  const req=useRef(null),intent=useRef(null)
  const ready=state?.ready===true && wireEnabled===true
  async function read() {
    req.current?.abort()
    const c=new AbortController();req.current=c
    setError(false)
    try { const next=await client.geminiPrivacy({signal:c.signal});if (!c.signal.aborted)setState(next) }
    catch { if (!c.signal.aborted)setError(true) }
  }
  // With wire off, the privacy disclosure remains visible but loads only when
  // opened. A dormant provider adds no login/chat startup request.
  useEffect(()=>{setState(null);setError(false);setBusy(false);intent.current=null;if(wireEnabled)read();return()=>req.current?.abort()},[client])
  async function change(accepted) {
    if (busy || !state || (accepted && (locked||!ready)) || (!accepted&&!state.accepted)) return
    setBusy(true);setError(false)
    req.current?.abort()
    const c=new AbortController();req.current=c
    if (!intent.current || intent.current.accepted!==accepted || intent.current.revision!==state.revision)
      intent.current={accepted,revision:state.revision,key:crypto.randomUUID()}
    try {
      const next=await client.geminiConsent(accepted,{idempotencyKey:intent.current.key,expectedRevision:intent.current.revision,signal:c.signal})
      if (!c.signal.aborted) {setState(next);intent.current=null}
    } catch {if (!c.signal.aborted)setError(true)}
    finally {if (req.current===c&&!c.signal.aborted)setBusy(false)}
  }
  return <details onToggle={event=>{if(event.currentTarget.open&&!busy&&(!ready||error))read()}}>
    <summary>{t[0]}</summary>
    {error&&<p role="status">{t[6]} <Action type="button" disabled={busy} onClick={read}>{t[7]}</Action></p>}
    {state&&<>
      <p lang={locale}>{state.text[locale]||state.text.en}</p>
      <p role="status">{state.accepted?t[3]:t[4]}</p>
      {!ready&&<p>{t[5]}</p>}
      {state.accepted
        ? <Action type="button" disabled={busy} onClick={()=>change(false)}>{t[2]}</Action>
        : ready&&<Action type="button" disabled={busy||locked} onClick={()=>change(true)}>{t[1]}</Action>}
      {ready&&state.accepted&&onChooseQuestion&&<div>
        <p>{suggestionLabel[locale]||suggestionLabel.en}</p>
        {(prompts[locale]||prompts.en).map(q=><Action key={q} type="button" disabled={locked||draftLocked||busy}
          onClick={()=>onChooseQuestion(q)}>{q}</Action>)}
      </div>}
    </>}
  </details>
}

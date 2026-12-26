import React from 'react'
import {useGeminiReadiness} from './useGeminiReadiness.js'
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
export function GeminiPrivacy({client,locale,locked=false,draftLocked=false,wireEnabled=false,onChooseQuestion,readiness}) {
  const t=labels[locale]||labels.en
  // Standalone privacy-only entry points retain lazy reading. The course
  // chat supplies its one shared, scope-scoped readiness view instead.
  const standalone=useGeminiReadiness({client,scope:client,discover:!readiness&&wireEnabled})
  const view=readiness||standalone
  const {state,error,busy,checking,read,change}=view
  const ready=view.ready&&wireEnabled===true
  const checkingText={en:'Checking Gemini readiness…',ru:'Проверяем доступность Gemini…',kk:'Gemini қолжетімділігі тексерілуде…'}[locale]||'Checking Gemini readiness…'
  const withdrawalText={en:'Withdrawal is not confirmed. No new Gemini request is permitted until checked.',ru:'Отзыв не подтверждён. Новые запросы Gemini недопустимы до проверки.',kk:'Келісімді қайтару расталмады. Тексеру аяқталғанша жаңа Gemini сұрауларына рұқсат жоқ.'}[locale]||'Withdrawal is not confirmed.'
  return <details onToggle={event=>{if(event.currentTarget.open&&!busy&&!checking&&(!state||error||!wireEnabled))read()}}>
    <summary>{t[0]}</summary>
    {checking&&<p role="status">{checkingText}</p>}
    {state?.withdrawalUnconfirmed&&<p role="status">{withdrawalText}</p>}
    {error&&<p role="status">{t[6]} <Action type="button" disabled={busy} onClick={read}>{t[7]}</Action></p>}
    {state&&<>
      <p lang={locale}>{state.text[locale]||state.text.en}</p>
      <p role="status">{state.accepted?t[3]:t[4]}</p>
      {!ready&&!checking&&!busy&&<p>{t[5]}</p>}
      {state.accepted
        ? <Action type="button" disabled={busy} onClick={()=>change(false)}>{t[2]}</Action>
        : ready&&<Action type="button" disabled={busy||locked||!ready} onClick={()=>change(true)}>{t[1]}</Action>}
      {ready&&state.accepted&&onChooseQuestion&&<div>
        <p>{suggestionLabel[locale]||suggestionLabel.en}</p>
        {(prompts[locale]||prompts.en).map(q=><Action key={q} type="button" disabled={locked||draftLocked||busy}
          onClick={()=>onChooseQuestion(q)}>{q}</Action>)}
      </div>}
    </>}
  </details>
}

import React, {useEffect,useId,useLayoutEffect,useRef,useState} from 'react'
import {Glyph} from '../../app/Glyph.jsx'
import {Action} from '../../app/components.jsx'

const strings = {
  settings:['Chat settings','Настройки чата','Чат параметрлері'],
  historyEmpty:['No conversations yet. Your first question starts one.','Пока нет диалогов. Задайте первый вопрос, чтобы начать.','Әзірге әңгіме жоқ. Бірінші сұрағыңызды қойыңыз.'],
  checking:['Checking AI availability…','Проверяем доступность ИИ…','ЖИ қолжетімділігі тексерілуде…'],
  unknown:['AI status unknown','Статус ИИ неизвестен','ЖИ күйі белгісіз'],
  unknownDetail:['Could not verify the AI service status. Check again to see current options.','Не удалось проверить состояние ИИ. Повторите проверку, чтобы увидеть доступные режимы.','ЖИ қызметінің күйін тексеру мүмкін болмады. Қолжетімді режимдерді көру үшін қайта тексеріңіз.'],
  refresh:['Check availability','Проверить доступность','Қолжетімділікті тексеру'],
  local:['Local search','Локальный поиск','Жергілікті іздеу'],
  ordinary:['Ordinary chat','Обычный чат','Кәдімгі чат'],
  consent:['Review AI consent','Согласие на внешний ИИ','Сыртқы ЖИ-ге келісім'],
  choose:['Choose a syllabus','Выберите силлабус','Силлабусты таңдаңыз'],
  quota:['AI daily limit reached','Дневной лимит ИИ исчерпан','ЖИ күндік шегіне жетті'],
  checkTurn:['Check status','Проверить статус','Күйін тексеру'],
  sendPending:['This question may still be processing. Check its status; it will not be sent again.','Вопрос, возможно, ещё обрабатывается. Проверьте его статус: повторной отправки не будет.','Сұрақ әлі өңделіп жатуы мүмкін. Күйін тексеріңіз: ол қайта жіберілмейді.'],
  nextDraft:['You can draft your next question. Resolve the current question before sending another.','Можно написать следующий вопрос. Перед отправкой завершите текущий.','Келесі сұрақты жаза аласыз. Жібермес бұрын ағымдағы сұрақты аяқтаңыз.'],
  localReady:['A local answer can be checked without sending another AI request.','Можно проверить локальный ответ без нового запроса к ИИ.','ЖИ-ге жаңа сұрау жібермей, жергілікті жауапты тексеруге болады.'],
  finishLocal:['Find a local answer','Найти локальный ответ','Жергілікті жауапты табу'],
  autoMode:['Automatic search','Автоматический поиск','Автоматты іздеу'],
  autoEligible:['AI if needed','ИИ при необходимости','Қажет болса, ЖИ'],
  autoDeclareSyllabus:['The file is ready but was not marked as a syllabus. Open Materials, mark it as a syllabus, then ask a new question. This question was not resent.',
    'Файл готов, но не отмечен как силлабус. Откройте Материалы, отметьте силлабус и задайте новый вопрос. Этот вопрос не отправляли повторно.',
    'Файл дайын, бірақ силлабус ретінде белгіленбеген. Материалдарды ашып, силлабус ретінде белгілеңіз де, жаңа сұрақ қойыңыз. Бұл сұрақ қайта жіберілген жоқ.'],
  autoSourceUnresolved:['The material could not be matched to this question. Check course materials or ask about one specific topic. The question was not resent.','Не удалось сопоставить материал с вопросом. Проверьте материалы курса или уточните тему. Вопрос не отправляли повторно.','Материалды сұрақпен сәйкестендіру мүмкін болмады. Курс материалдарын тексеріңіз немесе бір тақырыпты нақтылаңыз. Сұрақ қайта жіберілген жоқ.'],
  autoGenerating:['Preparing an AI answer…','Готовим ответ ИИ…','ЖИ жауабы дайындалуда…'],
  autoSearching:['Searching course materials…','Ищем в материалах курса…','Курс материалдарынан ізделуде…'],
  autoChooseSource:['Choose the exact syllabus in Chat settings and ask again.','Выберите нужный силлабус в настройках чата и задайте вопрос снова.','Чат параметрлерінде нақты силлабусты таңдап, сұрақты қайта қойыңыз.'],
  autoResultRemoved:['The saved result is no longer available. You can ask a new question.','Сохранённый результат больше недоступен. Можно задать новый вопрос.','Сақталған нәтиже енді қолжетімсіз. Жаңа сұрақ қоя аласыз.'],
  autoChangedSource:['The selected material changed. Confirm your source in Chat settings and ask again.','Выбранный материал изменился. Проверьте источник в настройках чата и задайте вопрос снова.','Таңдалған материал өзгерді. Чат параметрлерінде дереккөзді тексеріп, сұрақты қайта қойыңыз.'],
  autoSourceMissing:['No suitable course document was found. Open course materials to select or add one.','Подходящий документ не найден. Откройте материалы курса, чтобы выбрать или загрузить его.','Курсқа сәйкес құжат табылмады. Оны таңдау не жүктеу үшін курс материалдарын ашыңыз.'],
  autoWaitSource:['The document is still processing. Wait until it is ready.','Документ ещё обрабатывается. Дождитесь его готовности.','Құжат әлі өңделуде. Дайын болғанша күтіңіз.'],
  autoNoEvidence:['There is not enough evidence to verify an answer. Try naming a specific topic or choosing a course material.','Не удалось подтвердить ответ по материалам курса. Уточните тему или выберите нужный документ.','Курс материалдары бойынша жауап расталмады. Тақырыпты нақтылаңыз немесе қажетті құжатты таңдаңыз.'],
  autoSelectedNoEvidence:['There is not enough evidence to verify an answer from the selected material. Try a more specific question or review the material. The question was not resent.','Не удалось подтвердить ответ по выбранному материалу. Задайте более конкретный вопрос или проверьте материал. Вопрос не отправляли повторно.','Таңдалған материал бойынша жауап расталмады. Нақтырақ сұрақ қойыңыз немесе материалды тексеріңіз. Сұрақ қайта жіберілген жоқ.'],
  autoReviewNoEvidence:['Could not verify an answer. The information may still be in your material. Check the relevant section. Your question was not resent.',
    'Не удалось подтвердить ответ. Это не значит, что его нет в материале. Проверьте нужный раздел. Повторной отправки не было.',
    'Жауапты растау мүмкін болмады. Ақпарат материалда болуы мүмкін. Қажетті бөлімді тексеріңіз. Сұрақ қайта жіберілген жоқ.'],
  autoReviewAmbiguous:['The material could not be matched to this question. The information may still be in your material. Check the relevant section. Your question was not resent.',
    'Не удалось сопоставить материал с вопросом. Это не значит, что нужной информации нет в материале. Проверьте нужный раздел. Повторной отправки не было.',
    'Материалды сұрақпен сәйкестендіру мүмкін болмады. Ақпарат материалда болуы мүмкін. Қажетті бөлімді тексеріңіз. Сұрақ қайта жіберілген жоқ.'],
  externalCount:['External AI requests used today: {used}/{limit}','Внешние запросы ИИ за сегодня: {used}/{limit}','Бүгін пайдаланылған сыртқы ЖИ сұраулары: {used}/{limit}'],
  autoBusy:['Another question is being processed. Check its status before sending a new one.','Другой вопрос ещё обрабатывается. Проверьте его статус перед новой отправкой.','Басқа сұрақ өңделуде. Жаңа сұрақ жібермей тұрып оның күйін тексеріңіз.'],
  autoInvalidOutput:['The AI answer could not be verified against the syllabus, and no local answer is available. Review the syllabus or ask a more specific question. This question was not resent.',
    'Не удалось сверить ответ ИИ с силлабусом, а локальный ответ недоступен. Проверьте силлабус или уточните вопрос. Повторной отправки не было.',
    'ЖИ жауабы силлабус бойынша расталмады, жергілікті жауап та қолжетімсіз. Силлабусты қарап шығыңыз немесе сұрақты нақтылаңыз. Сұрақ қайта жіберілген жоқ.'],
  autoUnavailable:['Automatic search is temporarily unavailable. This question was not resent.','Автоматический поиск временно недоступен. Этот вопрос не был отправлен повторно.','Автоматты іздеу уақытша қолжетімсіз. Бұл сұрақ қайта жіберілген жоқ.'],
  budgetRemaining:['{percent}% of today’s AI budget left','Осталось {percent}% дневного бюджета ИИ','ЖИ-дің күндік бюджетінің {percent}%-ы қалды'],
  budgetLimited:['Available AI capacity is limited','Доступный ресурс ИИ ограничен','Қолжетімді ЖИ ресурсы шектеулі'],
  budgetUnknown:['AI budget unavailable','Бюджет ИИ недоступен','ЖИ бюджеті қолжетімсіз'],
  budgetTitle:['AI budget · Cloudflare','Бюджет ИИ · Cloudflare','ЖИ бюджеті · Cloudflare'],
  personalBudget:['Cloudflare personal budget','Личный бюджет Cloudflare','Cloudflare жеке бюджеті'],
  budgetNotReported:['Balance not reported','Остаток недоступен','Қалдық көрсетілмеген'],
  quotaSeparate:['Local answers do not use external AI. Gemini and other providers have separate limits; their balance is not included.','Локальные ответы не расходуют внешний ИИ. У Gemini и других провайдеров отдельные лимиты; их остаток здесь не учитывается.','Жергілікті жауаптар сыртқы ЖИ-ді пайдаланбайды. Gemini және басқа провайдерлердің шектері бөлек; олардың қалдығы бұл жерде есептелмейді.'],
  budgetEntitlement:['Daily share','Дневная доля','Күндік үлес'],
  budgetSpent:['Accounted','Учтено','Есептелді'],
  budgetHeld:['Reserved','Зарезервировано','Резервте'],
  budgetBurst:['Additional shared capacity is available.','Дополнительный общий ресурс доступен.','Қосымша ортақ ресурс қолжетімді.'],
  budgetNoBurst:['No additional shared capacity.','Дополнительного общего ресурса нет.','Қосымша ортақ ресурс жоқ.'],
  budgetReset:['Resets at {time} (Almaty)','Сброс в {time} (Алматы)','Қалпына келтіру уақыты: {time} (Алматы)'],
  wait:['Checking your request…','Проверяем запрос…','Сұрау тексерілуде…'],
  busy:['AI is busy','ИИ занят','ЖИ бос емес'],
  retry:['Request needs attention','Проверьте состояние запроса','Сұраудың күйін тексеріңіз'],
  active:['External AI','Внешний ИИ','Сыртқы ЖИ'],
  file:['Checking materials…','Проверяем материалы…','Материалдар тексерілуде…'],
  changed:['Material changed · check again','Материал изменился · перепроверить','Материал өзгерді · қайта тексеріңіз'],
  fileError:['Could not check materials','Не удалось проверить материалы','Материалдар тексерілмеді'],
  needPartial:['Partly recognized','Распознано частично','Ішінара танылды'],
  needReadable:['Text unavailable','Текст недоступен','Мәтін қолжетімсіз'],
  needReady:['A ready syllabus is needed','Нужен готовый силлабус','Дайын силлабус қажет'],
  needDeclaration:['Mark file as syllabus','Отметьте файл как силлабус','Файлды силлабус ретінде белгілеңіз'],
  aiPrivacy:['AI and privacy','ИИ и конфиденциальность','ЖИ және құпиялылық'],
  accountAIPrivacy:['All AI and privacy settings','Все настройки ИИ и конфиденциальности','ЖИ және құпиялылықтың барлық параметрлері'],
  sourceSyllabus:['Syllabus','Силлабус','Силлабус'],
  sourceMaterial:['Material','Материал','Материал'],
  ready:['Ready','Готов','Дайын'],
  saved:['Copied','Скопировано','Көшірілді'],
  copy:['Copy answer','Скопировать ответ','Жауапты көшіру'],
  notCopied:['Copy unavailable. Select the answer to copy it.','Не удалось скопировать. Выделите текст ответа вручную.','Көшіру мүмкін болмады. Жауап мәтінін өзіңіз таңдаңыз.'],
  hints:['Try a question','Примеры вопросов','Сұрақ мысалдары'],
  sources:['Sources','Источники','Дереккөздер'],
  courseMaterials:['Course materials','Материалы курса','Курс материалдары'],
}
export function v3text(locale,key) { return strings[key][({ru:1,kk:2})[locale]??0] }

// This is the server's own-actor, same-day Cloudflare allocation. Never
// synthesize a percentage from the legacy request count or another provider.
export function CompactCfBudget({budget,locale}) {
  const v=key=>v3text(locale,key)
  const known=budget && (budget.state==='available' || budget.state==='limited')
  return <div className="sc-v3-quota-strip" data-state={known?budget.state:'unknown'}>
    <span>{v('personalBudget')}</span>
    {known ? <>
      <meter min={0} max={100} value={budget.remainingPercent} aria-label={v('personalBudget')}/>
      <strong>{budget.remainingPercent}%</strong>
      {budget.state==='limited' && <small>{v('budgetLimited')}</small>}
    </> : <small>{v('budgetNotReported')}</small>}
  </div>
}

export function AiBudget({budget,locale,active}) {
  if (budget===undefined) return null
  const v=key=>v3text(locale,key)
  if (!budget || budget.state==='unavailable' || !active) return <p role="status">{v('budgetUnknown')}</p>
  const label=v('budgetRemaining').replace('{percent}',budget.remainingPercent)
  const number=new Intl.NumberFormat(locale)
  const time=new Intl.DateTimeFormat(locale,{timeZone:'Asia/Almaty',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
    .format(new Date(budget.resetsAt))
  return <details className="sc-v3-budget">
    <summary>{v('budgetTitle')}</summary>
    {budget.state==='limited' ? <p role="status">{v('budgetLimited')}</p> :
      <div className="sc-v3-budget-meter"><span>{label}</span>
        <meter min={0} max={100} value={budget.remainingPercent} aria-label={label}/></div>}
    <dl>
      <div><dt>{v('budgetEntitlement')}</dt><dd>{number.format(budget.entitlement)}</dd></div>
      <div><dt>{v('budgetSpent')}</dt><dd>{number.format(budget.accounted)}</dd></div>
      <div><dt>{v('budgetHeld')}</dt><dd>{number.format(budget.held)}</dd></div>
    </dl>
    <p>{v(budget.burst?'budgetBurst':'budgetNoBurst')}</p>
    <p>{v('quotaSeparate')}</p>
    <p>{v('budgetReset').replace('{time}',time)}</p>
  </details>
}

/** A native sheet keeps its children mounted: closing settings must not abort
 * a consent write, forget a reserved operation, or reset an optional adapter. */
export function ChatSheet({open,close,title,closeLabel,children,kind,trigger}) {
  const node=useRef(null), titleId=useId()
  useLayoutEffect(()=>{
    if (!open) return
    const dialog=node.current, opener=trigger.current??document.activeElement
    dialog.showModal()
    dialog.querySelector('button')?.focus({preventScroll:true})
    return ()=>{
      if (dialog.open) dialog.close()
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({preventScroll:true})
    }
  },[open,trigger])
  return <dialog ref={node} className="sc-dialog sc-v3-sheet" data-kind={kind} aria-labelledby={titleId}
    onCancel={event=>{event.preventDefault();close()}}
    onClick={event=>{if (event.target!==event.currentTarget) return
      const r=event.currentTarget.getBoundingClientRect()
      if (event.clientX<r.left || event.clientX>r.right || event.clientY<r.top || event.clientY>r.bottom) close()
    }}>
    <header className="sc-v3-sheet-header"><h2 id={titleId}>{title}</h2>
      <Action aria-label={closeLabel} onClick={close}><Glyph n="close"/></Action></header>
    <div className="sc-v3-sheet-body">{children}</div>
  </dialog>
}

function inline(text) {
  // React escapes all text. No link/image/HTML interpretation, parsing is
  // entirely presentational; never use this renderer for a quoted source.
  return text.split(/(\*\*[^*\n]+\*\*)/g).map((part,i)=>/^\*\*[^*\n]+\*\*$/.test(part) ?
    <b key={i}>{part.slice(2,-2)}</b> : part)
}
export function AnswerText({text,lang,unverified=false}) {
  const lines=text.split('\n'), blocks=[]
  for(let i=0;i<lines.length;) {
    const start=i, line=lines[i]
    if (!line.trim()) {i++;continue}
    // The stored warning remains in the exact text copied or read by older clients.
    if (unverified && i===0) {blocks.push(<p key={start}><strong>{line}</strong></p>);i++;continue}
    const next=lines[i+1]
    if (line.includes('|') && next && /^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?$/.test(next.trim())) {
      const cells=s=>s.trim().replace(/^\||\|$/g,'').split('|').map(v=>v.trim())
      const head=cells(line), rows=[]
      i+=2
      while (i<lines.length && lines[i].includes('|') && cells(lines[i]).length===head.length) rows.push(cells(lines[i++]))
      blocks.push(<div className="sc-v3-table-scroll" role="region" tabIndex={0} aria-label={head.join(' · ')} key={start}><table>
        <thead><tr>{head.map((c,j)=><th scope="col" key={j}>{inline(c)}</th>)}</tr></thead>
        <tbody>{rows.map((r,j)=><tr key={j}>{r.map((c,k)=><td key={k}>{inline(c)}</td>)}</tr>)}</tbody>
      </table></div>)
    } else if (/^#{1,6}\s+/.test(line)) {
      blocks.push(<h3 key={start}>{inline(line.replace(/^#{1,6}\s+/,''))}</h3>);i++
    } else if (/^\s*[-*]\s+/.test(line) || /^\s*\d+[.)]\s+/.test(line)) {
      const numbered=/^\s*\d+[.)]\s+/.test(line), re=numbered?/^\s*(\d+)[.)]\s+/:/^\s*[-*]\s+/
      const Tag=numbered?'ol':'ul', items=[]
      while(i<lines.length && re.test(lines[i])) {const raw=lines[i],match=raw.match(re);items.push(<li key={i++} value={numbered?Number(match[1]):undefined}>{inline(raw.slice(match[0].length))}</li>)}
      blocks.push(<Tag key={start}>{items}</Tag>)
    } else {
      i++
      while(i<lines.length && lines[i].trim() && !/^\s*(?:[-*]|\d+[.)]|#{1,6})\s+/.test(lines[i]) && !lines[i].includes('|')) i++
      blocks.push(<p key={start}>{inline(lines.slice(start,i).join('\n'))}</p>)
    }
  }
  return <div className="sc-v3-answer" lang={lang} dir="auto">{blocks}</div>
}
export function CopyAnswer({text,locale}) {
  const [state,change]=useState(null)
  useEffect(()=>{
    if (!state) return
    const timer=setTimeout(()=>change(null),3500)
    return ()=>clearTimeout(timer)
  },[state])
  return <><Action className="sc-v3-copy" aria-label={v3text(locale,'copy')} title={v3text(locale,'copy')} onClick={async()=>{
    try {await navigator.clipboard.writeText(text);change('saved')} catch {change('notCopied')}
  }}><svg width="15" height="15" viewBox="0 0 20 20" fill="none" aria-hidden="true" stroke="currentColor" strokeWidth="1.5">
    <rect x="6.5" y="6.5" width="9" height="11" rx="2"/><path d="M11.5 3.5h-6a2 2 0 0 0-2 2v8"/></svg></Action>
    {state && <span className="sc-v3-copy-result" role="status">{v3text(locale,state)}</span>}</>
}

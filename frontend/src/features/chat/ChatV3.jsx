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
  wait:['Checking your request…','Проверяем запрос…','Сұрау тексерілуде…'],
  busy:['AI is busy','ИИ занят','ЖИ бос емес'],
  retry:['Request needs attention','Проверьте состояние запроса','Сұраудың күйін тексеріңіз'],
  active:['External AI','Внешний ИИ','Сыртқы ЖИ'],
  file:['Checking materials…','Проверяем материалы…','Материалдар тексерілуде…'],
  changed:['Material changed · check again','Материал изменился · перепроверить','Материал өзгерді · қайта тексеріңіз'],
  fileError:['Could not check materials','Не удалось проверить материалы','Материалдар тексерілмеді'],
  needReady:['A ready syllabus is needed','Нужен готовый силлабус','Дайын силлабус қажет'],
  ready:['Ready','Готов','Дайын'],
  saved:['Copied','Скопировано','Көшірілді'],
  copy:['Copy answer','Скопировать ответ','Жауапты көшіру'],
  notCopied:['Copy unavailable. Select the answer to copy it.','Не удалось скопировать. Выделите текст ответа вручную.','Көшіру мүмкін болмады. Жауап мәтінін өзіңіз таңдаңыз.'],
  hints:['Try a question','Примеры вопросов','Сұрақ мысалдары'],
  sources:['Sources','Источники','Дереккөздер'],
  courseMaterials:['Course materials','Материалы курса','Курс материалдары'],
}
export function v3text(locale,key) { return strings[key][({ru:1,kk:2})[locale]??0] }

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
export function AnswerText({text,lang}) {
  const lines=text.split('\n'), blocks=[]
  for(let i=0;i<lines.length;) {
    const start=i, line=lines[i]
    if (!line.trim()) {i++;continue}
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

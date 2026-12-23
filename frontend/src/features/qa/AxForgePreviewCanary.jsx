import React, {useEffect,useMemo,useRef,useState} from 'react'
import {createAxForgeCanarySource} from './axForgeCanaryClient.js'

const lines = {
 en: {title:'AxForge · protected Preview only',notice:'One request sends only one pre-approved line from a synthetic syllabus. AxForge processes it in Stockholm; recent prompts and answers may remain in account memory until overnight restart. No student files or chat history are sent.',
   acknowledge:'I confirm this is a synthetic test.',run:'Run one canary',checking:'Checking the reviewed scope…',closed:'AxForge canary is not armed.',
   sending:'Waiting for this one request…',pending:'The result is not confirmed. The request will not be resent.',accepted:'Verified exact quote.',
   invalid:'Output was not verified.',uncertain:'Delivery or billing is uncertain. The reservation is retained.',discarded:'The scope changed; the answer was discarded.',
   limit:'No dispatch was authorized.',usage:'Billed input / output',duration:'Latency'},
 ru: {title:'AxForge · только защищённый Preview',notice:'Один запрос отправит только заранее проверенную строку из вымышленного силлабуса. AxForge обрабатывает её в Стокгольме; недавние запросы и ответы могут оставаться в памяти аккаунта до ночного перезапуска. Студенческие файлы и история чата не отправляются.',
   acknowledge:'Подтверждаю тест только на синтетических данных.',run:'Запустить одну проверку',checking:'Проверяем разрешение…',closed:'Тест AxForge не разрешён.',
   sending:'Ждём ответ на единственный запрос…',pending:'Результат не подтверждён. Запрос не будет отправлен повторно.',accepted:'Точная цитата подтверждена.',
   invalid:'Ответ не прошёл проверку.',uncertain:'Доставка или расход не подтверждены. Резерв сохранён.',discarded:'Разрешение изменилось; ответ отброшен.',
   limit:'Отправка не разрешена.',usage:'Учтено токенов: вход / выход',duration:'Задержка'},
 kk: {title:'AxForge · тек қорғалған Preview',notice:'Бір сұрау жасанды силлабустағы тек алдын ала тексерілген жолды жібереді. AxForge оны Стокгольмде өңдейді; соңғы сұраулар мен жауаптар түнгі қайта іске қосуға дейін аккаунт жадында қалуы мүмкін. Студент файлдары мен чат тарихы жіберілмейді.',
   acknowledge:'Тест тек жасанды деректермен өтетінін растаймын.',run:'Бір сынақты бастау',checking:'Рұқсат тексеріліп жатыр…',closed:'AxForge сынағына рұқсат жоқ.',
   sending:'Жалғыз сұраудың жауабын күтеміз…',pending:'Нәтиже расталмады. Сұрау қайта жіберілмейді.',accepted:'Дәл дәйексөз расталды.',
   invalid:'Жауап расталмады.',uncertain:'Жеткізу не шығын расталмады. Резерв сақталады.',discarded:'Рұқсат өзгерді; жауап қабылданбады.',
   limit:'Жіберуге рұқсат берілмеді.',usage:'Есептелген токендер: кіріс / шығыс',duration:'Кідіріс'},
}

export function AxForgePreviewCanary({call,locale='ru'}) {
  const copy=lines[locale]||lines.ru
  const source=useMemo(()=>createAxForgeCanarySource(call),[call])
  const [state,setState]=useState('checking')
  const [confirmed,setConfirmed]=useState(false)
  const [receipt,setReceipt]=useState()
  const sent=useRef(false)
  const activity=useRef()
  useEffect(()=>{
    const c=new AbortController()
    activity.current=c
    sent.current=false
    setReceipt(undefined)
    setConfirmed(false)
    setState('checking')
    source.review({signal:c.signal}).then(()=>{
      if (!c.signal.aborted) setState('ready')
    }).catch(()=>{
      if (!c.signal.aborted) setState('closed')
    })
    return ()=>c.abort()
  },[source])

  async function run(){
    if (state!=='ready'||!confirmed||sent.current||!activity.current||!globalThis.crypto?.randomUUID) return
    sent.current=true
    const {signal}=activity.current
    setState('sending')
    try {
      const reply=await source.run(crypto.randomUUID(),{signal})
      if (signal.aborted) return
      setReceipt(reply)
      setState(reply.status==='send_pending'?'pending':reply.status)
    } catch (err) {
      if (signal.aborted) return
      setState(err?.code?.startsWith('phase2_axforge_')?'limit':'pending')
    }
  }

  return <section aria-label={copy.title}>
    <h2>{copy.title}</h2>
    {state!=='checking'&&state!=='closed'&&<p>{copy.notice}</p>}
    {state==='ready'&&<>
      <label><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/> {copy.acknowledge}</label>
      <button type="button" disabled={!confirmed} onClick={run}>{copy.run}</button>
    </>}
    {state!=='ready'&&<p role="status">{copy[state]||copy.limit}</p>}
    {receipt?.model&&<dl>
      <dt>Billing model</dt><dd>{receipt.model}</dd>
      {receipt.wire_model!==receipt.model&&<><dt>API model</dt><dd>{receipt.wire_model}</dd></>}
      {receipt.billed_input!==null&&<><dt>{copy.usage}</dt><dd>{receipt.billed_input} / {receipt.billed_output}</dd></>}
      <dt>{copy.duration}</dt><dd>{receipt.latency_ms} ms</dd>
    </dl>}
  </section>
}

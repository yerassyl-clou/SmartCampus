import React,{useCallback,useEffect,useMemo,useRef,useState} from 'react'
import {Action} from '../../app/components.jsx'
import {geminiPrivacyEnabled,geminiMainEnabled,publicAxForgeEnabled,publicAxForgePrivacyEnabled} from '../../app/v2Routes.js'
import {createChatClient,assistantStatusRow,threadRow} from '../chat/chatClient.js'
import {workspaceClient} from '../courses/workspaceClient.js'
import {requireWorkspaceUuid as uuid} from './verifiedWorkspace.js'
import {assistantLabel,providerLabel} from '../chat/assistantCopy.js'
import {PrivacyPolicyLink,privacyMenuText} from './AIPrivacyMenu.jsx'
import './ai-privacy.css'

const labels={
 en:{title:'AI and privacy',intro:'AI permissions are optional and separate from basic SmartCampus privacy. Course search works without external AI. Allow only the services you want to use; availability also depends on the course and free limits.',
  basic:'Manage basic SmartCampus privacy above.',loading:'Checking consent…',unknown:'Consent or availability could not be checked.',refresh:'Refresh status',accepted:'Consent recorded',notAccepted:'No active consent',outdated:'A previous consent needs updating',available:'Available for eligible questions',unavailable:'Currently unavailable',saved:'Your choice was confirmed.',notConfirmed:'Your choice could not be confirmed. Refresh status before another acceptance.',
  scope:'Course and chat',scopeHelp:'Choose your course and a Ready syllabus to review syllabus AI. AxForge permission is limited to a specific chat and reviewed public syllabus.',course:'Course',chooseCourse:'Choose a course',document:'Ready syllabus',chooseDocument:'Choose a Ready syllabus',thread:'Saved chat',chooseThread:'Choose a saved chat',noDocs:'No Ready declared syllabus in this course.',noThreads:'No saved chat in this course. Open the course to start one.',scopeError:'Could not check your course or chat. Refresh and try again.',
  openCourse:'Open course',cf:'Syllabus AI · Cloudflare',cfHelp:'For eligible questions, this service receives the question and the recognized text of the selected syllabus, not the original file. The displayed recipients are covered by this syllabus AI notice; consent is account-wide, not permission to send every file.',
  cfChoose:'Choose a Ready syllabus in Course and chat to allow syllabus AI.',allowCf:'Allow syllabus AI',revokeCf:'Withdraw syllabus AI consent',qa:'Test-environment consent is managed in the course chat.',
  gemini:'Google Gemini Free',geminiHelp:'Only eligible reviewed public-source questions can use Gemini. Consent never guarantees provider availability.',allowGemini:'Allow eligible Gemini questions',revokeGemini:'Withdraw Gemini consent',
  groq:'Groq',groqHelp:'Optional reviewed public help, not your private syllabus or conversation. The separate Groq notice governs eligible questions.',allowGroq:'Allow optional Groq chat',revokeGroq:'Withdraw Groq consent',
  ax:'AxForge',axHelp:'AxForge consent is specific to the saved chat and approved public syllabus. Select both in Course and chat; only the reviewed edition is eligible.',axChoose:'Select a saved chat to check and withdraw its AxForge consent.',axSelect:'Select the exact reviewed public syllabus to allow AxForge.',allowAx:'Allow AxForge for this public syllabus',revokeAx:'Withdraw AxForge consent',noAuto:'Changing settings does not send a question.'},
 ru:{title:'ИИ и конфиденциальность',intro:'Разрешения на ИИ необязательны и не заменяют базовое согласие SmartCampus. Поиск по материалам работает без внешнего ИИ. Разрешайте только нужные сервисы; доступность зависит от курса и бесплатных лимитов.',
  basic:'Базовое согласие SmartCampus управляется отдельно выше.',loading:'Проверяем согласие…',unknown:'Не удалось проверить согласие или доступность.',refresh:'Обновить статус',accepted:'Согласие зарегистрировано',notAccepted:'Нет активного согласия',outdated:'Предыдущее согласие нужно обновить',available:'Доступен для допустимых вопросов',unavailable:'Сейчас недоступен',saved:'Ваш выбор подтверждён.',notConfirmed:'Не удалось подтвердить ваш выбор. Перед повторным согласием обновите статус.',
  scope:'Курс и чат',scopeHelp:'Выберите курс и готовый силлабус для настройки ИИ по силлабусу. Согласие AxForge ограничено конкретным чатом и проверенным открытым силлабусом.',course:'Курс',chooseCourse:'Выберите курс',document:'Готовый силлабус',chooseDocument:'Выберите готовый силлабус',thread:'Сохранённый чат',chooseThread:'Выберите сохранённый чат',noDocs:'В курсе нет готового отмеченного силлабуса.',noThreads:'В курсе нет сохранённых чатов. Откройте курс, чтобы начать чат.',scopeError:'Не удалось проверить курс или чат. Обновите и повторите.',
  openCourse:'Открыть курс',cf:'ИИ по силлабусу · Cloudflare',cfHelp:'При допустимом вопросе сервис получает вопрос и распознанный текст выбранного силлабуса, а не исходный файл. Согласие по силлабусу охватывает перечисленных получателей на уровне аккаунта, но не разрешает отправлять все файлы.',
  cfChoose:'Выберите готовый силлабус в разделе «Курс и чат», чтобы разрешить ИИ по силлабусу.',allowCf:'Разрешить ИИ по силлабусу',revokeCf:'Отозвать согласие ИИ по силлабусу',qa:'Согласие в тестовой среде управляется в чате курса.',
  gemini:'Google Gemini Free',geminiHelp:'Gemini доступен только для допустимых вопросов по проверенным открытым источникам. Согласие не гарантирует доступность провайдера.',allowGemini:'Разрешить допустимые запросы Gemini',revokeGemini:'Отозвать согласие Gemini',
  groq:'Groq',groqHelp:'Необязательная проверенная открытая справка, а не ваш личный силлабус или переписка. Для допустимых вопросов действует отдельное уведомление Groq.',allowGroq:'Разрешить необязательный чат Groq',revokeGroq:'Отозвать согласие Groq',
  ax:'AxForge',axHelp:'Согласие AxForge относится к сохранённому чату и одобренному открытому силлабусу. Выберите их в разделе «Курс и чат»; допустима только проверенная редакция.',axChoose:'Выберите сохранённый чат, чтобы проверить или отозвать согласие AxForge.',axSelect:'Выберите именно проверенный открытый силлабус, чтобы разрешить AxForge.',allowAx:'Разрешить AxForge для этого открытого силлабуса',revokeAx:'Отозвать согласие на AxForge',noAuto:'Изменение настроек не отправляет вопрос.'},
 kk:{title:'ЖИ және құпиялылық',intro:'ЖИ рұқсаттары міндетті емес және SmartCampus негізгі құпиялылық келісімінен бөлек. Материалдардан іздеу сыртқы ЖИ-сыз жұмыс істейді. Қажет қызметтерге ғана келісіңіз; қолжетімділік пән мен тегін лимиттерге байланысты.',
  basic:'SmartCampus негізгі келісімі жоғарыда бөлек басқарылады.',loading:'Келісім тексерілуде…',unknown:'Келісімді немесе қолжетімділікті тексеру мүмкін болмады.',refresh:'Күйін жаңарту',accepted:'Келісім тіркелген',notAccepted:'Белсенді келісім жоқ',outdated:'Алдыңғы келісімді жаңарту қажет',available:'Рұқсат етілген сұрақтарға қолжетімді',unavailable:'Қазір қолжетімсіз',saved:'Таңдауыңыз расталды.',notConfirmed:'Таңдауыңыз расталмады. Қайта келісім бермес бұрын күйін жаңартыңыз.',
  scope:'Пән және чат',scopeHelp:'Силлабус ЖИ-ін баптау үшін пән мен дайын силлабусты таңдаңыз. AxForge келісімі нақты чат пен тексерілген ашық силлабусқа ғана қатысты.',course:'Пән',chooseCourse:'Пәнді таңдаңыз',document:'Дайын силлабус',chooseDocument:'Дайын силлабусты таңдаңыз',thread:'Сақталған чат',chooseThread:'Сақталған чатты таңдаңыз',noDocs:'Бұл пәнде дайын белгіленген силлабус жоқ.',noThreads:'Сақталған чат жоқ. Чат бастау үшін пәнді ашыңыз.',scopeError:'Пәнді немесе чатты тексеру мүмкін болмады. Жаңартып көріңіз.',
  openCourse:'Пәнді ашу',cf:'Силлабус ЖИ · Cloudflare',cfHelp:'Рұқсат етілген сұрақ үшін қызмет сұрақ пен таңдалған силлабустың танылған мәтінін алады, бастапқы файлды емес. Келісім көрсетілген алушыларға аккаунт деңгейінде қатысты, барлық файлды жіберуге рұқсат бермейді.',
  cfChoose:'Силлабус ЖИ-іне рұқсат беру үшін «Пән және чат» бөлімінде дайын силлабусты таңдаңыз.',allowCf:'Силлабус ЖИ-іне рұқсат беру',revokeCf:'Силлабус ЖИ келісімін қайтарып алу',qa:'Сынақ ортадағы келісім пән чатында басқарылады.',
  gemini:'Google Gemini Free',geminiHelp:'Gemini тек тексерілген ашық дереккөздер бойынша рұқсат етілген сұрақтарға қолданылады. Келісім қызметтің қолжетімділігіне кепілдік бермейді.',allowGemini:'Gemini сұрақтарына рұқсат беру',revokeGemini:'Gemini келісімін қайтарып алу',
  groq:'Groq',groqHelp:'Жеке силлабус немесе хат алмасу емес, тек қосымша тексерілген ашық анықтама. Рұқсат етілген сұрақтарға Groq жеке хабарламасы қолданылады.',allowGroq:'Қосымша Groq чатына рұқсат беру',revokeGroq:'Groq келісімін қайтарып алу',
  ax:'AxForge',axHelp:'AxForge келісімі сақталған чат пен мақұлданған ашық силлабусқа қатысты. Оларды «Пән және чат» бөлімінде таңдаңыз; тек тексерілген нұсқа жарамды.',axChoose:'AxForge келісімін тексеру немесе қайтарып алу үшін сақталған чатты таңдаңыз.',axSelect:'AxForge-қа рұқсат беру үшін дәл тексерілген ашық силлабусты таңдаңыз.',allowAx:'Осы ашық силлабус үшін AxForge-қа рұқсат беру',revokeAx:'AxForge келісімін қайтарып алу',noAuto:'Параметрлерді өзгерту сұрақты жібермейді.'},
}
export const aiPrivacyText=(locale,key)=>(labels[locale]||labels.en)[key]

// A card is permission management only. Read authoritative status, never
// dispatch inference; ambiguous writes retain their same revision/key.
function useChoice(load, write) {
  const [view,setView]=useState({loading:true})
  const task=useRef(null), intent=useRef(null)
  const refresh=useCallback(async()=>{
    if (task.current) return
    const c=new AbortController();task.current=c
    setView(v=>({...v,loading:true,error:false,notice:''}))
    try {const state=await load(c.signal);if(!c.signal.aborted)setView({state})}
    catch {if(!c.signal.aborted)setView(v=>({...v,loading:false,error:true}))}
    finally {if(task.current===c)task.current=null}
  },[load])
  useEffect(()=>{
    intent.current=null;setView({loading:true});refresh()
    return ()=>{task.current?.abort();task.current=null}
  },[refresh])
  async function change(accepted,signature){
    if(task.current||!view.state||view.error||view.loading)return
    const c=new AbortController();task.current=c
    if(intent.current?.signature!==signature)intent.current={signature,key:crypto.randomUUID()}
    setView(v=>({...v,busy:true,notice:''}))
    try{
      await write(accepted,view.state,intent.current.key,c.signal)
      const state=await load(c.signal)
      if(!c.signal.aborted){
        const confirmed=accepted?state.current===true:state.withdrawable===false
        if(confirmed)intent.current=null
        setView({state,notice:confirmed?'saved':'notConfirmed',error:!confirmed})
      }
    }catch{if(!c.signal.aborted)setView(v=>({...v,busy:false,error:true,notice:'notConfirmed'}))}
    finally{if(task.current===c)task.current=null}
  }
  return {...view,refresh,change}
}

function Status({view,t}){
  return <>
    {view.loading&&<p role="status">{t.loading}</p>}
    {view.error&&<p role="alert">{view.notice==='notConfirmed'?t.notConfirmed:t.unknown}</p>}
    {!view.error&&view.notice==='saved'&&<p role="status">{t.saved}</p>}
    <Action disabled={view.loading||view.busy} onClick={view.refresh}>{t.refresh}</Action>
  </>
}
function RecipientDisclosure({id,title,view,t,emptyStatus,children}){
  const s=view?.state
  return <section className="sc-ai-recipient" aria-labelledby={id}>
    <details>
      <summary><span id={id}>{title}</span>
        <span className="sc-ai-consent-state" aria-live="polite">
          {view?.loading?<span className="sc-ai-chip">{t.loading}</span>:
           view?.error?<span className="sc-ai-chip">{t.unknown}</span>:
           s?.withdrawable!==undefined?<>
             <span className="sc-ai-chip">{s.withdrawable?t.accepted:t.notAccepted}</span>
             <span className="sc-ai-chip">{s.available?t.available:t.unavailable}</span>
           </>:emptyStatus&&<span className="sc-ai-chip">{emptyStatus}</span>}
        </span>
      </summary>
      <div className="sc-ai-recipient-body">{children}</div>
    </details>
  </section>
}
function Choices({view,t,allow,revoke,signature,canAccept=true}){
  const s=view.state
  if(!s)return null
  const blocked=view.loading||view.busy||view.error
  return <div className="sc-ai-consent-actions">
    {s.withdrawable&&<Action disabled={blocked} onClick={()=>view.change(false,'off:'+signature)}>{revoke}</Action>}
    {s.available&&!s.current&&canAccept&&<Action primary disabled={blocked} onClick={()=>view.change(true,'on:'+signature)}>{allow}</Action>}
  </div>
}

async function pages(list,parse,signal){
  let cursor;const entries=[],seen=new Set()
  do{
    const {data}=await list({cursor,limit:50,signal})
    if(!Array.isArray(data?.items)||(data.next_cursor!==null&&(typeof data.next_cursor!=='string'||!data.next_cursor||seen.has(data.next_cursor))))throw Error('course-page')
    entries.push(...data.items.map(parse));cursor=data.next_cursor
    if(cursor!==null)seen.add(cursor)
  }while(cursor!==null)
  return entries
}
function courseRow(r){if(typeof r?.name!=='string'||!r.name.trim())throw Error('course');return {id:uuid(r.id),title:r.name}}
const documentRow=r=>({id:uuid(r.id),title:typeof r.title==='string'?r.title:'',version:r.version,ready:r.status==='ready'&&r.is_syllabus===true&&Number.isSafeInteger(r.version)&&r.version>0})
function useScope(client,workspace){
  const [courses,setCourses]=useState(null),[course,setCourse]=useState(''),[inventory,setInventory]=useState(null)
  const [doc,setDoc]=useState(''),[thread,setThread]=useState(''),[error,setError]=useState(false),[cycle,update]=useState(0)
  useEffect(()=>{
    const c=new AbortController()
    setError(false)
    pages(o=>workspace.listCourses(o),courseRow,c.signal).then(v=>{if(!c.signal.aborted)setCourses(v)})
      .catch(()=>{if(!c.signal.aborted)setError(true)})
    return ()=>c.abort()
  },[workspace,cycle])
  useEffect(()=>{
    setInventory(null);setDoc('');setThread('')
    if(!course)return
    const c=new AbortController()
    // Both inventories are owner-scoped, only the explicitly selected course.
    Promise.all([pages(o=>client.listAssistantDocuments(course,o),documentRow,c.signal),
      pages(o=>client.listThreads(course,o),r=>threadRow(r,course),c.signal)])
      .then(([docs,threads])=>{if(!c.signal.aborted)setInventory({course,docs:docs.filter(r=>r.ready),threads})})
      .catch(()=>{if(!c.signal.aborted)setError(true)})
    return ()=>c.abort()
  },[client,course,cycle])
  const current=inventory?.course===course?inventory:null
  const selected=current?.docs.find(r=>r.id===doc),active=current?.threads.find(r=>r.id===thread)
  const latestScope=useRef(null);latestScope.current={course,selected,active}
  async function ensureReady(signal){
    if(!selected||!course)throw Error('source-missing')
    const rows=await pages(o=>client.listAssistantDocuments(course,o),documentRow,signal)
    const now=latestScope.current
    if(now.course!==course||now.selected?.id!==selected.id||now.selected?.version!==selected.version||now.active?.id!==active?.id||
      !rows.some(r=>r.id===selected.id&&r.ready&&r.version===selected.version))throw Error('source-changed')
  }
  return {courses,course,setCourse,docs:current?.docs,threads:current?.threads,selected,active,doc,setDoc,thread,setThread,error,
    refresh:()=>update(v=>v+1),ensureReady}
}
function Scope({scope,t}){
  return <section className="sc-ai-scope" aria-labelledby="ai-course-scope">
    <h3 id="ai-course-scope">{t.scope}</h3><p>{t.scopeHelp}</p>
    {scope.error&&<p role="alert">{t.scopeError} <Action onClick={scope.refresh}>{t.refresh}</Action></p>}
    {!scope.courses&&!scope.error&&<p role="status">{t.loading}</p>}
    <label>{t.course}<select value={scope.course} onChange={e=>scope.setCourse(e.target.value)}>
      <option value="">{t.chooseCourse}</option>{scope.courses?.map(r=><option key={r.id} value={r.id}>{r.title}</option>)}
    </select></label>
    {scope.course&&<>
      <label>{t.document}<select value={scope.selected?.id||''} onChange={e=>scope.setDoc(e.target.value)}>
        <option value="">{t.chooseDocument}</option>{scope.docs?.map(r=><option key={r.id} value={r.id}>{r.title}</option>)}
      </select></label>
      {scope.docs?.length===0&&<p>{t.noDocs}</p>}
      <label>{t.thread}<select value={scope.active?.id||''} onChange={e=>scope.setThread(e.target.value)}>
        <option value="">{t.chooseThread}</option>{scope.threads?.map(r=><option key={r.id} value={r.id}>{r.title||t.thread}</option>)}
      </select></label>
      {scope.threads?.length===0&&<p>{t.noThreads}</p>}
      <Action href={'/app/courses/'+scope.course+(scope.active?'/chats/'+scope.active.id:'')}>{t.openCourse}</Action>
    </>}
  </section>
}

const exactCloudflare=s=>s.available===true&&!s.qaOnly&&s.recipients.length===1&&
  s.recipients[0].provider==='cloudflare'&&s.recipients[0].model==='@cf/zai-org/glm-4.7-flash'
function Cloudflare({client,scope,t,locale}){
  const load=useCallback(async signal=>{
    const s=await client.assistantStatus({signal})
    return {...s,current:s.consent.current,withdrawable:s.consent.hasUnrevoked,available:exactCloudflare(s)}
  },[client])
  const write=async(accepted,s,key,signal)=>{
    if(accepted){
      if(!s.available||s.qaOnly)throw Error('unavailable')
      await scope.ensureReady(signal)
      const fresh=await client.assistantStatus({signal})
      if(!exactCloudflare(fresh)||fresh.noticeVersion!==s.noticeVersion||JSON.stringify(fresh.recipients)!==JSON.stringify(s.recipients))throw Error('recipient-changed')
    }
    const reply=await client.assistantConsent({accepted,notice_version:s.noticeVersion,...(accepted?{include_recent_context:false,include_tasks:false}:{})},{idempotencyKey:key,signal})
    const checked=assistantStatusRow(reply.data)
    if(accepted?!checked.consent.current:checked.consent.hasUnrevoked)throw Error('not-confirmed')
  }
  const view=useChoice(load,write),s=view.state
  const a=key=>assistantLabel(locale,key)
  return <RecipientDisclosure id="ai-provider-cf" title={t.cf} view={view} t={t}>
    <p>{t.cfHelp}</p>
    <Status view={view} t={t}/>
    {s?.withdrawable&&!s.current&&<p>{t.outdated}</p>}
    {s?.qaOnly&&<p>{t.qa}</p>}
    {s?.recipients.length>0&&!s.qaOnly&&<>
      <p>{a('disclosure')}</p>
      <ul>{s.recipients.map(r=><li key={r.provider}><strong>{providerLabel[r.provider]} · {r.operator}</strong><div dir="auto">{r.handling}</div></li>)}</ul>
      <p>{a('privacy')}</p><p>{a('noFact')}</p><p>{a('noMemory')}</p>
    </>}
    {s?.available&&!s.current&&!scope.selected&&<p><a href="#ai-course-scope">{t.cfChoose}</a></p>}
    <Choices view={view} t={t} allow={t.allowCf} revoke={t.revokeCf}
      signature={s?.noticeVersion+':'+(scope.selected?.id||'')+':'+(scope.selected?.version||'')}
      canAccept={!!scope.selected&&!scope.error&&!s?.qaOnly}/>
  </RecipientDisclosure>
}
function Gemini({client,t,locale}){
  const load=useCallback(async signal=>{
    const s=await client.geminiPrivacy({signal})
    return {...s,available:s.ready&&geminiMainEnabled&&!s.withdrawalUnconfirmed,current:s.accepted,withdrawable:s.accepted}
  },[client])
  const view=useChoice(load,(accepted,s,key,signal)=>client.geminiConsent(accepted,{idempotencyKey:key,expectedRevision:s.revision,signal}))
  return <RecipientDisclosure id="ai-provider-gemini" title={t.gemini} view={view} t={t}>
    <p>{t.geminiHelp}</p>
    <Status view={view} t={t}/>
    {view.state&&<p lang={locale}>{view.state.text[locale]||view.state.text.en}</p>}
    <Choices view={view} t={t} allow={t.allowGemini} revoke={t.revokeGemini} signature={view.state?.revision}/>
  </RecipientDisclosure>
}
function Groq({client,t,locale}){
  const load=useCallback(async signal=>{
    const s=await client.ordinaryGroqPrivacy({signal})
    return {...s,current:s.accepted===true,withdrawable:s.withdrawable===true,available:s.available===true}
  },[client])
  const view=useChoice(load,(accepted,s,key,signal)=>client.ordinaryGroqConsent({accepted,notice_version:s.notice_version,
    notice_sha256:s.notice_sha256,expected_revision:s.consent_revision},{idempotencyKey:key,signal}))
  return <RecipientDisclosure id="ai-provider-groq" title={t.groq} view={view} t={t}>
    <p>{t.groqHelp}</p>
    <Status view={view} t={t}/>
    {view.state?.configured&&<p lang={locale}>{view.state.disclosure[locale]||view.state.disclosure.en}</p>}
    <Choices view={view} t={t} allow={t.allowGroq} revoke={t.revokeGroq} signature={view.state?.notice_sha256+':'+view.state?.consent_revision}/>
  </RecipientDisclosure>
}
function AxConsent({client,scope,t,locale}){
  const thread=scope.active.id
  const load=useCallback(async signal=>{
    // Positive status and privacy-only withdrawal are separate native paths.
    const privacy=await client.publicAxPrivacyStatus(thread,{signal})
    let offer=null
    if(publicAxForgeEnabled)try{offer=await client.publicAxStatus(thread,{signal})}catch{signal.throwIfAborted()}
    const matched=offer&&offer.consent_revision===privacy.consent_revision&&offer.withdrawable===privacy.withdrawable
    return {...privacy,offer:matched?offer:null,current:matched&&offer.accepted===true,
      available:matched&&offer.available===true}
  },[client,thread])
  const write=async(accepted,s,key,signal)=>{
    if(!accepted)return client.publicAxWithdraw(thread,s.consent_revision,{idempotencyKey:key,signal})
    if(!s.available||!scope.selected||scope.selected.id!==s.offer?.document_id)throw Error('source')
    await scope.ensureReady(signal)
    return client.publicAxConsent(thread,{accepted:true,notice_sha:s.offer.notice.sha256,
      document_id:scope.selected.id,expected_revision:s.consent_revision},{idempotencyKey:key,signal})
  }
  const view=useChoice(load,write),s=view.state
  const exact=!!scope.selected&&scope.selected.id===s?.offer?.document_id&&!scope.error
  return <RecipientDisclosure id="ai-provider-ax" title={t.ax} view={view} t={t}>
    <p>{t.axHelp}</p>
    <Status view={view} t={t}/>
    {s?.offer&&<p lang={locale}>{s.offer.notice.disclosure[locale]||s.offer.notice.disclosure.en}</p>}
    {s?.available&&!s.current&&!exact&&<p><a href="#ai-course-scope">{t.axSelect}</a></p>}
    <Choices view={view} t={t} allow={t.allowAx} revoke={t.revokeAx}
      signature={thread+':'+s?.consent_revision+':'+scope.selected?.id+':'+scope.selected?.version} canAccept={exact}/>
  </RecipientDisclosure>
}

export default function AIPrivacyCenter({call,locale}){
  const lang=Object.hasOwn(labels,locale)?locale:'en',t=labels[lang]
  const client=useMemo(()=>createChatClient(call),[call]),workspace=useMemo(()=>workspaceClient(call),[call])
  const scope=useScope(client,workspace)
  const centerHeading=useRef(null)
  useEffect(()=>{
    // The Settings chunk is lazy; a chat link's hash may precede its DOM.
    if(window.location.hash!=='#ai-privacy')return
    const frame=requestAnimationFrame(()=>{
      centerHeading.current?.focus({preventScroll:true})
      centerHeading.current?.closest('#ai-privacy')?.scrollIntoView({block:'start'})
    })
    return ()=>cancelAnimationFrame(frame)
  },[])
  return <section id="ai-privacy" className="sc-ai-privacy-center" aria-labelledby="ai-privacy-title">
    <h2 id="ai-privacy-title" ref={centerHeading} tabIndex={-1}>{privacyMenuText(lang,'title')}</h2><p>{t.intro}</p><p className="sc-muted">{t.basic} {t.noAuto}</p>
    <PrivacyPolicyLink locale={lang}/>
    <Scope scope={scope} t={t}/>
    <div className="sc-ai-privacy-grid">
      <Cloudflare client={client} scope={scope} t={t} locale={lang}/>
      {geminiPrivacyEnabled?<Gemini client={client} t={t} locale={lang}/>:
        <RecipientDisclosure id="ai-provider-gemini" title={t.gemini} t={t} emptyStatus={t.unavailable}>
          <p>{t.geminiHelp}</p><p>{t.unavailable}</p>
        </RecipientDisclosure>}
      {publicAxForgePrivacyEnabled&&scope.active?<AxConsent key={scope.active.id} client={client} scope={scope} t={t} locale={lang}/>:
        <RecipientDisclosure id="ai-provider-ax" title={t.ax} t={t} emptyStatus={publicAxForgePrivacyEnabled?t.chooseThread:t.unavailable}>
          <p>{t.axHelp}</p>
          {publicAxForgePrivacyEnabled?<p><a href="#ai-course-scope">{t.axChoose}</a></p>:<p>{t.unavailable}</p>}
        </RecipientDisclosure>}
      <Groq client={client} t={t} locale={lang}/>
    </div>
  </section>
}

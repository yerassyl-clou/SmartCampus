import React,{useEffect,useMemo,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import ServicePage from '../src/features/auth/ServicePage.jsx'
import {CourseUploadDraft} from '../src/features/documents/UploadDraft.jsx'
import {publicAxNotice,publicAxNoticeSha} from '../src/features/chat/chatClient.js'
import {matchRoute} from '../src/app/v2Routes.js'
import {translator} from '../src/i18n/locale.js'
import '../src/styles/shell.css'

const course='11111111-1111-4111-8111-111111111111',doc='33333333-3333-4333-8333-333333333333'
const first='22222222-2222-4222-8222-222222222222',second='44444444-4444-4444-8444-444444444444'
const config=new URLSearchParams(location.search)
const paused=config.get('paused')==='1',geminiOnly=config.get('geminiOnly')==='1',initialLocale=config.get('locale')||'en'
let cf=paused,gemini=paused||geminiOnly,groq=paused,gRev=2,rRev=3
const historyByThread=new Map(),turnsByThread=new Map()
const axs=new Map([[first,{accepted:true,revision:4}],[second,{accepted:false,revision:7}]])
window.fixtureCalls=[]
const text={
 en:'This is an exact synthetic versioned recipient disclosure. Only the reviewed public fixture is eligible; no live processing.',
 ru:'Точное синтетическое уведомление о получателе. Допустим только проверенный открытый пример; реальной обработки нет.',
 kk:'Алушы туралы дәл синтетикалық хабарлама. Тек тексерілген ашық мысалға рұқсат; нақты өңдеу жоқ.',
}
const row={id:doc,title:'Reviewed study syllabus.docx',status:'ready',version:1,is_syllabus:true}
const wrap=data=>({request_id:'privacy-menu-local',data})
const rows=items=>wrap({items,next_cursor:null})
const cfState=()=>({available:!paused,notice_version:'assistant-v1',used:0,daily_limit:15,
  follow_up_references:!paused,resets_at:'2026-12-26T05:00:00+05:00',server_time:'2026-12-25T23:00:00+05:00',
  consent:{accepted:cf,has_unrevoked:cf,notice_version:cf?'assistant-v1':null,include_recent_context:false,include_tasks:false},
  recipients:paused?[]:[{provider:'cloudflare',operator:'Cloudflare',model:'@cf/zai-org/glm-4.7-flash',privacy_summary:'Exact Cloudflare fixture disclosure.'}]})
const gState=()=>({notice:'workspace-gemini-free-v1',ready:!paused,accepted:gemini,revision:gRev,text})
const rState=()=>({configured:true,available:!paused,accepted:groq,withdrawable:groq,consent_revision:rRev,notice_version:'ordinary-groq-professional-public-help-v2',
  notice_sha256:'3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301',recipient:'groq-professional-inference-public-help-v2',disclosure:text})
const axState=s=>({available:!paused,accepted:s.accepted&&!paused,withdrawable:s.accepted,consent_revision:s.revision,
  document_id:paused?null:doc,capacity_mode:paused?'closed':'bounded_nonrenewing',
  notice:{version:publicAxNotice,provider:'axforge',model:'qwen3.8-27b-nvfp4',operator:'AxForge',sha256:publicAxNoticeSha,disclosure:text}})
async function call(method,path,options={}){
  const endpoint=path.split('?')[0],get=method==='GET'
  window.fixtureCalls.push({method,endpoint,body:options.body,key:options.idempotencyKey})
  if(get&&endpoint==='/courses/'+course) return wrap({id:course,name:'Local course privacy QA'})
  if(get&&endpoint==='/courses/'+course+'/documents') return rows([row])
  if(get&&endpoint==='/courses/'+course+'/threads'){
    if(window.fixtureHoldNextThreads){window.fixtureHoldNextThreads=false;await new Promise(resolve=>{window.fixtureReleaseThreads=resolve})}
    return rows([{id:first,course_id:course,title:'First local chat'},{id:second,course_id:course,title:'Second local chat'}])
  }
  if(get&&endpoint.endsWith('/messages'))return rows(historyByThread.get(endpoint.split('/')[2])||[])
  if(get&&endpoint.endsWith('/turns'))return wrap({enabled:true,items:turnsByThread.get(endpoint.split('/')[2])||[]})
  if(geminiOnly&&method==='POST'&&/\/threads\/[a-f0-9-]+\/turns$/.test(endpoint)){
    // In-memory server models separate Gemini eligibility, not live AI.
    options.beforeDispatch?.()
    const id=endpoint.split('/')[2],body=options.body,local=body.local_only===true
    if(!local&&(!gemini||cf))throw Error('Synthetic fixture expects separate Gemini-only grant')
    const userId=crypto.randomUUID(),assistantId=crypto.randomUUID(),turnId=crypto.randomUUID()
    const existing=historyByThread.get(id)||[],number=existing.length/2+1
    const result={id:assistantId,role:'assistant',locale:body.locale,kind:'grounded',
      text:(local?'Synthetic local result ':'Synthetic Gemini reviewed result ')+number+' [1]',
      citations:[{document_id:doc,chunk_id:'77777777-7777-4777-8777-777777777777',page_or_section:'page:1',quote:'Synthetic reviewed grade breakdown.'}],
      ...(!local?{provider:'gemini',model:'gemini-3.1-flash-lite',outcome:'grounded'}:{})}
    historyByThread.set(id,[...existing,{id:userId,role:'user',text:body.question},result])
    const receipt={turn_id:turnId,state:'completed',route:local?'local':'external',error_code:null,next_action:null,question:null,locale:body.locale,
      document_id:doc,user_message_id:userId,assistant_message_id:assistantId,budget:local?'local_zero':'external_metered'}
    turnsByThread.set(id,[...(turnsByThread.get(id)||[]),receipt])
    return wrap(receipt)
  }
  if(get&&endpoint==='/assistant/status')return wrap(cfState())
  if(endpoint==='/assistant/consent'&&method==='POST'){
    if(options.body.accepted&&(paused||options.body.notice_version!=='assistant-v1'))throw Error('consent scope')
    cf=options.body.accepted;return wrap(cfState())
  }
  if(endpoint==='/assistant/gemini-consent'){
    if(!get){if(options.body.expected_revision!==gRev||paused&&options.body.accepted)throw Error('gemini scope');gemini=options.body.accepted;gRev++}
    return wrap(gState())
  }
  if(endpoint==='/chat/privacy/groq'){
    if(!get){if(options.body.expected_revision!==rRev||paused&&options.body.accepted)throw Error('groq scope');groq=options.body.accepted;rRev++}
    return wrap(rState())
  }
  if(get&&endpoint.endsWith('/chat/groq-questions'))return wrap({locale:'en',questions:[]})
  if(get&&endpoint.endsWith('/usage'))return wrap({used:0,daily_limit:15,server_time:'2026-12-25T20:00:00Z',resets_at:'2026-12-26T00:00:00Z'})
  const ax=/^\/threads\/([^/]+)\/assistant\/public-material(?:\/(privacy|consent))?$/.exec(endpoint)
  if(ax){
    const state=axs.get(ax[1])
    if(!state)throw Error('thread')
    if(get){
      const snapshot=ax[2]==='privacy'?{withdrawable:state.accepted,consent_revision:state.revision}:axState(state)
      // Deliberately retain a pre-withdrawal response, including if the
      // browser canceled its read; the UI must ignore that stale result.
      if(!ax[2]&&window.fixtureHoldNextAxOffer){
        window.fixtureHoldNextAxOffer=false
        await new Promise(resolve=>{window.fixtureReleaseAxOffer=resolve})
      }
      return wrap(snapshot)
    }
    if(ax[2]==='privacy'){
      if(options.body.expected_revision!==state.revision)throw Error('revision')
      state.accepted=false;state.revision++;return wrap({withdrawn:true})
    }
    if(ax[2]==='consent'){
      if(options.body.expected_revision!==state.revision||options.body.accepted&&(paused||options.body.document_id!==doc))throw Error('scope')
      state.accepted=options.body.accepted;state.revision++;return wrap({accepted:state.accepted})
    }
    throw Error('inference is not allowed in this fixture')
  }
  if(get)return rows([])
  throw Error('Unexpected fixture write')
}

function Fixture(){
  const [locale,setLocale]=useState(initialLocale),[route,setRoute]=useState({id:'thread',params:{courseId:course,threadId:first}})
  const draftRef=useRef(new Map()),paneRef=useRef(null),handoff=useRef(null)
  const access=useMemo(()=>new AbortController(),[])
  const session=useMemo(()=>({call,role:'student',identity:{user:'d6666666-6666-4666-8666-666666666666'},noticeVersion:'base-v1',consentGranted:true,accessToken:'fixture-only',draftRef,paneRef}),[])
  useEffect(()=>{
    function onPop(){const next=matchRoute(location.pathname);if(next.id==='thread'&&next.params.courseId===course)setRoute(next)}
    window.addEventListener('popstate',onPop)
    return ()=>window.removeEventListener('popstate',onPop)
  },[])
  useEffect(()=>{document.documentElement.lang=locale;document.documentElement.dataset.scTheme=config.get('dark')==='1'?'dark':'light'},[locale])
  return <div className="sc-shell" data-private="true">
    <header className="sc-header"><div className="sc-bar"><strong>SmartCampus · Local QA</strong>
      <label className="sc-preferences"><span className="sc-sr">Locale</span><select aria-label="Locale" value={locale}
        onChange={e=>setLocale(e.target.value)}>{['en','ru','kk'].map(l=><option key={l} value={l}>{l.toUpperCase()}</option>)}</select></label>
    </div></header>
    <main id="sc-main">
      <CourseUploadDraft accessSignal={access.signal} courseId={course} handoff={handoff}>
        <ServicePage session={session} route={route} locale={locale} t={translator(locale)} signOut={()=>{}} recheck={()=>{}}/>
      </CourseUploadDraft>
    </main>
  </div>
}
createRoot(document.getElementById('root')).render(<Fixture/>)

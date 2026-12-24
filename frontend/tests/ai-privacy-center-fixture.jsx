import React from 'react'
import {createRoot} from 'react-dom/client'
import AccountControls from '../src/features/auth/AccountControls.jsx'
import {publicAxNotice,publicAxNoticeSha} from '../src/features/chat/chatClient.js'
import '../src/styles/shell.css'

const course='11111111-1111-4111-8111-111111111111',doc='33333333-3333-4333-8333-333333333333',thread='22222222-2222-4222-8222-222222222222'
const off=location.hash==='#paused',lost=location.hash==='#lost',mixed=location.hash==='#mixed'
let cf=off||mixed,gemini=off,gr=off,ax=off,gRev=2,rRev=3,aRev=4,dVersion=1
window.fixtureCalls=[]
window.bumpVersion=()=>dVersion++
const text={en:'Reviewed public fixture only. This is a synthetic recipient privacy notice with no external processing.',ru:'Только проверенный открытый учебный источник. Это синтетическое уведомление, которое не передаёт никаких данных.',kk:'Тек тексерілген ашық оқу дереккөзі. Бұл синтетикалық хабарлама, ешқандай дерек сыртқа жіберілмейді.'}
const cfState=()=>({available:!off,notice_version:'assistant-v1',used:0,daily_limit:15,
  resets_at:'2026-12-25T05:00:00+05:00',server_time:'2026-12-25T01:00:00+05:00',
  consent:{accepted:cf,has_unrevoked:cf,notice_version:cf?'assistant-v1':null},
  recipients:off?[]:[...(mixed?[{provider:'openrouter',operator:'Reviewed OpenRouter fixture',model:'z-ai/glm-5.3:free',privacy_summary:'Separate recipient fixture.'}]:[]),{provider:'cloudflare',operator:'Cloudflare',model:'@cf/zai-org/glm-4.7-flash',privacy_summary:'Cloudflare reviewed processing fixture.'}]})
const gState=()=>({notice:'workspace-gemini-free-v1',ready:!off,accepted:gemini,revision:gRev,text})
const groqState=()=>({configured:true,available:!off,accepted:gr,withdrawable:gr,consent_revision:rRev,notice_version:'ordinary-groq-professional-public-help-v2',
 notice_sha256:'3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301',recipient:'groq-professional-inference-public-help-v2',disclosure:text})
const axState=()=>({available:!off,accepted:ax&&!off,withdrawable:ax,consent_revision:aRev,capacity_mode:off?'closed':'bounded_nonrenewing',
 document_id:off?null:doc,notice:{version:publicAxNotice,provider:'axforge',model:'qwen3.8-27b-nvfp4',operator:'AxForge',sha256:publicAxNoticeSha,disclosure:text}})
const wrap=data=>({request_id:'local-fixture',data})
async function call(method,path,opts={}){
  const endpoint=path.split('?')[0]
  window.fixtureCalls.push({method,endpoint,body:opts.body,key:opts.idempotencyKey})
  if(endpoint==='/courses'&&method==='GET')return wrap({items:[{id:course,name:'Example course'}],next_cursor:null})
  if(endpoint==='/courses/'+course+'/documents'&&method==='GET')return wrap({items:[{id:doc,title:'Public syllabus.docx',status:'ready',is_syllabus:true,version:dVersion}],next_cursor:null})
  if(endpoint==='/courses/'+course+'/threads'&&method==='GET')return wrap({items:[{id:thread,course_id:course,title:'Study chat'}],next_cursor:null})
  if(endpoint==='/assistant/status'&&method==='GET')return wrap(cfState())
  if(endpoint==='/assistant/consent'&&method==='POST'){
    cf=opts.body.accepted;return wrap(cfState())
  }
  if(endpoint==='/assistant/gemini-consent'){
    if(method==='POST'){if(opts.body.expected_revision!==gRev)throw Error('revision');gemini=opts.body.accepted;gRev++;if(lost)throw Error('lost ack')}
    return wrap(gState())
  }
  if(endpoint==='/chat/privacy/groq'){
    if(method==='POST'){if(opts.body.expected_revision!==rRev)throw Error('revision');gr=opts.body.accepted;rRev++}
    return wrap(groqState())
  }
  const base='/threads/'+thread+'/assistant/public-material'
  if(endpoint===base+'/privacy'){
    if(method==='POST'){if(opts.body.expected_revision!==aRev)throw Error('revision');ax=false;aRev++;return wrap({withdrawn:true})}
    return wrap({withdrawable:ax,consent_revision:aRev})
  }
  if(endpoint===base&&method==='GET')return wrap(axState())
  if(endpoint===base+'/consent'&&method==='POST'){
    if(opts.body.expected_revision!==aRev||opts.body.document_id!==doc)throw Error('scope');ax=true;aRev++;return wrap({accepted:true})
  }
  throw Error('unexpected local fixture action')
}
const words={settings:'Settings',notice:'Basic privacy notice',accountData:'Account data',consentInfo:'Basic SmartCampus privacy notice.',
 dataControls:'Account data controls',privacy:'Privacy policy',withdrawConsent:'Withdraw basic consent',deleteAccount:'Delete account',logout:'Sign out',loading:'Loading'}
const locale=new URLSearchParams(location.search).get('locale')||'en'
createRoot(document.getElementById('root')).render(<main className="sc-shell"><AccountControls session={{call,role:'student',noticeVersion:'base-v1',accountCleanup:true}} t={k=>words[k]||k} locale={locale} signOut={()=>{}} recheck={()=>{}}/></main>)

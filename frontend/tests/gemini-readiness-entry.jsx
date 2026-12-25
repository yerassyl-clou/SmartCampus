import React,{useEffect,useMemo,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import ServicePage from '../src/features/auth/ServicePage.jsx'
import {CourseUploadDraft} from '../src/features/documents/UploadDraft.jsx'
import {matchRoute} from '../src/app/v2Routes.js'
import {translator} from '../src/i18n/locale.js'
import '../src/styles/shell.css'

// Offline browser test serves the actual transport source with only the
// canonical host comparison replaced by the loopback origin. The production
// module and its real host fence are never modified.
const transportURL='/tests/gemini-readiness-transport.js'
const transport=await import(/* @vite-ignore */ transportURL)
const access=new AbortController()
const verified=await transport.openWorkspaceSession({apiOrigin:''},{access_token:'synthetic-fixture-only'},{signal:access.signal})
const course='11111111-1111-4111-8111-111111111111',first='22222222-2222-4222-8222-222222222222'
function Fixture(){
  const [locale,setLocale]=useState('en'),[route,setRoute]=useState({id:'thread',params:{courseId:course,threadId:first}})
  const draftRef=useRef(new Map()),paneRef=useRef(null),handoff=useRef(null)
  const session=useMemo(()=>({...verified,identity:{user:'d6666666-6666-4666-8666-666666666666'},accessToken:'synthetic-fixture-only',draftRef,paneRef}),[])
  useEffect(()=>{
    function onPop(){const next=matchRoute(location.pathname);if(next.id==='thread'&&next.params.courseId===course)setRoute(next)}
    window.addEventListener('popstate',onPop)
    return ()=>window.removeEventListener('popstate',onPop)
  },[])
  useEffect(()=>{document.documentElement.lang=locale},[locale])
  return <div className="sc-shell" data-private="true">
    <header className="sc-header"><div className="sc-bar"><strong>SmartCampus · Local QA</strong>
      <label className="sc-preferences"><span className="sc-sr">Locale</span><select aria-label="Locale" value={locale}
        onChange={e=>setLocale(e.target.value)}>{['en','ru','kk'].map(l=><option key={l} value={l}>{l.toUpperCase()}</option>)}</select></label>
    </div></header><main id="sc-main">
      <CourseUploadDraft accessSignal={access.signal} courseId={course} handoff={handoff}>
        <ServicePage session={session} route={route} locale={locale} t={translator(locale)} signOut={()=>{}} recheck={()=>{}}/>
      </CourseUploadDraft>
    </main>
  </div>
}
createRoot(document.getElementById('root')).render(<Fixture/>)

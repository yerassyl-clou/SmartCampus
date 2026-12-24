import React,{useState} from 'react'
import {createRoot} from 'react-dom/client'
import {GeminiPrivacy} from '../src/features/chat/GeminiPrivacy.jsx'
const text={
 en:'Google Gemini Free can read reviewed public course excerpts. This synthetic fixture does not send any data, and human reviewers may read allowed free-tier content.',
 ru:'Google Gemini Free использует только проверенные открытые учебные фрагменты. Этот синтетический тест никуда не передаёт данные, допускается проверка специалистами Google.',
 kk:'Google Gemini Free тек тексерілген ашық оқу үзінділерін алады. Бұл синтетикалық сынақ деректерді ешқайда жібермейді, Google мамандары рұқсат етілген мазмұнды оқуы мүмкін.',
}
const initialOff=location.hash==='#offaccepted'
let accepted=initialOff,ready=!initialOff,revision=initialOff?3:0
window.geminiCalls=[]
window.geminiPrivacyReads=0
window.geminiChosen=[]
const client={
 async geminiPrivacy(){window.geminiPrivacyReads++;return {notice:'workspace-gemini-free-v1',ready,accepted,revision,text}},
 async geminiConsent(choice,opts){if(opts.expectedRevision!==revision)throw new Error('stale revision')
   window.geminiCalls.push({choice,revision:opts.expectedRevision,key:opts.idempotencyKey});accepted=choice;revision++
   if(!choice)ready=false;return this.geminiPrivacy()},
}
function App(){
 const [locked,setLocked]=useState(false),[locale,setLocale]=useState('en'),[wire,setWire]=useState(!initialOff)
 return <><button onClick={()=>setLocked(!locked)}>Toggle lock</button>
 <button onClick={()=>setWire(!wire)}>Toggle wire</button><button onClick={()=>setLocale('ru')}>Russian</button><button onClick={()=>setLocale('kk')}>Kazakh</button>
 <GeminiPrivacy client={client} locale={locale} locked={locked} wireEnabled={wire} onChooseQuestion={q=>window.geminiChosen.push(q)}/></>
}
createRoot(document.getElementById('root')).render(<App/>)

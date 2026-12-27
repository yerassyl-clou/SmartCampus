import React,{useEffect,useId,useRef,useState} from 'react'
import {Action} from '../../app/components.jsx'
import {calculate,createQuickDraft,requiredFinal,validateDraft} from './gradeEngine.mjs'
import {GradeEntries,NumberField,ScaleEditor} from './GradeEditor.jsx'
import {gradeCopy} from './gradeCopy.js'
import {gradeSignature} from './gradeState.js'
import './grades.css'

const initialPlan=t=>createQuickDraft({example:true,labels:[t.a1,t.a2,t.final]})
const planReceipt=d=>{
  if(!Number.isSafeInteger(d?.revision)||d.revision<0||!['none','current','stale'].includes(d.sourceStatus)||
     (d.draft!==null && (!d.draft || !validateDraft(d.draft).ok)))throw Error('Invalid plan receipt')
  return d
}
function explainError(e,draft,t) {
  const groupIndex=/^groups\[(\d+)\]/.exec(e.path), itemIndex=/\.items\[(\d+)\]/.exec(e.path)
  const group=groupIndex?draft.groups[+groupIndex[1]]:null, item=itemIndex?group?.items?.[+itemIndex[1]]:null
  const field=e.path.split('.').at(-1), fieldLabel=({score:t.score,max:t.max,weight:item?t.itemWeight:t.weight,earned:t.bonus,min:t.min,letter:t.letter,gpa:'GPA'})[field]
  const context=[group?.label,item?.label,e.path.startsWith('scale')?t.scale:null,fieldLabel].filter(Boolean).join(' · ')
  const reason=['weight-sum','item-weights'].includes(e.code)?t.checkWeight:
    ['duplicate-threshold','zero-threshold','letter','scale'].includes(e.code)?t.checkThreshold:
    ['item-count','group-count'].includes(e.code)?t.checkCount:
    ['range','decimal','required'].includes(e.code)?t.checkRange:e.code==='label'?t.checkLabel:t.wrong
  return (context?context+': ':'')+reason
}

function Suggestion({client,courseId,documents,locale,t,onApply,deny}) {
  const [doc,setDoc]=useState(''), [preview,setPreview]=useState(null), [working,setWorking]=useState(false), [error,setError]=useState(false)
  const ctrl=useRef(null), source=documents.filter(d=>d.status==='ready' && d.is_syllabus!==false).find(d=>d.id===doc)
  const available=documents.filter(d=>d.status==='ready' && d.is_syllabus!==false)
  useEffect(()=>()=>ctrl.current?.abort(),[])
  useEffect(()=>{ctrl.current?.abort();setPreview(null);setWorking(false);setError(false)},[doc,source?.version,locale])
  async function review(){
    if(!source||working)return
    ctrl.current?.abort();const c=new AbortController();ctrl.current=c
    setWorking(true);setPreview(null);setError(false)
    try{
      const {data}=await client.suggestGrades(courseId,doc,locale,{signal:c.signal})
      c.signal.throwIfAborted()
      if(data?.status==='suggested'){
        if(data.schemaSource?.documentId!==doc||!Array.isArray(data.groups)||!data.groups.length||
           !Array.isArray(data.sources)||data.groups.some(g=>!g?.id||typeof g.label!=='string')||
           data.sources.some(s=>typeof s?.locator!=='string'||!data.groups.some(g=>g.id===s.groupId))||
           !validateDraft({...initialPlan(t),groups:data.groups,finalGroupId:data.finalGroupId,schemaSource:data.schemaSource}).ok)throw Error('Invalid source review')
        setPreview(data)
      }else if(data?.status==='manual')setPreview(data)
      else throw Error('Invalid suggestion')
    }catch(e){if(!c.signal.aborted && !deny?.(e))setError(true)}
    finally{if(!c.signal.aborted)setWorking(false)}
  }
  return <details className="sc-grade-disclosure"><summary>{t.smart}</summary>
    {!available.length?<p>{t.noDocs}</p>:<><div className="sc-grade-fields"><label className="sc-grade-field"><span>{t.doc}</span>
      <select value={source?doc:''} onChange={e=>{ctrl.current?.abort();setPreview(null);setDoc(e.target.value)}}>
        <option value="">{t.choose}</option>{available.map(d=><option key={d.id} value={d.id}>{d.title}</option>)}</select></label>
      <Action disabled={!source||working} onClick={review}>{working?t.loading:t.review}</Action></div>
      {error && <p role="alert">{t.loadError}</p>}
      {source && preview && (preview.status==='manual'?<p role="status">{t[{scheme_ambiguous:'ambiguous',text_incomplete:'incomplete'}[preview.reason]||'noScheme']}</p>:
        <div className="sc-grade-review"><h4>{t.preview}</h4>
          <ul>{preview.groups.map(g=><li key={g.id}><bdi>{g.label}</bdi>{' · '+g.weight+'%'}
            {Array.isArray(g.items) && g.items.length>0 && <ul>{g.items.map(i=><li key={i.id}><bdi>{i.label}</bdi>{' · '+t.max+': '+i.max}</li>)}</ul>}
            {preview.sources.filter(s=>s.groupId===g.id).map((s,i)=><small key={i}>{t.source}: <bdi>{s.locator}</bdi></small>)}</li>)}</ul>
          <p>{t.replace}</p><div className="sc-grade-actions"><Action primary onClick={()=>{onApply(preview);setPreview(null)}}>{t.apply}</Action>
          <Action onClick={()=>setPreview(null)}>{t.cancel}</Action></div></div>)}
    </>}
  </details>
}

function Summary({t,calc,fmt,draft,target,onTarget}) {
  const titleId=useId(), final=requiredFinal(draft,target), validTarget=target!==null&&target!==''
  return <section className="sc-grade-summary" aria-labelledby={titleId}><h3 id={titleId}>{t.progress}</h3>
    {calc.ok?<><div className="sc-grade-total"><strong>{fmt(calc.earned)}</strong><span>{t.pct}</span></div>
      <progress aria-label={t.earned} value={Math.min(100,Math.max(0,calc.earned))} max={100}></progress>
      <dl><div><dt>{t.graded}</dt><dd>{fmt(calc.gradedWeight)}%</dd></div><div><dt>{t.remaining}</dt><dd>{fmt(calc.remaining)}</dd></div><div><dt>{t.possible}</dt><dd>{fmt(calc.maxPossible)}</dd></div>
        <div><dt>{t.estimated}</dt><dd>{calc.complete?fmt(calc.displayedFinal)+'%':'—'}</dd></div>
        {calc.complete && calc.letter!=null && <><div><dt>{t.letter}</dt><dd><bdi>{calc.letter}</bdi></dd></div>
          <div><dt>GPA</dt><dd>{fmt(calc.gpa)}</dd></div></>}</dl>
      {!calc.complete && <p className="sc-grade-small">{t.gradePending}</p>}
    </>:<p className="sc-grade-small">{t.wrong}</p>}
    <div className="sc-grade-goal"><h3>{t.target}</h3>
      <NumberField label={t.targetScore} value={target} onChange={onTarget} placeholder="80"/>
      {validTarget && <p role="status" className="sc-grade-target-result">{final.status==='needed'?
        <>{t.needed}: <strong>{fmt(final.required)}{final.unit==='percent'?'%':''}</strong></>:
        t[{met:'met',unreachable:'unreachable','missing-other':'missingOther','pending-bonus':'pendingBonus','no-final':'noFinal'}[final.status]||'invalidTarget']}</p>}
    </div>
  </section>
}

export default function GradePlanner({client,courseId,documents=[],locale='en',deny}) {
  const t=gradeCopy(locale),formatter=new Intl.NumberFormat(locale,{maximumFractionDigits:4})
  const fmt=n=>(typeof n==='number'||(typeof n==='string'&&n.trim()!==''))&&Number.isFinite(Number(n))?formatter.format(Number(n)):'—'
  const [draft,setDraft]=useState(null), [scenario,setScenario]=useState(null), [baseline,setBaseline]=useState(null)
  const [version,setVersion]=useState(0), [rev,setRev]=useState(0), [state,setState]=useState('loading'), [problem,setProblem]=useState('')
  const [stale,setStale]=useState(false), [example,setExample]=useState(false), [config,setConfig]=useState(false), [target,setTarget]=useState(null)
  const saveRef=useRef(null), busy=useRef(false), retryKey=useRef(null), lang=useRef(locale), defaultLang=useRef(locale);lang.current=locale
  useEffect(()=>{
    const c=new AbortController()
    setState('loading');setProblem('');setScenario(null);retryKey.current=null;busy.current=false
    client.getGrades(courseId,{signal:c.signal}).then(({data})=>{
      c.signal.throwIfAborted()
      const d=planReceipt(data), plan=d.draft||initialPlan(gradeCopy(lang.current))
      setDraft(plan);setBaseline(gradeSignature(plan));setRev(d.revision);setStale(d.sourceStatus==='stale')
      defaultLang.current=lang.current;setConfig(false);setExample(!d.draft);setState('ready')
    }).catch(e=>{if(!c.signal.aborted&&!deny?.(e))setState('loadError')})
    return ()=>{c.abort();saveRef.current?.abort()}
  },[client,courseId,version,deny])

  useEffect(()=>{
    if(!example || defaultLang.current===locale)return
    const old=gradeCopy(defaultLang.current), next=gradeCopy(locale)
    defaultLang.current=locale
    // Translate our own template labels only, never user names or source text.
    const relabel=plan=>plan&&({...plan,groups:plan.groups.map(g=>
      ['a1','a2','final'].includes(g.id)&&g.label===old[g.id]?{...g,label:next[g.id]}:g)})
    setDraft(relabel);setScenario(relabel)
  },[locale,example])
  const view=scenario||draft, result=view?calculate(view):null
  const dirty=draft && gradeSignature(draft)!==baseline
  const setActual=next=>{setDraft(next);setProblem('');setState('ready');retryKey.current=null}
  const edit=next=>scenario?setScenario(next):setActual(config?{...next,mode:'detailed'}:next)
  async function save(){
    if(!draft || !result?.ok || !dirty||busy.current||scenario||problem==='conflict'||(stale && draft.schemaSource))return
    busy.current=true;setState('saving');setProblem('')
    const c=new AbortController();saveRef.current=c
    const key=retryKey.current||crypto.randomUUID();retryKey.current=key
    try{
      const {data}=await client.saveGrades(courseId,rev,draft,{idempotencyKey:key,signal:c.signal})
      c.signal.throwIfAborted();const d=planReceipt(data)
      if(!d.draft||d.revision<rev||d.revision===rev&&gradeSignature(d.draft)!==gradeSignature(draft))throw Error('Invalid saved plan')
      setDraft(d.draft);setBaseline(gradeSignature(d.draft));setRev(d.revision);setState('saved');setStale(d.sourceStatus==='stale')
      setExample(false);retryKey.current=null
    }catch(e){if(!c.signal.aborted && !deny?.(e)){setState('ready');setProblem(e.status===409?'conflict':'saveError')}}
    finally{if(!c.signal.aborted)busy.current=false}
  }
  if(state==='loading')return <p role="status">{t.loading}</p>
  if(state==='loadError'||!view)return <div className="sc-card"><p role="alert">{t.loadError}</p><Action onClick={()=>setVersion(x=>x+1)}>{t.retry}</Action></div>
  const addSuggestion=s=>{
    setActual({...draft,mode:'detailed',groups:structuredClone(s.groups),finalGroupId:s.finalGroupId,
      schemaSource:{...s.schemaSource}})
    setStale(false);setExample(false);setConfig(true)
  }
  return <section className="sc-grade" aria-label={t.title}>
    <header className="sc-grade-head"><div><h2>{t.title}</h2><p>{t.intro}</p></div></header>
    <fieldset className="sc-grade-frame" disabled={state==='saving'}><div className="sc-grade-modes" role="group" aria-label={t.title}>
      <Action aria-pressed={!scenario} onClick={()=>setScenario(null)}>{t.actual}</Action>
      <Action aria-pressed={!!scenario} onClick={()=>{if(!scenario)setScenario(structuredClone(draft))}}>{t.scenario}</Action>
    </div>
    {scenario && <div className="sc-grade-banner"><p>{t.scenarioHint}</p><Action onClick={()=>setScenario(structuredClone(draft))}>{t.resetScenario}</Action></div>}
    {stale && !scenario && <div className="sc-grade-banner"><p>{t.stale}</p>
      <Action onClick={()=>{const {schemaSource,...manual}=draft;setActual(manual);setStale(false)}}>{t.detach}</Action></div>}
    <div className="sc-grade-layout">
      <div className="sc-grade-main"><section className="sc-grade-card"><div className="sc-grade-subhead"><h3>{t.marks}</h3>
        {!scenario && <Action aria-pressed={config} onClick={()=>setConfig(v=>!v)}>{config?t.quick:t.configure}</Action>}</div>
        <p className="sc-grade-small">{t.pendingHelp}</p>
        {example ? <p className="sc-grade-example">{t.example}</p> : <p className="sc-grade-small">{view.schemaSource
          ? t.reviewedSource+(documents.find(d=>d.id===view.schemaSource.documentId)?.title ? ': '+documents.find(d=>d.id===view.schemaSource.documentId).title : '')
          : t.manualPlan}</p>}
        <GradeEntries t={t} draft={view} onChange={edit} config={!scenario && config} results={result} fmt={fmt} simulation={!!scenario}/>
      </section>
      {!scenario && <><Suggestion {...{client,courseId,documents,locale,t,deny}} onApply={addSuggestion}/>
        <ScaleEditor {...{t,draft}} onChange={setActual}/></>}
      </div>
      <Summary {...{t,draft:view,calc:result,fmt,target,onTarget:setTarget}}/>
    </div>
    {!result.ok && <div className="sc-grade-error" role="alert"><strong>{t.invalid}</strong>
      <ul>{[...new Set(result.errors.map(e=>explainError(e,view,t)))].slice(0,6).map(msg=><li key={msg}>{msg}</li>)}</ul></div>}
    {!scenario && <footer className="sc-grade-footer"><Action primary disabled={!result.ok||!dirty||problem==='conflict'||(stale&&!!draft.schemaSource)} onClick={save}>{t[state==='saving'?'saving':'save']}</Action>
      <span role="status">{problem?'':state==='saved'?t.saved:dirty?t.unsaved:''}</span>
      {problem && <><span className="sc-error" role="alert">{t[problem]}</span>{problem==='conflict' && <Action onClick={()=>setVersion(x=>x+1)}>{t.reload}</Action>}</>}
    </footer>}
    </fieldset><p className="sc-grade-small">{t.policy}</p>
  </section>
}

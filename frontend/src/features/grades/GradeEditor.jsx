import React, {useId} from 'react'
import {Action} from '../../app/components.jsx'

// Keep the editing string intact (including a trailing decimal separator) until
// blur. An empty score is null, never 0; unparseable input remains invalid.
export function NumberField({label,value,onChange,placeholder,disabled,extra,id:givenId}) {
  const ownId=useId(), id=givenId || ownId
  const [editing,setEditing]=React.useState(null)
  return <label className="sc-grade-field" htmlFor={id}><span>{label}</span>
    <input id={id} inputMode="decimal" type="text" maxLength={24} autoComplete="off" disabled={disabled}
      value={editing ?? value ?? ''} placeholder={placeholder}
      onFocus={e=>setEditing(e.target.value)} onBlur={()=>setEditing(null)}
      onChange={e=>{
        const raw=e.target.value, normalized=raw.trim().replace(',','.')
        setEditing(raw)
        // Check precision before Number can collapse an invalid value onto a valid boundary.
        const decimal=/^(?:\d{1,5}(?:\.\d{0,4})?|\.\d{1,4})$/.test(normalized)
        onChange(!normalized ? null : decimal ? Number(normalized) : normalized)
      }}/>{extra && <small>{extra}</small>}</label>
}
function TextField({label,value,onChange,maxLength=80}) {
  return <label className="sc-grade-field"><span>{label}</span>
    <input type="text" autoComplete="off" maxLength={maxLength} value={value} onChange={e=>onChange(e.target.value)}/></label>
}
function Select({label,value,onChange,options}) {
  const id=useId()
  return <label className="sc-grade-field" htmlFor={id}><span id={id+'-label'}>{label}</span><select id={id} aria-labelledby={id+'-label'} value={value ?? ''} onChange={e=>onChange(e.target.value)}>
    {options.map(([key,text])=><option key={key} value={key}>{text}</option>)}</select></label>
}
export const newId=()=>crypto.randomUUID()
const makeItem=(t,n)=>({id:newId(),label:t.item+' '+n,max:null,score:null})
function BonusEditor({t,bonus,onChange,config,scope}) {
  if(!config&&!bonus)return null
  return <fieldset className="sc-grade-bonus"><legend>{scope}</legend>
    {config && <label className="sc-grade-check"><input type="checkbox" checked={!!bonus}
      onChange={e=>onChange(e.target.checked?{max:null,earned:null,cap:'at-max'}:undefined)}/>{t.enableBonus}</label>}
    {bonus && <div className="sc-grade-fields">
      <NumberField label={scope+' · '+t.score} placeholder={t.pending} value={bonus.earned} onChange={earned=>onChange({...bonus,earned})}/>
      {config && <><NumberField label={scope+' · '+t.max} value={bonus.max} onChange={max=>onChange({...bonus,max})}/>
        <Select label={t.cap} value={bonus.cap} onChange={cap=>onChange({...bonus,cap})} options={[['at-max',t.capped],['extra',t.extra]]}/></>}
    </div>}</fieldset>
}
const setOptional=(draft,key,value)=>{
  const next={...draft}
  if(value===undefined)delete next[key]; else next[key]=value
  return next
}

export function GradeEntries({t,draft,onChange,config,results,fmt,simulation=false}) {
  const update=(id,fn)=>onChange({...draft,groups:draft.groups.map(g=>g.id===id?fn(g):g)})
  const count=draft.groups.reduce((n,g)=>n+(g.items?.length||0),0)
  return <div className="sc-grade-groups">{draft.groups.map((g,n)=>{
    const change=fn=>update(g.id,fn), field=(key,value)=>change(x=>({...x,[key]:value}))
    const withItems=(x,items)=>setOptional({...x,items},'max',undefined)
    const byItem=(id,fn)=>change(x=>withItems(x,x.items.map(i=>i.id===id?fn(i):i)))
    const result=results.ok && results.groups.find(r=>r.id===g.id)
    const explicit=g.items?.some(i=>i.weight!=null)
    return <fieldset key={g.id} className="sc-grade-group" data-grade-group={g.id}>
      <legend><span className="sc-grade-index" aria-hidden="true">{String(n+1).padStart(2,'0')}</span> {g.label || t.group}</legend>
      <div className="sc-grade-group-meta">{g.weight ?? '—'}% · {g.mode==='items'?t.items:t.total}
        {g.mode==='items' && result && <> · {fmt(result.rawEarned)} {t.full} {fmt(result.rawMax)}</>}</div>
      {config && <div className="sc-grade-fields">
        <TextField label={t.name} value={g.label} onChange={label=>field('label',label)}/>
        <NumberField label={t.weight} value={g.weight} onChange={w=>field('weight',w)}/>
      </div>}
      {g.mode==='total' && <div className="sc-grade-fields">
        <NumberField label={t.score+' · '+(g.label||t.group)} value={g.score} placeholder={g.max!=null?t.max+' '+fmt(g.max):t.pending}
          extra={g.max!=null?t.max+': '+fmt(g.max):undefined} onChange={s=>field('score',s)}/>
        {config && <NumberField label={t.max} value={g.max} onChange={m=>field('max',m)}/>}
      </div>}
      {g.mode==='items' && <>
        {config && <label className="sc-grade-check"><input type="checkbox" checked={!!explicit}
          onChange={e=>change(x=>setOptional({...x,items:x.items.map(i=>setOptional(i,'weight',e.target.checked?0:undefined))},'max',undefined))}/>{t.weighted}</label>}
        {config && !explicit && <small>{t.pool}</small>}
        {g.items.map(i=><div key={i.id} className="sc-grade-item">
          <div className="sc-grade-fields">
            {config && <TextField label={t.name} value={i.label} onChange={label=>byItem(i.id,v=>({...v,label}))}/>}
            <NumberField label={(i.label||t.item)+' · '+t.score} value={i.score} placeholder={t.max+' '+(i.max==null?'—':fmt(i.max))}
              extra={i.max!=null?t.max+': '+fmt(i.max):undefined} onChange={score=>byItem(i.id,v=>({...v,score}))}/>
            {config && <><NumberField label={t.max} value={i.max} onChange={max=>byItem(i.id,v=>({...v,max}))}/>
              {/* A blank required weight stays invalid until entered or explicitly switched to pooled points. */}
              {explicit && <NumberField label={t.itemWeight} value={i.weight} onChange={weight=>byItem(i.id,v=>({...v,weight:weight??''}))}/>}</>}
          </div>
          {config && <Action onClick={()=>change(x=>withItems(x,x.items.filter(v=>v.id!==i.id)))} aria-label={t.remove+': '+i.label}>{t.remove}</Action>}
        </div>)}
        {config && <Action disabled={g.items.length>=80||count>=200} onClick={()=>change(x=>withItems(x,[...x.items,setOptional(makeItem(t,x.items.length+1),'weight',explicit?0:undefined)]))}>{t.addItem}</Action>}
      </>}
      <BonusEditor t={t} scope={t.groupBonus} config={config} bonus={g.bonus} onChange={b=>change(x=>setOptional(x,'bonus',b))}/>
      {config && <details className="sc-grade-switch"><summary>{t.resetGroup}</summary><p>{t.switchWarning}</p>
        <Action disabled={g.mode==='total'&&count>=200} onClick={()=>change(x=>{
          const {score,max,items,...base}=x
          return g.mode==='total'?{...base,mode:'items',items:[makeItem(t,1)]}:{...base,mode:'total',score:null,max:null}
        })}>{g.mode==='total'?t.items:t.total}</Action>
        <Action className="sc-danger" disabled={draft.groups.length<=1} onClick={()=>onChange({...draft,
          finalGroupId:g.id===draft.finalGroupId?null:draft.finalGroupId,groups:draft.groups.filter(x=>x.id!==g.id)})}>{t.remove+': '+(g.label||t.group)}</Action>
      </details>}
    </fieldset>
  })}
  {config && <Action disabled={draft.groups.length>=40} onClick={()=>onChange({...draft,mode:'detailed',groups:[...draft.groups,{id:newId(),label:t.group+' '+(draft.groups.length+1),weight:null,mode:'total',max:null,score:null}]})}>{t.addGroup}</Action>}
  {config && <Select label={t.finalGroup} value={draft.finalGroupId} onChange={val=>onChange({...draft,finalGroupId:val||null})}
    options={[[ '',t.choose],...draft.groups.map(g=>[g.id,g.label||t.group])]}/>}
  <BonusEditor t={t} scope={t.courseBonus} config={config&&!simulation} bonus={draft.bonus} onChange={b=>onChange(setOptional(draft,'bonus',b))}/>
  </div>
}

export function ScaleEditor({t,draft,onChange}) {
  const round=draft.rounding
  const setRound=(key,val)=>onChange({...draft,rounding:{...round,[key]:val}})
  const setRows=scale=>onChange({...draft,scale})
  const setCell=(idx,key,val)=>setRows(draft.scale.map((r,i)=>idx===i?{...r,[key]:val}:r))
  return <details className="sc-grade-disclosure"><summary>{t.scale} · {t.rounding}</summary>
    <p>{t.scaleHelp}</p>
    {draft.scale.map((r,i)=><div className="sc-grade-item" key={i}><div className="sc-grade-fields">
      <NumberField label={t.min} value={r.min} onChange={v=>setCell(i,'min',v)}/>
      <TextField label={t.letter} maxLength={12} value={r.letter} onChange={v=>setCell(i,'letter',v)}/>
      <NumberField label="GPA" value={r.gpa} onChange={v=>setCell(i,'gpa',v)}/>
    </div><Action aria-label={t.remove+' '+(i+1)} onClick={()=>setRows(draft.scale.filter((_,idx)=>idx!==i))}>{t.remove}</Action></div>)}
    <Action disabled={draft.scale.length>=32} onClick={()=>setRows([...draft.scale,{min:draft.scale.length?null:0,letter:'',gpa:null}])}>{t.addBand}</Action>
    <div className="sc-grade-fields"><Select label={t.rounding} value={round.mode} onChange={v=>setRound('mode',v)}
      options={[['half-up',t.nearest],['floor',t.floor],['ceil',t.ceil]]}/>
      <Select label={t.digits} value={String(round.digits)} onChange={v=>setRound('digits',Number(v))} options={[0,1,2,3,4].map(i=>[String(i),i])}/>
      <Select label={t.basis} value={round.basis||'raw'} onChange={v=>setRound('basis',v)} options={[['raw',t.raw],['rounded',t.rounded]]}/></div>
  </details>
}

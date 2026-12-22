import React, {useEffect,useMemo,useRef,useState} from 'react'
import {Action} from '../../app/components.jsx'
import {assistantDocumentRow} from './chatClient.js'
import {assistantLabel,providerLabel} from './assistantCopy.js'

const docState = status => status==='ready'?'ready':status==='failed'?'incomplete':'processing'

function localReset(value, locale) {
  return new Intl.DateTimeFormat(({en:'en-GB',ru:'ru-RU',kk:'kk-KZ'})[locale]??'en-GB',
    {hour:'2-digit', minute:'2-digit', hourCycle:'h23', timeZone:'Asia/Almaty'}).format(new Date(value))
}

/** State belongs to this verified client, course and thread; no browser persistence. */
export function useAssistant({client,courseId,threadId,readRows,pendingSourceId}) {
  const scope = useMemo(()=>({client,courseId,threadId}),[client,courseId,threadId])
  const [statusView,setStatus] = useState(null)
  const [docView,setDocuments] = useState(null)
  const [preference,setPreference] = useState(()=>pendingSourceId ? {scope,active:true,selected:pendingSourceId} : null)
  const [statusCycle,refresh] = useState(0)
  const [docsCycle,refreshDocs] = useState(0)
  const [writeView,setWrite] = useState(null)
  const statusController = useRef(null)
  const writeController = useRef(null)
  const consentIntent = useRef(null)
  const status = statusView?.scope===scope ? statusView.data : null
  const checking = statusView?.scope!==scope || statusView.checking
  const prefs = preference?.scope===scope ? preference : {}
  const {active=false,selected='',allowRecent=false,allowTasks=false,includeRecent=false}=prefs
  const docs = docView?.scope===scope ? docView : {}
  const write = writeView?.scope===scope ? writeView : {}

  function choose(patch) {
    setPreference(previous=>({...(previous?.scope===scope?previous:{}),scope,...patch}))
  }

  function recheck() {
    statusController.current?.abort()
    setStatus(previous=>previous?.scope===scope ? {...previous,checking:true} : {scope,checking:true})
    refresh(value=>value+1)
  }

  useEffect(()=>{
    const controller = new AbortController()
    statusController.current = controller
    client.assistantStatus({signal:controller.signal}).then(data=>{
      if (!controller.signal.aborted) setStatus({scope,data,checking:false})
    }).catch(()=>{
      if (!controller.signal.aborted) setStatus({scope,data:null,checking:false})
    })
    return ()=>controller.abort()
  },[client,scope,statusCycle])

  useEffect(()=>{
    function restore(event) { if (event.persisted) recheck() }
    window.addEventListener('pageshow',restore)
    return ()=>window.removeEventListener('pageshow',restore)
  },[scope])

  const resetAt = status?.resetsAt
  useEffect(()=>{
    const elapsed = Date.parse(resetAt) - Date.now()
    if (!Number.isFinite(elapsed) || elapsed < -1000 || elapsed > 86400000) return
    const timer = setTimeout(recheck, Math.max(0, elapsed) + 1200)
    return ()=>clearTimeout(timer)
  },[scope,resetAt])

  useEffect(()=>()=>{
    writeController.current?.abort()
    consentIntent.current=null
  },[scope])

  useEffect(()=>{
    if (!active || !status?.available) return
    const controller = new AbortController()
    setDocuments({scope,loading:true})
    readRows(options=>client.listAssistantDocuments(courseId,options),assistantDocumentRow,controller.signal)
      .then(items=>{
        if (!controller.signal.aborted) setDocuments({scope,items})
      }).catch(()=>{
        if (!controller.signal.aborted) setDocuments({scope,error:true})
      })
    return ()=>controller.abort()
  },[client,courseId,scope,active,status?.available,docsCycle,readRows])

  const selectedDoc = docs.items?.find(row=>row.id===selected) ?? null

  async function consent(accepted) {
    if (!status?.noticeVersion || checking || consentIntent.current?.running ||
        (accepted && (!status.available || !active))) return
    const body = {
      notice_version:status.noticeVersion,accepted,
      ...(accepted ? {include_recent_context:allowRecent,include_tasks:allowTasks} : {}),
    }
    const signature = JSON.stringify(body)
    let operation = consentIntent.current
    if (operation?.signature!==signature || operation.scope!==scope) {
      operation = {signature,scope,key:crypto.randomUUID()}
    }
    consentIntent.current=operation
    operation.running=true
    const controller = new AbortController()
    writeController.current = controller
    setWrite({scope,pending:true})
    if (!accepted) choose({active:false,selected:'',allowRecent:false,allowTasks:false,includeRecent:false})
    try {
      await client.assistantConsent(body,{idempotencyKey:operation.key,signal:controller.signal})
      if (!controller.signal.aborted) {
        consentIntent.current=null
        choose({includeRecent:false,allowRecent:false,allowTasks:false})
        recheck()
        setWrite({scope})
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error?.code==='assistant_notice_changed') {
          consentIntent.current=null
          choose({includeRecent:false,allowRecent:false,allowTasks:false})
          recheck()
        }
        setWrite({scope,error:true,revokedRequested:!accepted})
      }
    } finally {
      operation.running=false
    }
  }

  return {
    status, checking, active, choose, docs, selectedDoc, selected, allowRecent, allowTasks, includeRecent,
    recheck, consent, write,
    clearDocs:()=>{
      setDocuments({scope,loading:true})
      refreshDocs(value=>value+1)
    },
    canSend:active && !checking && !write.pending && !write.revokedRequested && status?.available &&
      status.consent.current && status.used < status.limit && selectedDoc?.status==='ready',
  }
}

function ReceiverList({recipients,a}) {
  return <>
    <p>{a('receivers')}</p>
    <ol className="sc-assistant-receivers">
      {recipients.map(({provider,operator,model,handling}) => <li key={provider}>
        <strong>{providerLabel[provider]}</strong> · <span dir="auto">{operator}</span>
        {model && <small dir="ltr"> · {model}</small>}
        {handling && <div dir="auto">{handling}</div>}
      </li>)}
    </ol>
  </>
}

export function AssistantPanel({value,locale,locked}) {
  const a = key=>assistantLabel(locale,key)
  const {status,checking,active,choose,docs,selectedDoc,selected,clearDocs,
    allowRecent,allowTasks,includeRecent,consent,write}=value
  const canManage = !!status?.consent.hasUnrevoked
  if (!active && !status?.available && !canManage) return null

  return <section className="sc-assistant-panel" aria-label={a('title')}>
    <label className="sc-assistant-toggle">
      <input type="checkbox" checked={active} disabled={locked || (!active && (!status?.available || checking))}
        onChange={event=>choose({active:event.target.checked,includeRecent:false})} />
      <strong>{a('title')}</strong>
    </label>
    {canManage && <Action disabled={checking || write.pending} onClick={()=>consent(false)}>{a('revoke')}</Action>}
    {!!write.error && <p role="alert" className="sc-error">{a('consentError')}</p>}
    {active && !status?.available && <p role="status">{a('unavailable')}</p>}
    {active && status?.available && <>
      <p>{a('explain')}</p>
      <p className="sc-assistant-usage" aria-live="polite">
        {a('usage').replace('{used}',status.used).replace('{limit}',status.limit)}
        <small> · {a('reset').replace('{time}', localReset(status.resetsAt,locale))}</small>
      </p>
      <p>{a(status.used>=status.limit?'dailyLimit':'budget')}</p>
      <label className="sc-assistant-document">
        {a('document')}
        <select value={selectedDoc?.id??selected} disabled={locked || !docs.items?.length}
          onChange={event=>choose({selected:event.target.value,includeRecent:false})}>
          <option value="">{a('choose')}</option>
          {docs.items?.map(row=><option key={row.id} value={row.id}>{row.title} · {a(docState(row.status))}</option>)}
        </select>
      </label>
      {docs.loading && <p role="status">{a('docsLoading')}</p>}
      {docs.error && <p role="alert">{a('unavailable')}</p>}
      {docs.items?.length===0 && <p role="status">{a('empty')}</p>}
      {selectedDoc?.status && selectedDoc.status!=='ready' && <p role="status">{a(docState(selectedDoc.status))}</p>}
      <Action disabled={locked || docs.loading} onClick={clearDocs}>{a('docsRefresh')}</Action>
      <p>{a('disclosure')}</p>
      {selectedDoc?.status==='ready' && <p dir="auto">{a('chosenSend').replace('{document}',selectedDoc.title)}</p>}
      <ReceiverList recipients={status.recipients} a={a}/>
      <p>{a('privacy')}</p>
      <p>{a('noFact')}</p>
      {!status.consent.current && <>
        <p role="status">{a('needConsent')}</p>
        <label><input type="checkbox" checked={allowRecent} disabled={write.pending || locked}
          onChange={event=>choose({allowRecent:event.target.checked})}/> {a('recent')}</label>
        <label><input type="checkbox" checked={allowTasks} disabled={write.pending || locked}
          onChange={event=>choose({allowTasks:event.target.checked})}/> {a('tasks')}</label>
        <div className="sc-actions">
          <Action disabled={write.pending || locked || checking || selectedDoc?.status!=='ready'} onClick={()=>consent(true)}>{a('accept')}</Action>
          <Action disabled={write.pending || locked} onClick={()=>choose({active:false,selected:'',allowRecent:false,allowTasks:false})}>{a('decline')}</Action>
        </div>
      </>}
      {status.consent.current && status.consent.recent && <label title={a('consentRecent')}>
        <input type="checkbox" checked={includeRecent} disabled={locked}
          onChange={event=>choose({includeRecent:event.target.checked})}/> {a('recentThis')}
      </label>}
      {status.consent.current && status.consent.tasks && <p>{a('consentTasks')}</p>}
    </>}
  </section>
}

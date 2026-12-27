import React, {useEffect,useMemo,useRef,useState} from 'react'
import {Action} from '../../app/components.jsx'
import {assistantDocumentRow,assistantStatusRow} from './chatClient.js'
import {assistantLabel,providerLabel} from './assistantCopy.js'
import {syllabusChoice} from './chatV3State.js'
import {assistantMode} from './assistantMode.js'
import {mayShareChatMode,setChatMode} from './chatModePreference.js'
import {budgetClock,budgetSchedule,budgetWindowCurrent,captureBudgetReceipt} from './budgetFreshness.js'

const docState = status => status==='ready'?'ready':status==='failed'?'incomplete':'processing'

/** Live state belongs to this verified client, course and thread. Only a restrictive mode hint is stored. */
export function useAssistant({client,courseId,preferenceUser,thread,conversation,readRows,readyVersion,readyDocuments,pendingSourceId,pendingOrdinary}) {
  const scope = useMemo(()=>({client,courseId,conversation}),[client,courseId,conversation])
  // A server can return the same pre-reset receipt after a reset read.
  // Remember automatic attempts for this verified scope, not just one
  // response/effect, so that old boundary cannot cause a GET loop.
  const attemptedResetReads=useMemo(()=>new Set(),[scope])
  const [statusView,setStatus] = useState(null)
  const [docView,setDocuments] = useState(null)
  const [preference,setPreference] = useState(null)
  const [statusCycle,refresh] = useState(0)
  const [docsCycle,refreshDocs] = useState(0)
  const [writeView,setWrite] = useState(null)
  const [,invalidateBudgetClock] = useState(0)
  const statusController = useRef(null)
  const writeController = useRef(null)
  const consentIntent = useRef(null)
  const consentEpoch = useRef(0)
  const status = statusView?.scope===scope ? statusView.data : null
  const budgetReceipt = statusView?.scope===scope ? statusView.receipt : null
  const schedule = statusView?.scope===scope ? statusView.schedule : null
  const checking = statusView?.scope!==scope || statusView.checking
  const primaryOffered = statusView?.scope===scope && statusView.primaryOffered===true
  const prefs = preference?.scope===scope ? preference : {}
  const {allowRecent=false,includeRecent=false}=prefs
  const scopeLocal = !mayShareChatMode(conversation,preferenceUser,courseId,thread)
  const {active,localOnly} = assistantMode({status,checking,preferred:scopeLocal?false:prefs.active,primaryOffered,
    pendingSourceId,pendingOrdinary})
  const resolvingDefault = !scopeLocal && prefs.active===undefined && !pendingSourceId && !pendingOrdinary && checking && !status
  const docs = docView?.scope===scope && docView.readyVersion===readyVersion ? docView : {}
  const write = writeView?.scope===scope ? writeView : {}

  function choose(patch,{ordinary=false}={}) {
    // Legacy "ordinary chat" is a different explicit route and may have
    // separate Groq consent. It may retain, but never create, a live scoped
    // grant. Auto's "only local" and revocation always close that grant.
    if (Object.hasOwn(patch,'active') && !(ordinary && patch.active===false && mayShareChatMode(conversation,preferenceUser,courseId,thread))) {
      const allowed=setChatMode(conversation,patch.active,preferenceUser,courseId,thread)
      patch={...patch,active:allowed}
    }
    setPreference(previous=>({...(previous?.scope===scope?previous:{}),scope,...patch}))
  }

  function recheck() {
    statusController.current?.abort()
    setStatus(previous=>previous?.scope===scope ? {...previous,checking:true} : {scope,checking:true})
    refresh(value=>value+1)
  }

  useEffect(()=>{
    if (!conversation) return
    const controller = new AbortController()
    statusController.current = controller
    client.assistantStatus({signal:controller.signal}).then(data=>{
      if (!controller.signal.aborted) {
        const receipt=captureBudgetReceipt(data)
        setStatus(previous=>({scope,data,checking:false,receipt,
          schedule:budgetSchedule(data,receipt,previous?.scope===scope?previous.schedule:null),
          primaryOffered:data?.available===true || (previous?.scope===scope && previous.primaryOffered===true)}))
      }
    }).catch(()=>{
      if (!controller.signal.aborted) setStatus(previous=>({scope,data:null,checking:false,
        schedule:previous?.scope===scope?previous.schedule:null,
        primaryOffered:previous?.scope===scope && previous.primaryOffered===true}))
    })
    return ()=>controller.abort()
  },[client,scope,statusCycle])

  useEffect(()=>{
    function restore(event) { if (event.persisted) recheck() }
    window.addEventListener('pageshow',restore)
    return ()=>window.removeEventListener('pageshow',restore)
  },[scope])

  useEffect(()=>{
    if (!schedule) return
    const dates=[...new Set([schedule.personal,schedule.provider].filter(Number.isFinite))]
    if (!dates.length) return
    const expired=new Set()
    let invalidated=false
    function checkClock() {
      if (invalidated) return
      const clock=budgetClock(schedule.receipt)
      if (!clock) {
        // Wall clock jumps or suspension invalidate the receipt. One fresh
        // status GET, never a repeated retry loop for an untrusted clock.
        invalidated=true
        invalidateBudgetClock(n=>n+1)
        recheck()
        return
      }
      let changed=false,refreshNeeded=false
      for (const at of dates) {
        if (clock.now>=at&&!expired.has(at)) {expired.add(at);changed=true}
        // Hide exactly at the client boundary; read after the corresponding
        // estimated server boundary plus the existing 1.2s reset grace.
        if (clock.serverNow>=at+1200&&!attemptedResetReads.has(at)) {attemptedResetReads.add(at);refreshNeeded=true}
      }
      if (changed) invalidateBudgetClock(n=>n+1)
      if (refreshNeeded) recheck()
    }
    const clock=budgetClock(schedule.receipt)
    const timers=clock?dates.flatMap(at=>[
      setTimeout(checkClock,Math.max(0,at-clock.now)),
      setTimeout(checkClock,Math.max(0,at+1200-clock.serverNow)),
    ]):[]
    // No polling requests: check the local wall/monotonic clocks only, and
    // recheck once at a boundary or a detected clock change. Focus/resume
    // covers browsers that suspend background timers.
    const watchdog=setInterval(checkClock,1000)
    window.addEventListener('focus',checkClock)
    document.addEventListener('visibilitychange',checkClock)
    checkClock()
    return ()=>{
      timers.forEach(clearTimeout);clearInterval(watchdog)
      window.removeEventListener('focus',checkClock)
      document.removeEventListener('visibilitychange',checkClock)
    }
  },[scope,schedule,attemptedResetReads])

  useEffect(()=>()=>{
    writeController.current?.abort()
    consentIntent.current=null
  },[scope])

  useEffect(()=>{
    if (!active || !status?.available) return
    const controller = new AbortController()
    setDocuments({scope,readyVersion,loading:true})
    readRows(options=>client.listAssistantDocuments(courseId,options),assistantDocumentRow,controller.signal)
      .then(items=>{
        if (!controller.signal.aborted) setDocuments({scope,readyVersion,items:items.filter(row=>row.syllabus)})
      }).catch(()=>{
        if (!controller.signal.aborted) setDocuments({scope,readyVersion,error:true})
      })
    return ()=>controller.abort()
  },[client,courseId,scope,active,status?.available,docsCycle,readRows,readyVersion])

  const eligible=(row)=>row?.status==='ready' && readyDocuments.some(current=>current.id===row.id && current.version===row.version)
  // This belongs to the conversation, not to the current consent or status.
  // Only a picker gesture can replace it, never an inventory default.
  const sourcePin=conversation?.sourcePin
  function selectSource(row) {
    if (!row || !conversation) return
    conversation.sourcePin={
      id:row.id,version:row.version,title:row.title,syllabus:row.is_syllabus ?? row.syllabus,
    }
    choose({includeRecent:false})
  }
  const matchesPin=row=>row.id===sourcePin.id && row.version===sourcePin.version &&
    row.title===sourcePin.title && row.status==='ready' &&
    (row.is_syllabus ?? row.syllabus ?? true)===(sourcePin.syllabus ?? true)
  // During refresh use the primary Ready list. A contradictory completed
  // assistant inventory requires confirmation before sending again.
  const sourceChanged=!!sourcePin && !!(sourcePin.invalid ||
    !readyDocuments.some(matchesPin) ||
    (active && status?.available && sourcePin.syllabus!==false && docs.items &&
      !docs.items.some(matchesPin)))
  // Block synchronously on the first mismatch. Remember it even if the old
  // ID later returns or the assistant switches to local-only mode.
  useEffect(()=>{
    if (sourceChanged && !sourcePin.invalid && conversation.sourcePin===sourcePin) {
      conversation.sourcePin={...sourcePin,invalid:true}
    }
  },[conversation,sourcePin,sourceChanged])

  const selected = sourcePin && !pendingSourceId
    ? (sourceChanged || sourcePin.syllabus===false ? '' : sourcePin.id)
    : syllabusChoice(docs.items,prefs,pendingSourceId,eligible)
  const readySyllabuses=docs.items?.filter(eligible)??[]
  const staleInventory=!!docs.items?.some(row=>row.status==='ready' && !eligible(row))
  const selectedDoc = docs.items?.find(row=>row.id===selected) ?? null

  async function consent(accepted) {
    if (!status?.noticeVersion || checking || consentIntent.current?.running ||
        (accepted && (!status.available || !active || !eligible(selectedDoc)))) return
    const body = {
      notice_version:status.noticeVersion,accepted,
      ...(accepted ? {include_recent_context:status.followUp && allowRecent,include_tasks:false} : {}),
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
    if (!accepted) {
      consentEpoch.current++
      choose({active:false,allowRecent:false,includeRecent:false})
    }
    try {
      const reply = await client.assistantConsent(body,{idempotencyKey:operation.key,signal:controller.signal})
      if (!accepted && assistantStatusRow(reply?.data).consent.hasUnrevoked) throw new Error('Revocation not confirmed')
      if (!controller.signal.aborted) {
        consentIntent.current=null
        choose({includeRecent:false,allowRecent:false})
        recheck()
        setWrite({scope,revoked:!accepted})
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error?.code==='assistant_notice_changed') {
          consentIntent.current=null
          choose({includeRecent:false,allowRecent:false})
          recheck()
        }
        setWrite({scope,error:true,revokedRequested:!accepted})
      }
    } finally {
      operation.running=false
    }
  }

  return {
    eligible, readySyllabuses, staleInventory, status, budgetReceipt, checking, active, localOnly:localOnly||scopeLocal, scopeLocal, modeStorageError:conversation?.chatMode?.error, resolvingDefault, choose, docs, selectedDoc, selected, allowRecent, includeRecent,
    recheck, consent, write, consentEpoch,
    sourcePin,selectSource,sourceChanged,
    clearDocs:()=>{
      setDocuments({scope,readyVersion,loading:true})
      refreshDocs(value=>value+1)
    },
    canSend:!scopeLocal && active && !checking && !write.pending && !write.revokedRequested && status?.available &&
      status.consent.current && status.used < status.limit && eligible(selectedDoc),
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

export function AssistantPanel({value,locale,locked,auto=false,autoAvailable=false,onChooseLocal,hideModeControls=false}) {
  const a = key=>assistantLabel(locale,key)
  const {status,checking,active,resolvingDefault,choose,docs,selectedDoc,selected,clearDocs,
    allowRecent,includeRecent,consent,write}=value
  const localMode=(patch={})=>{
    if (autoAvailable) onChooseLocal?.()
    choose({active:false,includeRecent:false,...patch},{ordinary:!autoAvailable})
  }
  const revoke=()=>{
    if (autoAvailable) onChooseLocal?.()
    void consent(false)
  }
  if (resolvingDefault) return <section className="sc-assistant-panel" aria-label={a('title')}>
    <p role="status">{a('checkingMode')}</p>
    {!hideModeControls && <Action disabled={locked} onClick={()=>localMode()}>{a(autoAvailable?'autoOnlyLocal':'ordinaryMode')}</Action>}
  </section>
  const canManage = !!status?.consent.hasUnrevoked
  if (!active && !status?.available && !canManage) {
    if (!status?.noticeVersion || status.used===null) return null
    return <details className="sc-assistant-panel">
      <summary>{a('privacyControl')}</summary>
      <p>{a('privacyControlHelp')}</p>
      <Action disabled={locked || checking || write.pending || write.revoked===true} onClick={revoke}>{a('confirmRevoke')}</Action>
      {write.error && <p role="alert">{a('consentError')}</p>}
      {write.revoked && !checking && <p role="status">{a('revokeConfirmed')}</p>}
    </details>
  }

  const onlyReady = value.readySyllabuses.length===1 && value.eligible(selectedDoc)
  const drill = status?.qaOnly === true
  const compact = active && status?.available && status.consent.current && value.eligible(selectedDoc)
  const notice = active && status?.available && (drill ? <>
      <p>This test uses one synthetic syllabus and only runs local recovery on SmartCampus.</p>
      <Action disabled={locked || docs.loading} onClick={clearDocs}>{a('docsRefresh')}</Action>
    </> : <>
      <p>{a('explain')}</p>
      <p>{a('budget')}</p>
      <Action disabled={locked || docs.loading} onClick={clearDocs}>{a('docsRefresh')}</Action>
      <p>{a('disclosure')}</p>
      {value.eligible(selectedDoc) && <p dir="auto">{a('chosenSend').replace('{document}',selectedDoc.title)}</p>}
      <ReceiverList recipients={status.recipients} a={a}/>
      <p>{a('privacy')}</p>
      <p>{a('noFact')}</p>
      <p>{a(status.followUp ? 'consentRecent' : 'noMemory')}</p>
  </>)

  return <section className="sc-assistant-panel" aria-label={a('title')}>
    <div className="sc-assistant-controls">
    {!hideModeControls && <label className="sc-assistant-toggle">
      <input type="checkbox" checked={active} disabled={locked || (!active && (!status?.available || checking))}
        onChange={event=>event.target.checked ? choose({active:true,includeRecent:false}) : localMode()} />
      <strong>{a(auto?'autoExternal':'title')}</strong>
    </label>}
    {!hideModeControls && active && !drill && <Action disabled={locked} onClick={()=>localMode()}>{a(autoAvailable||auto?'autoOnlyLocal':'ordinaryMode')}</Action>}
    {canManage && <Action disabled={checking || write.pending} onClick={revoke}>{drill?'Withdraw rehearsal consent':a('revoke')}</Action>}
    </div>
    {!!write.error && <p role="alert" className="sc-error">{a('consentError')}</p>}
    {active && !status?.available && <p role="status">{a('unavailable')}</p>}
    {active && status?.available && <>
      {status.used>=status.limit && !checking && !write.pending && !write.revokedRequested && !write.revoked &&
        budgetWindowCurrent(status.resetsAt,value.budgetReceipt) && <p role="status">{a('dailyLimit')}</p>}
      {!onlyReady && !!docs.items?.length && <label className="sc-assistant-document">
        <span className={compact?'sc-sr':undefined}>{a('document')}</span>
        <select value={selectedDoc?.id??selected} disabled={locked || !docs.items?.length}
          onChange={event=>{const row=docs.items.find(item=>item.id===event.target.value)
            value.selectSource(row)
          }}>
          <option value="" disabled={!!value.sourcePin}>{a('choose')}</option>
          {docs.items?.map(row=><option key={row.id} value={row.id} disabled={row.status==='ready' && !value.eligible(row)}>{row.title} · {a(row.status==='ready' && !value.eligible(row)?'changed':docState(row.status))}</option>)}
        </select>
      </label>}
      {onlyReady && <p className="sc-v3-selected-document"><bdi>{selectedDoc.title}</bdi> · {a('ready')}</p>}
      {docs.loading && <p role="status">{a('docsLoading')}</p>}
      {docs.error && <p role="alert">{a('unavailable')}</p>}
      {value.staleInventory && !value.readySyllabuses.length && <p role="status">{a('changed')}</p>}
      {docs.items?.length===0 && <p role="status">{a('empty')}</p>}
      {selectedDoc?.status && selectedDoc.status!=='ready' && <p role="status">{a(docState(selectedDoc.status))}</p>}
      {compact ? <details>
        <summary>{drill?'Rehearsal data':a('sharing')}</summary>
        {notice}
      </details> : notice}
      {!status.consent.current && <>
        <p role="status">{drill?'Consent is required to run this synthetic rehearsal.':a('needConsent')}</p>
        {status.followUp && <label><input type="checkbox" checked={allowRecent} disabled={write.pending || locked}
          onChange={event=>choose({allowRecent:event.target.checked})}/> {a('recent')}</label>}
        <div className="sc-actions">
          <Action disabled={write.pending || locked || checking || !value.eligible(selectedDoc)} onClick={()=>consent(true)}>{drill?'Allow this synthetic rehearsal':a('accept')}</Action>
          <Action disabled={write.pending || locked} onClick={()=>localMode({selected:'',allowRecent:false})}>{a(autoAvailable?'autoDecline':'decline')}</Action>
        </div>
      </>}
      {status.followUp && status.consent.current && status.consent.recent && <label title={a('consentRecent')}>
        <input type="checkbox" checked={includeRecent} disabled={locked}
          onChange={event=>choose({includeRecent:event.target.checked})}/> {a('recentThis')}
      </label>}
    </>}
  </section>
}

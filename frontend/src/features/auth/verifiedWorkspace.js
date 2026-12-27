import {gradePathAllowed, gradesEnabled} from '../grades/gradeRoutes.js'
import { authState, safeOrigin } from './config.js'
import { phase2AxForgePreview, phase2GroqPreview } from '../../app/v2Routes.js'
import { publicAxForgeEnabled } from '../../app/v2Routes.js'
import { publicAxForgePrivacyEnabled } from '../../app/v2Routes.js'
import { autoTurnsEnabled, geminiMainEnabled, geminiPrivacyEnabled } from '../../app/v2Routes.js'
import { requestWorkspaceApi, verifySession } from './workspaceApi.js'
import { parseGeminiNotice } from '../chat/geminiNotice.js'

const uuidSegment = '[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}'
const uuidPattern = new RegExp('^' + uuidSegment + '$')
const assistantMessagePath = '/threads/' + uuidSegment + '/assistant/messages'
const assistantMessagePattern = new RegExp('^' + assistantMessagePath + '$')
const assistantLocalAnswerPath = '/threads/' + uuidSegment + '/assistant/local-answer'
const documentSyllabusPath = '/documents/' + uuidSegment + '/syllabus'
const documentSyllabusPattern = new RegExp('^' + documentSyllabusPath + '$')
const documentPartialSourcePath = '/documents/' + uuidSegment + '/partial-source'
const documentPartialSourcePattern = new RegExp('^' + documentPartialSourcePath + '$')
const partialLookupPath = '/courses/' + uuidSegment + '/documents/' + uuidSegment + '/(?:partial-search|partial-citation)'
const partialLookupPattern = new RegExp('^' + partialLookupPath + '$')
const assistantLocalExcerptPath = '/threads/' + uuidSegment + '/assistant/local-excerpt'

const autoTurnPath = '/threads/' + uuidSegment + '/turns'
const autoTurnPattern = new RegExp('^' + autoTurnPath + '$')
const autoTurnStatusPattern = new RegExp('^' + autoTurnPath + '(?:/' + uuidSegment + ')?$')

export class WorkspaceApiError extends Error {
  constructor(code, { status, messageKey, requestId, retryAfterSeconds } = {}) {
    super('Workspace API request failed')
    this.name = 'WorkspaceApiError'
    this.code = code
    this.status = status
    this.messageKey = messageKey
    this.requestId = requestId
    this.retryAfterSeconds = retryAfterSeconds
  }
}

export function requireWorkspaceUuid(value) {
  if (typeof value !== 'string' || value.length !== 36 || !uuidPattern.test(value)) {
    throw new WorkspaceApiError('invalid-input')
  }
  return value
}

// Each feature constructs its path from these resources. IDs and pagination
// are validated by feature callers, and the transport owns the API prefix.
const routes = [
  ...(phase2GroqPreview ? [['/_ops/phase2/groq-canary',['GET','POST','DELETE']]] : []),
  ...(phase2AxForgePreview ? [['/_ops/phase2/axforge-canary',['GET','POST']]] : []),
  ['/session/consent', ['POST']],
  ['/chat/usage', ['GET']],
  ['/chat/privacy/groq', ['GET', 'POST']],
  ...(publicAxForgePrivacyEnabled ? [['/threads/' + uuidSegment + '/assistant/public-material/privacy', ['GET','POST']]] : []),
  ...(publicAxForgeEnabled ? [
    ['/threads/' + uuidSegment + '/assistant/public-material', ['GET','POST']],
    ['/threads/' + uuidSegment + '/assistant/public-material/consent', ['POST']],
  ] : []),
  ['/assistant/status', ['GET']],
  ['/assistant/consent', ['POST']],
  ...(geminiPrivacyEnabled ? [['/assistant/gemini-consent',['GET','POST']]] : []),
  [assistantMessagePath, ['POST']],
  [assistantLocalAnswerPath, ['GET','POST']],
  [assistantLocalExcerptPath, ['POST']],
  ['/profile', ['PATCH']],
  ['/account', ['DELETE']],
  ['/admin/metrics', ['GET', 'POST']],
  ['/admin/metrics/export', ['GET']],
  ['/admin/metrics/accounts', ['GET']],
  ['/admin/metrics/accounts/export', ['GET']],
  ['/courses', ['GET', 'POST']],
  ['/courses/' + uuidSegment, ['GET', 'PATCH', 'DELETE']],
  ['/courses/' + uuidSegment + '/(documents|candidates)', ['GET']],
  ['/courses/' + uuidSegment + '/(deadlines|uploads)', ['POST']],
  ['/courses/' + uuidSegment + '/threads', ['GET', 'POST']],
  ['/courses/' + uuidSegment + '/chat/groq-questions', ['GET']],
  ['/threads/' + uuidSegment + '/chat/groq-local-excerpt', ['GET']],
  // The backend requires current signed R2 cohort/source authority; the
  // browser cannot enable it. Keep the transport's method/path exact.
  ['/courses/' + uuidSegment + '/chat/groq-public-help', ['POST']],
  ['/deadlines', ['GET']],
  ['/deadlines/' + uuidSegment, ['PATCH', 'DELETE']],
  ['/documents/' + uuidSegment, ['DELETE']],
  [documentSyllabusPath, ['PATCH']],
  ['/documents/' + uuidSegment + '/source', ['GET']],
  [documentPartialSourcePath, ['GET']],
  [partialLookupPath, ['POST']],
  ['/documents/' + uuidSegment + '/(finalize|retry)', ['POST']],
  ['/candidates/' + uuidSegment + '/(confirm|reject)', ['POST']],
  ['/threads/' + uuidSegment + '/messages', ['GET', 'POST']],
  ...(autoTurnsEnabled ? [[autoTurnPath,['GET','POST']],[autoTurnPath+'/'+uuidSegment,['GET']]] : []),
].map(([path, methods]) => [new RegExp('^' + path + '$'), methods])

function requireOwnedPath(method, path) {
  if (typeof path !== 'string' || /[^!-~]|#/.test(path)) {
    throw new WorkspaceApiError('invalid-input')
  }
  if (gradesEnabled && gradePathAllowed(method,path,uuidSegment)) return
  const [pathname] = path.split('?', 1)
  if (documentPartialSourcePattern.test(pathname) && pathname !== path &&
      !/^\?offset=(?:0|[1-9][0-9]?|[1-4][0-9]{2})$/.test(path.slice(pathname.length))) {
    throw new WorkspaceApiError('invalid-input')
  }
  if (pathname !== path && (partialLookupPattern.test(pathname) || pathname.startsWith('/assistant/') || pathname.endsWith('/assistant/messages') ||
      pathname.endsWith('/assistant/local-answer') || pathname.endsWith('/assistant/local-excerpt') ||
      pathname.includes('/assistant/public-material') || pathname==='/chat/privacy/groq' || pathname.startsWith('/_ops/phase2/') ||
      pathname.endsWith('/chat/groq-questions') || pathname.endsWith('/chat/groq-public-help') || pathname.endsWith('/chat/groq-local-excerpt') || autoTurnStatusPattern.test(pathname) || documentSyllabusPattern.test(pathname))) {
    throw new WorkspaceApiError('invalid-input')
  }
  if (!routes.some(([route, methods]) => methods.includes(method) && route.test(pathname))) {
    throw new WorkspaceApiError('invalid-input')
  }
}

async function readEnvelope(response, signal, onMalformed) {
  const payload = await response.json().catch(error => {
    // A failed response-body transport is not a known malformed JSON reply.
    // Preserve the existing behavior for other workspace endpoints.
    if (onMalformed && (response.ok||response.status===503) && error?.name!=='SyntaxError') throw error
    return null
  })
  signal?.throwIfAborted()
  const requestId = typeof payload?.request_id === 'string' && payload.request_id ? payload.request_id : undefined
  if (!response.ok) {
    if(response.status===503)onMalformed?.(payload)
    const error = payload?.error
    const code = typeof error?.code === 'string' && error.code ? error.code : 'http'
    throw new WorkspaceApiError(code, {
      status: response.status,
      requestId,
      messageKey: typeof error?.message_key === 'string' ? error.message_key : undefined,
      retryAfterSeconds: Number.isInteger(error?.retry_after_seconds) && error.retry_after_seconds >= 0
        ? error.retry_after_seconds : undefined,
    })
  }
  if (!requestId || !Object.hasOwn(payload, 'data')) {
    onMalformed?.(payload)
    throw new WorkspaceApiError('protocol', { status: response.status })
  }
  return payload
}

/** Verify the session and bind code-owned V2 requests to that verification lifetime. */
export async function openWorkspaceSession(config, session, { signal: lifetime, onAccessDenied } = {}) {
  const apiOrigin = config?.apiOrigin
  if (apiOrigin !== '' && (typeof apiOrigin !== 'string' || safeOrigin(apiOrigin) !== apiOrigin)) {
    throw new WorkspaceApiError('invalid-config')
  }
  const accessToken = session?.access_token
  lifetime?.throwIfAborted()
  const eligibility = await verifySession({ apiOrigin }, { access_token: accessToken }, lifetime)
  lifetime?.throwIfAborted()
  if (eligibility.state === authState.adultPending) {
    // This is the only pre-admission capability. No general private API client
    // or token is handed to the pending UI. Both affirmations must be explicit.
    return {...eligibility, async acceptAdultAttestation(adult, terms) {
      if (adult !== true || terms !== true) throw new WorkspaceApiError('invalid-input')
      const signal = AbortSignal.any([lifetime, AbortSignal.timeout(15000)].filter(Boolean))
      signal.throwIfAborted()
      const response = await requestWorkspaceApi(apiOrigin, '/session/adult-attestation', {
        method:'POST', accessToken, signal,
        body:{notice_version:eligibility.adultNoticeVersion, attested_adult:true, terms_accepted:true},
      })
      const payload = await response.json().catch(()=>null)
      signal.throwIfAborted()
      if (!response.ok || payload?.data?.accepted !== true) throw new WorkspaceApiError('protocol',{status:response.status})
    }, async adultPrivacyAction(action,confirm) {
      if (!['withdraw','request_delete','request_data'].includes(action) || confirm!==true) throw new WorkspaceApiError('invalid-input')
      const signal=AbortSignal.any([lifetime,AbortSignal.timeout(15000)].filter(Boolean))
      signal.throwIfAborted()
      const response=await requestWorkspaceApi(apiOrigin,'/session/adult-privacy',{
        method:'POST',accessToken,signal,body:{action,confirm:true}})
      const payload=await response.json().catch(()=>null)
      signal.throwIfAborted()
      const data=payload?.data
      if (!response.ok || (action==='withdraw' ? data?.status!=='withdrawn' :
          data?.status!=='pending' || typeof data.receipt_id!=='string' || !uuidPattern.test(data.receipt_id))) {
        throw new WorkspaceApiError('protocol',{status:response.status})
      }
      return data
    }}
  }
  if (eligibility.state !== authState.verified) return eligibility

  // Only an operation-bound, freshly validated consent read may attest a
  // nonlocal Auto request. Revisions/epochs fence concurrent reads/writes;
  // they never retain a usable positive recipient grant or proof.
  const geminiPath='/assistant/gemini-consent'
  let geminiMutation=0,geminiRead=0,geminiWrites=0,geminiRevision=-1,geminiVote=null,geminiReady=false,geminiWithdrawalUnconfirmed=false
  let geminiMutationUnconfirmed=false
  const attemptedAutoParents=new Set()
  const readCurrent=ticket=>ticket && ticket.mutation===geminiMutation && ticket.read===geminiRead && !geminiWrites
  // Prior state can only restrict the local fallback. It is never sufficient
  // to permit an externally eligible Auto request or produce a region proof.
  const stableFallback=ticket=>readCurrent(ticket)&&ticket.revision>=0&&ticket.accepted&&ticket.ready&&
    ticket.revision===geminiRevision&&geminiVote===true&&geminiReady&&!ticket.withdrawal&&!geminiWithdrawalUnconfirmed&&
    !ticket.unconfirmed&&!geminiMutationUnconfirmed
  const consentDriftCode=code=>['gemini_notice_stale','consent_version_changed','assistant_consent_required','provider_privacy_revoked','denied'].includes(code)
  const observedDrift=data=>consentDriftCode(data?.code)||data?.accepted===false||data?.ready===false||
    typeof data?.notice==='string'&&data.notice!=='workspace-gemini-free-v1'||
    Number.isSafeInteger(data?.revision)&&data.revision>=0&&data.revision!==geminiRevision
  const rejectMalformedDrift=(data,ticket)=>{
    if(readCurrent(ticket)&&observedDrift(data)){
      geminiReady=false
      throw new WorkspaceApiError('gemini_notice_stale')
    }
  }
  const validNotice=(data,ticket,status)=>{
    if(ticket.write ? ticket.mutation!==geminiMutation : !readCurrent(ticket)||ticket.pending)
      throw new WorkspaceApiError('gemini_notice_stale')
    let next
    try{next=parseGeminiNotice(data)}catch{
      if(!ticket.write)rejectMalformedDrift(data,ticket)
      throw new WorkspaceApiError('gemini_notice_unavailable',{status})
    }
    if(next.revision<geminiRevision || next.revision===geminiRevision && next.accepted!==geminiVote){
      if(!ticket.write)geminiReady=false
      throw new WorkspaceApiError('gemini_notice_stale')
    }
    geminiRevision=next.revision;geminiVote=next.accepted;geminiReady=next.ready
    if(!ticket.write||geminiWrites===1)geminiMutationUnconfirmed=false
    if(!next.accepted||ticket.write&&ticket.affirmative)geminiWithdrawalUnconfirmed=false
    return next
  }
  async function freshGemini(signal){
    const ticket={mutation:geminiMutation,read:geminiRead+1,revision:geminiRevision,accepted:geminiVote===true,
      ready:geminiReady,withdrawal:geminiWithdrawalUnconfirmed,unconfirmed:geminiMutationUnconfirmed}
    if (geminiWrites) return {}
    try{
      const {data}=await call('GET',geminiPath,{signal:AbortSignal.any([signal,AbortSignal.timeout(2500)])})
      const notice=parseGeminiNotice(data)
      return readCurrent(ticket)&&notice.ready&&notice.accepted&&!geminiWithdrawalUnconfirmed?{current:ticket}:{}
    }catch(error){
      // An authoritative access denial is not an optional recipient outage.
      if([401,403].includes(error?.status))throw error
      // Only an actual response (503, or malformed successful JSON/DTO)
      // can permit this narrow local-only first POST. A network error,
      // abort, stale ticket, changed/negative notice or uncertain write
      // never turns an abandoned intent into another request.
      const unavailable=error?.status===503&&!consentDriftCode(error.code)
      const malformed=error?.status>=200&&error.status<300&&['protocol','gemini_notice_unavailable'].includes(error.code)
      return (unavailable||malformed)&&stableFallback(ticket)?{fallback:ticket}:{}
    }
  }
  async function call(method, path, { body, idempotencyKey, signal, raw, beforeDispatch, beforePreflight, geminiRequired=false } = {}) {
    // Keep the original browser budget for idempotent writes. Document
    // recognition is asynchronous and polled via read-only requests.
    const longWrite = method === 'POST' && (/\/(?:messages|finalize|retry)$/.test(path) ||
      (phase2GroqPreview && path==='/_ops/phase2/groq-canary') ||
      (phase2AxForgePreview && path==='/_ops/phase2/axforge-canary'))
    const publicWrite = publicAxForgeEnabled && method === 'POST' && path.endsWith('/assistant/public-material')
    // Production alone has an opt-in server-side long read for the sole
    // canonical Cloudflare lane. Give its 55s budget room to return.
    const canonicalAssistantWrite = method === 'POST' && assistantMessagePattern.test(path) &&
      globalThis.location?.origin === 'https://smartcampus.live'
    const autoWrite = autoTurnsEnabled && method==='POST' && autoTurnPattern.test(path)
    const budget = canonicalAssistantWrite || autoWrite ? 70000 : publicWrite ? 67000 : longWrite ? 35000 : 15000
    const requestSignal = AbortSignal.any([lifetime, signal, AbortSignal.timeout(budget)].filter(Boolean))
    requestSignal.throwIfAborted()
    requireOwnedPath(method, path)
    const checkingSend = method === 'GET' && path.startsWith('/threads/') && idempotencyKey !== undefined
    const key = method !== 'GET' || checkingSend ? requireWorkspaceUuid(idempotencyKey) : undefined
    if (beforeDispatch!==undefined && (typeof beforeDispatch!=='function' || method!=='POST' || !(autoWrite || assistantMessagePattern.test(path) || /^\/threads\/[^/]+\/messages$/.test(path))))
      throw new WorkspaceApiError('invalid-input')
    if ((beforePreflight!==undefined && (typeof beforePreflight!=='function'||!autoWrite)) || typeof geminiRequired!=='boolean' ||
        geminiRequired && (!autoWrite || body?.local_only===true || body?.include_recent_context===true))
      throw new WorkspaceApiError('invalid-input')
    let ticket
    if(path===geminiPath){
      if(method==='POST'){
        if(body?.accepted===false)geminiWithdrawalUnconfirmed=true
        geminiMutationUnconfirmed=true
        geminiWrites++;geminiMutation++;geminiRead++;ticket={write:true,mutation:geminiMutation,affirmative:body?.accepted===true}
      }
      else ticket={write:false,mutation:geminiMutation,read:++geminiRead,pending:geminiWrites>0}
    }
    try {
    let response, regionProof, fallbackTicket, wireBody=body, geminiLocalFallback=false
    if (geminiMainEnabled && autoWrite && body?.local_only!==true && body?.include_recent_context!==true &&
        globalThis.location?.origin==='https://smartcampus.live') {
      beforePreflight?.()
      const {current,fallback}=await freshGemini(requestSignal)
      fallbackTicket=fallback
      requestSignal.throwIfAborted();beforePreflight?.()
      if(readCurrent(current)) {
        let classifiedFailure=false
        const proofSignal=AbortSignal.any([requestSignal,AbortSignal.timeout(1500)])
        try {
          const proofResponse=await fetch('/api/gemini-region',{
            method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+accessToken},
            body:JSON.stringify({thread:path.split('/')[2].toLowerCase(),parent:key.toLowerCase()}),
            cache:'no-store',credentials:'same-origin',redirect:'error',referrerPolicy:'no-referrer',
            signal:proofSignal,
          })
          if(geminiRequired&&[401,403].includes(proofResponse.status))
            throw new WorkspaceApiError('denied',{status:proofResponse.status})
          if (proofResponse.ok) {
            try{
              const data=await proofResponse.json()
              rejectMalformedDrift(data,current)
              rejectMalformedDrift(data?.data,current)
              rejectMalformedDrift(data?.error,current)
              if (typeof data?.proof==='string' && data.proof.length<=2500 && /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{43}$/.test(data.proof))
                regionProof=data.proof
              else classifiedFailure=true
            }catch(error){if(error?.name==='SyntaxError')classifiedFailure=true}
          }else if(geminiRequired&&proofResponse.status===503){
            // 503 itself is a definite response, not proof of unchanged
            // consent. A contradictory body or interrupted body read holds.
            try{
              const data=await proofResponse.json()
              rejectMalformedDrift(data,current)
              rejectMalformedDrift(data?.data,current)
              rejectMalformedDrift(data?.error,current)
              classifiedFailure=true
            }catch(error){if(error?.name==='SyntaxError')classifiedFailure=true}
          }
        }catch(error){if(geminiRequired&&[401,403].includes(error?.status))throw error}
        requestSignal.throwIfAborted();beforePreflight?.()
        if(!readCurrent(current))regionProof=undefined
        if(classifiedFailure&&!proofSignal.aborted&&stableFallback(current))fallbackTicket=current
      }
    }
    // The only permitted transformation is the FIRST actual Auto POST
    // after a positively classified Gemini-only prewire outage. The exact
    // question, locale, optional source, thread and parent key stay fixed.
    // Never infer a local retry from a backend/unknown question POST result.
    const autoParent=autoWrite?path.toLowerCase()+':'+key.toLowerCase():null
    if(geminiRequired&&!regionProof){
      if(attemptedAutoParents.has(autoParent)||!stableFallback(fallbackTicket)||typeof beforePreflight!=='function'||typeof beforeDispatch!=='function')
        throw new WorkspaceApiError('gemini_preflight_unavailable')
      wireBody={...body,local_only:true,include_recent_context:false}
      geminiLocalFallback=true
    }
    // Question sends may have awaited region proof. A scoped, synchronous
    // veto here is definitely pre-wire; after this boundary normal same-key
    // receipt/recovery applies. This callback is code-owned and never sent.
    requestSignal.throwIfAborted()
    if(geminiLocalFallback)beforeDispatch({geminiLocalFallback:true})
    else beforeDispatch?.()
    // Attempted keys are lifetime-only, never stored with question/source
    // contents. An uncertain prior wire cannot be converted on a later call.
    if(autoParent)attemptedAutoParents.add(autoParent)
    try {
      response = await requestWorkspaceApi(apiOrigin, path, {
        method, accessToken, body:wireBody, signal: requestSignal, idempotencyKey: key, regionProof,
      })
    } catch {
      requestSignal.throwIfAborted()
      throw new WorkspaceApiError('network')
    }
    requestSignal.throwIfAborted()
    if ([401, 403].includes(response.status)) {
      const reason = await response.clone().json().catch(() => null)
      // A fresh-deletion preflight failure requests reauthentication, not
      // a global workspace access denial. Other authorization errors retain
      // the existing fail-closed access lifetime.
      if (!(method==='DELETE' && path==='/account' && response.status===403 &&
          reason?.error?.code==='reauthentication_required')) onAccessDenied?.(reason?.error?.code)
    }
    if (raw && response.ok && ['/admin/metrics/export','/admin/metrics/accounts/export'].includes(path.split('?')[0])) return response
    if (method==='DELETE' && path==='/account' && response.ok && response.status!==202)
      throw new WorkspaceApiError('protocol',{status:response.status})
    const envelope=await readEnvelope(response, requestSignal,ticket&&!ticket.write?payload=>{
      rejectMalformedDrift(payload,ticket)
      rejectMalformedDrift(payload?.data,ticket)
      rejectMalformedDrift(payload?.error,ticket)
    }:undefined)
    if(ticket){
      // A syntactically valid positive DTO does not erase explicit drift
      // on a contradictory response envelope.
      if(!ticket.write){
        rejectMalformedDrift(envelope,ticket)
        rejectMalformedDrift(envelope.error,ticket)
      }
      validNotice(envelope.data,ticket,response.status)
      // Local restrictive hint only; never modify the backend notice DTO.
      if(geminiWithdrawalUnconfirmed)return {...envelope,geminiWithdrawalUnconfirmed:true}
    }
    return envelope
    }finally{if(ticket?.write)geminiWrites--}
  }
  return { ...eligibility, call }
}

/** Open the code-owned V2 JSON transport for one verified session. */
export async function openWorkspaceTransport(config, session, options) {
  const eligibility = await openWorkspaceSession(config, session, options)
  if (eligibility.state !== authState.verified) {
    throw new WorkspaceApiError(eligibility.state === authState.unavailable ? 'unavailable' : 'denied')
  }
  return eligibility.call
}

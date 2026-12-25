import {assistantLabel} from './assistantCopy.js'
const uuidPattern = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const locales = new Set(['en', 'ru', 'kk'])
const publicGroqHelp = new Map([
  ['withdraw-groq-consent','How do I withdraw Groq consent?'],
])
export const publicAxNotice = 'axforge-public-eea-pair-overnight-ram-v2'
export const publicAxNoticeSha = '1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94'
export const publicAxIntents = Object.freeze(['summary','objective','assessment','submission','deliverable'])
// Closed, project-authored FAQ topics. Values are UI copy only; the only
// approved wire selector is the above enum and the exact selected public doc.
export const publicAxQuestions = Object.freeze({
  en:Object.freeze({summary:'What does this syllabus cover?',objective:'What are the course objectives?',
    assessment:'What grading rules are published?',submission:'What are the submission deadlines?',deliverable:'What is the final deliverable?'}),
  ru:Object.freeze({summary:'Что входит в этот курс?',objective:'Каковы цели курса?',
    assessment:'Какие правила оценивания опубликованы?',submission:'Каковы сроки сдачи?',deliverable:'Какова итоговая работа?'}),
  kk:Object.freeze({summary:'Бұл курста не қамтылады?',objective:'Курстың мақсаттары қандай?',
    assessment:'Қандай бағалау ережелері жарияланған?',submission:'Тапсыру мерзімдері қандай?',deliverable:'Қорытынды жұмыс қандай?'}),
})
const publicAxModel = 'qwen3.8-27b-nvfp4'
const publicPath = thread => '/threads/' + requireUuid(thread) + '/assistant/public-material'
const sha = value => typeof value==='string' && /^[0-9a-f]{64}$/.test(value)

export class ChatApiError extends Error {
  constructor() {
    super('Invalid chat API input')
    this.name = 'ChatApiError'
    this.code = 'invalid-input'
  }
}

function requireUuid(value) {
  if (typeof value !== 'string' || value.length !== 36 || !uuidPattern.test(value)) throw new ChatApiError()
  return value.toLowerCase()
}

export function threadRow(row, courseId) {
  const id = requireUuid(row?.id)
  if (id === courseId || requireUuid(row.course_id) !== courseId) throw new ChatApiError()
  const title = typeof row.title === 'string' ? row.title.trim() : ''
  const preview = typeof row.preview === 'string' ? row.preview : ''
  const rank = Number.isSafeInteger(row.activity_rank) ? row.activity_rank : Infinity
  return { id, title, preview, rank }
}

export function sourceRow(row) {
  if (typeof row?.quote !== 'string' || !row.quote.trim() ||
      typeof row.page_or_section !== 'string' || !row.page_or_section.trim()) throw new ChatApiError()
  return {
    document_id: requireUuid(row.document_id), chunk_id: requireUuid(row.chunk_id),
    page_or_section: row.page_or_section, quote: row.quote,
  }
}

export const ordinaryGroqHelpQuestion = 'How do I withdraw Groq consent?'
const ordinaryGroqHelpQuote = 'To withdraw Groq consent, open Groq privacy in ordinary course chat and choose Withdraw Groq consent.'
export function ordinaryGroqProvisionalRow(row) {
  if (!row || row.status !== 'ordinary_groq_provisional_excerpt' || row.locale !== 'en' ||
      row.saved !== false || typeof row.delivery_unconfirmed !== 'boolean' ||
      Object.keys(row).sort().join(',') !== 'citations,delivery_unconfirmed,locale,saved,status,text' ||
      row.text !== 'Temporary local excerpt. This is not a saved answer.' ||
      !Array.isArray(row.citations) || row.citations.length !== 1 ||
      row.citations[0]?.quote !== ordinaryGroqHelpQuote || row.citations[0]?.page_or_section !== 'paragraph:1')
    throw new ChatApiError()
  return {...row,citations:[sourceRow(row.citations[0])]}
}

export function messageRow(row) {
  const id = requireUuid(row?.id)
  if (typeof row.text !== 'string' || !row.text.trim()) throw new ChatApiError()
  if (row.role === 'user') return { id, role: row.role, text: row.text }
  if (row.role !== 'assistant' || !locales.has(row.locale) || !Array.isArray(row.citations) ||
      !((row.kind === 'grounded' && row.citations.length && row.citations.length <= 32) ||
        (['insufficient', 'processing', 'failed'].includes(row.kind) && row.citations.length === 0))) throw new ChatApiError()
  const assistant = assistantHistoryMetadata(row)
  return { id, role: row.role, text: row.text, locale: row.locale, citations: row.citations.map(sourceRow),
    ...(assistant ? {assistant} : {}) }
}


const assistantProviders = Object.freeze({
  axforge: new Set(['qwen3.8-27b','qwen3.8-27b-nvfp4']),
  openrouter: new Set(['z-ai/glm-5.3:free', 'nvidia/nemotron-3.5-super-vl:free']),
  gemini: new Set(['gemini-3.1-flash-lite']),
  cloudflare: new Set(['@cf/zai-org/glm-4.7-flash']),
  groq: new Set(['openai/gpt-oss-120b']),
})
const assistantProviderOrder = ['openrouter', 'gemini', 'cloudflare', 'groq']
const notice = value => typeof value === 'string' && /^[0-9A-Za-z._-]{1,64}$/.test(value)
const textValue = (value, max) => typeof value === 'string' && value.trim() && [...value].length <= max

const sourcedAssistantOutcomes = new Set(['grounded','partial','conflict'])
const unsourcedAssistantOutcomes = new Set(['missing','clarify','social'])
const draftWarnings = new Map([...locales].map(locale => [locale, assistantLabel(locale,'draftWarning')+'\n']))

function assistantHistoryMetadata(value) {
  const {provider, model, outcome, kind} = value
  // Use the existing durable 'missing' wire value so both mixed-version
  // readers and the previous backend can read/replay saved messages.
  // A text prefix by itself must never manufacture AI provider metadata.
  if (outcome === 'unverified') throw new ChatApiError()
  const warning = draftWarnings.get(value.locale)
  if ([...draftWarnings.values()].some(prefix => value.text.startsWith(prefix))) {
    if (!(value.text.startsWith(warning) && value.text.slice(warning.length).trim()) ||
        kind !== 'insufficient' || value.citations.length !== 0) throw new ChatApiError()
    if (provider == null && model == null && outcome == null) return null
    if (provider !== 'cloudflare' || !assistantProviders.cloudflare.has(model) || outcome !== 'missing')
      throw new ChatApiError()
    return {provider, model, outcome:'unverified'}
  }
  const outcomes = kind === 'grounded' ? sourcedAssistantOutcomes :
    kind === 'insufficient' ? unsourcedAssistantOutcomes : null
  return typeof provider === 'string' && Object.hasOwn(assistantProviders, provider) &&
      assistantProviders[provider].has(model) && outcomes?.has(outcome) ? {provider, model, outcome} : null
}

const drillModes = ['rate','unavailable','opaque']
const drillQuestion = 'What is the final exam weight?'
function qaDrill(data, consent) {
  if (data.qa_no_transport !== undefined && data.qa_no_transport !== true) throw new ChatApiError()
  const plan = data.qa_recovery
  if (plan == null) return null
  if (data.qa_no_transport !== true || !consent.current || consent.recent || consent.tasks ||
      plan.question !== drillQuestion || !plan.operations || Array.isArray(plan.operations) ||
      typeof plan.operations !== 'object') throw new ChatApiError()
  const entries = Object.entries(plan.operations)
  if (entries.some(([key])=>!drillModes.includes(key)) ||
      new Set(entries.map(([,value])=>requireUuid(value))).size !== entries.length) throw new ChatApiError()
  return {course:requireUuid(plan.course_id),thread:requireUuid(plan.thread_id),
    document:requireUuid(plan.document_id),question:plan.question,operations:Object.fromEntries(entries)}
}

// Additive presentation contract. Unknown or malformed v1 data never
// replaces the existing hard admission checks, or claims a fresh budget.
function assistantBudgetRow(raw,data,consent,recipients) {
  if (raw===undefined) return undefined // mixed-version legacy request meter
  if (raw?.version!==1 || raw.provider!=='cloudflare' || raw.resource!=='neurons' ||
      !['available','limited','unavailable'].includes(raw.state) ||
      typeof raw.shared_burst_available!=='boolean' ||
      typeof raw.resets_at!=='string' || !/(?:Z|[+]00:00)$/.test(raw.resets_at)) return null
  const time=Date.parse(raw.resets_at)
  const untilReset=time-Date.parse(data.server_time)
  if (!Number.isFinite(untilReset) || untilReset<=0 || untilReset>86400000 ||
      new Date(time).toISOString().slice(11)!=='00:00:00.000Z') return null
  const {remaining_percent:percent, entitlement_units:entitlement,accounted_units:accounted,
    held_units:held,shared_burst_available:burst}=raw
  const fields=[percent,entitlement,accounted,held]
  if (raw.state==='unavailable') {
    if (fields.some(value=>value!==null) || burst) return null
  } else if (fields.some(value=>!Number.isSafeInteger(value) || value<0) || percent>100) return null
  if (raw.state==='unavailable' || !data.available || !consent.current ||
      !recipients.some(item=>item.provider==='cloudflare')) {
    return {state:'unavailable',resetsAt:raw.resets_at}
  }
  return {state:raw.state,remainingPercent:percent,entitlement,accounted,held,burst,resetsAt:raw.resets_at}
}

export function assistantStatusRow(data) {
  const resetIn = Date.parse(data?.resets_at) - Date.parse(data?.server_time)
  if (typeof data?.available !== 'boolean' || (data.notice_version !== null && !notice(data.notice_version)) ||
      (data.available && !notice(data.notice_version)) ||
      (data.follow_up_references !== undefined && typeof data.follow_up_references !== 'boolean') ||
      (data.used !== null && (!Number.isSafeInteger(data.used) || data.used < 0)) ||
      (data.available && data.used === null) || data.daily_limit !== 15 ||
      !Number.isFinite(resetIn) || resetIn <= 0 || resetIn > 86400000 ||
      !Array.isArray(data.recipients) || data.recipients.length > assistantProviderOrder.length) {
    throw new ChatApiError()
  }
  const inConsent = data.consent ?? {accepted:false}
  if (!inConsent || typeof inConsent.accepted !== 'boolean' ||
      (inConsent.accepted && !notice(inConsent.notice_version)) ||
      [inConsent.has_unrevoked,inConsent.include_recent_context,inConsent.include_tasks].some(value =>
        value !== undefined && typeof value !== 'boolean')) throw new ChatApiError()
  const consent = {
    accepted: inConsent.accepted,
    hasUnrevoked: inConsent.has_unrevoked === true || inConsent.accepted,
    current: inConsent.accepted && inConsent.notice_version === data.notice_version,
    recent: inConsent.include_recent_context === true,
    tasks: inConsent.include_tasks === true,
  }
  let previous = -1
  const recipients = data.recipients.map(item => {
    const {provider, operator, model, privacy_summary:handling} = item ?? {}
    const index = assistantProviderOrder.indexOf(provider)
    if (index <= previous || !textValue(operator,120) ||
        !assistantProviders[provider].has(model) || !textValue(handling,1500)) throw new ChatApiError()
    previous = index
    return {provider, operator, model, handling}
  })
  const budget=assistantBudgetRow(data.budget,data,consent,recipients)
  return {
    available: data.available && recipients.length > 0,
    followUp: data.follow_up_references === true,
    noticeVersion: data.notice_version ?? inConsent.notice_version ?? null,
    consent, recipients, used:data.used, limit:data.daily_limit,
    resetsAt:data.resets_at, serverTime:data.server_time,
    ...(budget===undefined ? {} : {budget}),
    ...(data.qa_no_transport === undefined && data.qa_recovery === undefined ? {} : {
      qaOnly:data.qa_no_transport === true, qaRecovery:qaDrill(data,consent),
    }),
  }
}

export function assistantDocumentRow(row) {
  if (!textValue(row?.title,300) || (row.is_syllabus!==undefined && typeof row.is_syllabus!=='boolean') ||
      !Number.isSafeInteger(row.version) || row.version < 1 ||
      !['reserved','processing','ready','failed','uploading','uploaded'].includes(row.status)) throw new ChatApiError()
  return {id:requireUuid(row.id),title:row.title,status:row.status,version:row.version,syllabus:row.is_syllabus!==false}
}

const assistantErrors = {
  assistant_disabled:'unavailable', assistant_unavailable:'unavailable',
  assistant_consent_required:'needConsent', text_incomplete:'unverifiedSource',
  assistant_text_incomplete:'unverifiedSource', processing:'processing', assistant_processing:'processing',
  assistant_low_quality:'incomplete', document_changed:'changed', assistant_document_changed:'changed',
  consent_version_changed:'needConsent', assistant_notice_changed:'needConsent',
  assistant_follow_up_changed:'followUpChanged',
  context_too_large:'oversize', assistant_context_too_large:'oversize',
  assistant_rate_limit:'quickLimit', assistant_daily_limit:'dailyLimit',
  assistant_personal_budget_limit:'personalBudgetLimit',
  assistant_busy:'busy', assistant_delivery_uncertain:'uncertain', assistant_operation_closed:'closed',
  assistant_budget_limit:'globalLimit', assistant_provider_limit:'globalLimit',
  assistant_provider_minute_limit:'providerMinuteLimit', assistant_provider_daily_limit:'providerDailyLimit',
  assistant_validation_failed:'unverified', assistant_invalid_output:'unverified', idempotency_conflict:'changed', operation_conflict:'changed',
  assistant_content_blocked:'blocked', invalid_input:'invalid', 'invalid-input':'invalid',
}
const assistantPending = new Set(['assistant_pending','send_pending','assistant_timeout','protocol'])
export function assistantFailure(error) {
  if (assistantPending.has(error?.code) || !error?.status && error?.code !== 'invalid-input' ||
      error?.status === 408 || error?.status === 504 ||
      (error?.status >= 500 && !Object.hasOwn(assistantErrors,error?.code))) {
    return {key:'pending',retry:true}
  }
  const key = Object.hasOwn(assistantErrors,error?.code) ? assistantErrors[error.code] :
    error?.status === 404 ? 'changed' : error?.status === 422 ? 'invalid' : error?.status === 429 ? 'globalLimit' : 'unavailable'
  return {key,retry:false}
}

const turnStates = new Set(['generating','completed','needs_input','rejected','uncertain'])
const turnActions = new Set(['check_status','choose_source','wait_source','upload_original','grant_consent','local_only','new_question'])
const cleanTurnQuestion = value => textValue(value,600) &&
  ![...value].some(char=>/[\p{Cc}\p{Cs}\u202a-\u202e\u2066-\u2069]/u.test(char) && !['\n','\t'].includes(char))
const turnPath = threadId => '/threads/' + requireUuid(threadId) + '/turns'

export function autoTurnRow(data) {
  if (!turnStates.has(data?.state) || !['local','external','none'].includes(data.route) ||
      !locales.has(data.locale) || !['local_zero','external_metered','unknown','none'].includes(data.budget) ||
      (data.error_code!==null && (typeof data.error_code!=='string' || !/^[a-z][a-z0-9_]{0,63}$/.test(data.error_code))) ||
      (data.next_action!==null && !turnActions.has(data.next_action))) throw new ChatApiError()
  const id=requireUuid(data.turn_id)
  const documentId=data.document_id===null?null:requireUuid(data.document_id)
  const userId=data.user_message_id===null?null:requireUuid(data.user_message_id)
  const assistantId=data.assistant_message_id===null?null:requireUuid(data.assistant_message_id)
  if (data.state==='completed') {
    const plain=data.error_code===null && data.next_action===null
    const legacyAdvice=data.route==='local' && data.budget==='local_zero' &&
      data.error_code==='text_incomplete' && data.next_action==='upload_original'
    const accounted= data.budget==='external_metered' && ['local','external'].includes(data.route) ||
      data.route==='local' && data.budget==='local_zero'
    if (!accounted || data.question!==null || !userId || !assistantId || userId===assistantId ||
        (!plain && !legacyAdvice)) throw new ChatApiError()
  } else {
    // An originally completed eligible pair can later be removed. The
    // server sends an exact redacted terminal, never the surviving side.
    const redacted=data.state==='rejected' && data.route==='none' && data.error_code==='resource_missing' &&
      data.next_action==='new_question' && data.question===null &&
      ['local_zero','external_metered'].includes(data.budget)
    if ((!cleanTurnQuestion(data.question) && !redacted) || userId || assistantId) throw new ChatApiError()
  }
  return {id,state:data.state,route:data.route,errorCode:data.error_code,nextAction:data.next_action,
    question:data.question,locale:data.locale,documentId,userId,assistantId,budget:data.budget}
}

function pageQuery({ cursor, limit }) {
  const params = new URLSearchParams()
  if (cursor !== undefined && cursor !== null) {
    if (typeof cursor !== 'string' || !cursor) throw new ChatApiError()
    params.set('cursor', cursor)
  }
  if (limit !== undefined) {
    if (!Number.isInteger(limit) || limit < 1 || limit > 50) throw new ChatApiError()
    params.set('limit', String(limit))
  }
  return params.size ? '?' + params : ''
}

// The caller supplies a verified, session-scoped workspace transport.
export function geminiNotice(data) {
  if (!data || data.notice!=='workspace-gemini-free-v1' || typeof data.ready!=='boolean' ||
      typeof data.accepted!=='boolean' || !Number.isSafeInteger(data.revision) || data.revision<0 || !data.text || typeof data.text!=='object' ||
      Object.keys(data.text).sort().join(',')!=='en,kk,ru' ||
      !['en','ru','kk'].every(l=>typeof data.text[l]==='string' && data.text[l].trim().length>=80 && data.text[l].length<=1600))
    throw new ChatApiError()
  return {ready:data.ready,accepted:data.accepted,notice:data.notice,revision:data.revision,text:{...data.text}}
}

export function createChatClient(call) {
  if (typeof call !== 'function') throw new TypeError('A verified workspace call is required')
  return {
    async chatUsage({ signal } = {}) {
      const { data } = await call('GET', '/chat/usage', { signal })
      const resetIn = Date.parse(data?.resets_at) - Date.parse(data?.server_time)
      if (!Number.isInteger(data?.used) || data.used < 0 || !Number.isInteger(data.daily_limit) ||
          data.daily_limit < 1 || !Number.isFinite(resetIn) || resetIn <= 0 || resetIn > 86400000) {
        throw new ChatApiError()
      }
      return { used: data.used, limit: data.daily_limit, resetIn, resetsAt:data.resets_at, serverTime:data.server_time }
    },
    async listThreads(courseId, options = {}) {
      return call('GET', '/courses/' + requireUuid(courseId) + '/threads' + pageQuery(options), { signal: options.signal })
    },
    async createThread(courseId, { idempotencyKey, signal } = {}) {
      return call('POST', '/courses/' + requireUuid(courseId) + '/threads', {
        idempotencyKey: requireUuid(idempotencyKey), signal, body: {},
      })
    },
    async listMessages(threadId, options = {}) {
      return call('GET', '/threads/' + requireUuid(threadId) + '/messages' + pageQuery(options),
        {signal:options.signal, idempotencyKey:options.idempotencyKey})
    },
    async sendMessage(threadId, input, { idempotencyKey, signal, beforeDispatch } = {}) {
      const { question, locale = 'en', local_only = false, local_document_id } = input ?? {}
      if (typeof question !== 'string' || !question.trim() || [...question].length > 600 || !locales.has(locale) ||
          typeof local_only !== 'boolean' || (local_document_id!==undefined && !local_only)) {
        throw new ChatApiError()
      }
      const result=await call('POST', '/threads/' + requireUuid(threadId) + '/messages', {
        body: { question, locale, ...(local_only ? {local_only:true,...(local_document_id!==undefined ? {local_document_id:requireUuid(local_document_id)} : {})} : {}) }, idempotencyKey: requireUuid(idempotencyKey), signal,beforeDispatch,
      })
      if (result.data?.status==='ordinary_groq_provisional_excerpt') {
        if (local_only || locale!=='en' || question!==ordinaryGroqHelpQuestion) throw new ChatApiError()
        return {...result,data:ordinaryGroqProvisionalRow(result.data)}
      }
      return result
    },

    async geminiPrivacy({signal}={}) {
      const {data}=await call('GET','/assistant/gemini-consent',{signal})
      return geminiNotice(data)
    },
    async geminiConsent(accepted,{idempotencyKey,expectedRevision,signal}={}) {
      if (typeof accepted!=='boolean' || !Number.isSafeInteger(expectedRevision) || expectedRevision<0 ||
          expectedRevision>=Number.MAX_SAFE_INTEGER) throw new ChatApiError()
      const {data}=await call('POST','/assistant/gemini-consent',
        {body:{notice:'workspace-gemini-free-v1',accepted,expected_revision:expectedRevision},idempotencyKey:requireUuid(idempotencyKey),signal})
      return geminiNotice(data)
    },
    async listAutoTurns(threadId,{signal}={}) {
      const {data}=await call('GET',turnPath(threadId),{signal})
      if (typeof data?.enabled!=='boolean' || !Array.isArray(data.items) || data.items.length>10) throw new ChatApiError()
      const items=data.items.map(autoTurnRow)
      if (new Set(items.map(row=>row.id)).size!==items.length || items.some(row=>row.state==='completed' || row.question===null)) throw new ChatApiError()
      return {enabled:data.enabled,items}
    },
    async readAutoTurn(threadId,{turnId,idempotencyKey,signal}={}) {
      if ((turnId===undefined)===(idempotencyKey===undefined)) throw new ChatApiError()
      const suffix=turnId===undefined?'':'/'+requireUuid(turnId)
      const {data}=await call('GET',turnPath(threadId)+suffix,{
        signal,...(idempotencyKey===undefined?{}:{idempotencyKey:requireUuid(idempotencyKey)}),
      })
      const row=autoTurnRow(data)
      if (turnId!==undefined && row.id!==requireUuid(turnId)) throw new ChatApiError()
      return row
    },
    async sendAutoTurn(threadId,input,{idempotencyKey,signal,beforeDispatch}={}) {
      const {question,locale,document_id,local_only,include_recent_context}=input??{}
      if (!cleanTurnQuestion(question) || !locales.has(locale) ||
          [local_only,include_recent_context].some(value=>value!==undefined && typeof value!=='boolean') ||
          (local_only===true && include_recent_context===true)) throw new ChatApiError()
      const body={question:question.trim(),locale,
        ...(document_id===undefined?{}:{document_id:requireUuid(document_id)}),
        ...(local_only===undefined?{}:{local_only}),
        ...(include_recent_context===undefined?{}:{include_recent_context})}
      const {data}=await call('POST',turnPath(threadId),{body,idempotencyKey:requireUuid(idempotencyKey),signal,beforeDispatch})
      return autoTurnRow(data)
    },

    async ordinaryGroqLocalExcerpt(threadId,{idempotencyKey,signal}={}) {
      const {data}=await call('GET','/threads/'+requireUuid(threadId)+'/chat/groq-local-excerpt',
        {idempotencyKey:requireUuid(idempotencyKey),signal})
      return ordinaryGroqProvisionalRow(data)
    },
    async ordinaryGroqQuestions(courseId,{signal} = {}) {
      const {data} = await call('GET','/courses/'+requireUuid(courseId)+'/chat/groq-questions',{signal})
      if (data?.locale!=='en' || !Array.isArray(data.questions) || data.questions.length>publicGroqHelp.size)
        throw new ChatApiError()
      const seen = new Set()
      return data.questions.map(item => {
        if (!publicGroqHelp.has(item?.id) || seen.has(item.id) || item.question!==publicGroqHelp.get(item.id))
          throw new ChatApiError()
        seen.add(item.id)
        return {id:item.id,question:item.question}
      })
    },

    async installOrdinaryGroqPublicHelp(courseId,{idempotencyKey,signal} = {}) {
      const {data} = await call('POST','/courses/'+requireUuid(courseId)+'/chat/groq-public-help',{
        idempotencyKey:requireUuid(idempotencyKey),signal,body:{edition:'smartcampus-public-groq-help-v1'},
      })
      if (data?.attachment_recorded !== true) throw new ChatApiError()
    },

    async ordinaryGroqPrivacy({signal} = {}) {
      const {data} = await call('GET','/chat/privacy/groq',{signal})
      if (data?.configured === false) return {configured:false}
      if (data?.configured !== true || typeof data.accepted !== 'boolean' ||
          (data.available !== undefined && typeof data.available !== 'boolean') ||
          (data.withdrawable !== undefined && typeof data.withdrawable !== 'boolean') ||
          !['groq-personal-inference-short-v1','groq-professional-inference-public-help-v2'].includes(data.recipient) ||
          !notice(data.notice_version) ||
          (data.link_available !== undefined && typeof data.link_available !== 'boolean') ||
          (data.consent_revision!==undefined && (!Number.isSafeInteger(data.consent_revision) || data.consent_revision<0)) ||
          (data.recipient === 'groq-professional-inference-public-help-v2' &&
             (data.notice_version !== 'ordinary-groq-professional-public-help-v2' ||
              data.notice_sha256 !== '3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301')) ||
          (data.link_available === true && data.recipient !== 'groq-professional-inference-public-help-v2') ||
          typeof data.notice_sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(data.notice_sha256) ||
          [...locales].some(lang => typeof data.disclosure?.[lang] !== 'string' ||
            !data.disclosure[lang].trim() || data.disclosure[lang].length > 2000)) throw new ChatApiError()
      const available = data.available === true && data.recipient === 'groq-professional-inference-public-help-v2'
      const withdrawable = data.withdrawable === true ||
        (data.withdrawable === undefined && data.accepted === true)
      if (!available && !withdrawable && data.link_available !== true) return {configured:false}
      return {...data,available,withdrawable,accepted:available && withdrawable && data.accepted}
    },
    async ordinaryGroqConsent(input,{idempotencyKey,signal} = {}) {
      const {accepted,notice_version,notice_sha256,expected_revision} = input ?? {}
      if (typeof accepted !== 'boolean' || (expected_revision!==undefined && (!Number.isSafeInteger(expected_revision) || expected_revision<0 || expected_revision>=Number.MAX_SAFE_INTEGER)) || (accepted && (!notice(notice_version) ||
          typeof notice_sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(notice_sha256)))) throw new ChatApiError()
      return call('POST','/chat/privacy/groq',{idempotencyKey:requireUuid(idempotencyKey),signal,
        body:{accepted,...(accepted?{notice_version,notice_sha256}:{}),...(expected_revision!==undefined?{expected_revision}:{})}})
    },

    async publicAxPrivacyStatus(thread,{signal}={}) {
      const {data} = await call('GET',publicPath(thread)+'/privacy',{signal})
      if (!data || Object.keys(data).sort().join(',')!=='consent_revision,withdrawable' ||
          typeof data.withdrawable!=='boolean' || !Number.isSafeInteger(data.consent_revision) ||
          data.consent_revision<0) throw new ChatApiError()
      return data
    },
    async publicAxWithdraw(thread,expected_revision,{idempotencyKey,signal}={}) {
      if (!Number.isSafeInteger(expected_revision) || expected_revision<0) throw new ChatApiError()
      const {data}=await call('POST',publicPath(thread)+'/privacy',{
        body:{expected_revision},idempotencyKey:requireUuid(idempotencyKey),signal})
      if (!data || Object.keys(data).join(',')!=='withdrawn' || data.withdrawn!==true) throw new ChatApiError()
      return data
    },

    async publicAxStatus(thread,{signal}={}) {
      const {data} = await call('GET',publicPath(thread),{signal})
      const n = data?.notice
      if (typeof data?.available!=='boolean' || typeof data?.accepted!=='boolean' || typeof data?.withdrawable!=='boolean' ||
          !Number.isSafeInteger(data?.consent_revision) || data.consent_revision<0 ||
          !['single_use_no_rollover','bounded_nonrenewing','closed'].includes(data?.capacity_mode) ||
          (data.available && data.capacity_mode==='closed') ||
          ((data.available || data.accepted) && !data.document_id) ||
          (data.document_id!==null && requireUuid(data.document_id)!==data.document_id) ||
          n?.version!==publicAxNotice || n?.provider!=='axforge' || n?.model!==publicAxModel ||
          n?.operator!=='AxForge' || n.sha256!==publicAxNoticeSha ||
          [...locales].some(lang=>!textValue(n.disclosure?.[lang],1400))) throw new ChatApiError()
      return data
    },
    async publicAxConsent(thread,{accepted,notice_sha,document_id,expected_revision},{idempotencyKey,signal}={}) {
      if (typeof accepted!=='boolean' || notice_sha!==publicAxNoticeSha || (!accepted && document_id!==undefined) ||
          !Number.isSafeInteger(expected_revision) || expected_revision<0)
        throw new ChatApiError()
      const {data} = await call('POST', publicPath(thread) + '/consent', {
        body:{accepted,notice:publicAxNotice,notice_sha,expected_revision,...(accepted?{document_id:requireUuid(document_id)}:{})},
        idempotencyKey:requireUuid(idempotencyKey),signal,
      })
      if (data?.accepted!==accepted) throw new ChatApiError()
      return data
    },
    async publicAxSend(thread,{intent,language,document_id},{idempotencyKey,signal}={}) {
      if (!publicAxIntents.includes(intent) || !locales.has(language)) throw new ChatApiError()
      const doc=requireUuid(document_id)
      const {data} = await call('POST',publicPath(thread),{
        body:{intent,language,document_id:doc},idempotencyKey:requireUuid(idempotencyKey),signal,
      })
      if (data?.kind==='local_public_saved') {
        if (Object.keys(data).sort().join(',')!=='kind,message,reason,receipt_key' ||
            data.reason!=='known_invalid' || !data.message ||
            Object.keys(data.message).sort().join(',')!=='citations,id,kind,locale,role,text' ||
            data.message.kind!=='grounded' || data.message.locale!==language ||
            !Array.isArray(data.message.citations) || data.message.citations.some(c=>!c || typeof c!=='object' ||
              Object.keys(c).sort().join(',')!=='chunk_id,document_id,page_or_section,quote')) throw new ChatApiError()
        const receiptKey=requireUuid(data.receipt_key), message=messageRow(data.message)
        if (receiptKey===idempotencyKey || message.role!=='assistant' || message.assistant ||
            !message.citations.length || message.citations.length>4 ||
            message.citations.some(c=>c.document_id!==doc || c.quote.length<12 || c.quote.length>350) ||
            new Set(message.citations.map(c=>c.chunk_id)).size!==message.citations.length) throw new ChatApiError()
        return {kind:data.kind,reason:data.reason,receiptKey,message}
      }
      if (data?.kind==='local_public_excerpt') {
        if (Object.keys(data).sort().join(',')!=='citations,kind,reason' ||
            !['known_invalid','known_cancelled_before_mark'].includes(data.reason) ||
            !Array.isArray(data.citations) || data.citations.length<1 || data.citations.length>4 ||
            data.citations.some(c=>!c || typeof c!=='object' ||
              Object.keys(c).sort().join(',')!=='chunk_id,document_id,page_or_section,quote'))
          throw new ChatApiError()
        const citations=data.citations.map(sourceRow)
        if (citations.some(c=>c.document_id!==doc || c.quote.length<12 || c.quote.length>350) ||
            new Set(citations.map(c=>c.chunk_id)).size!==citations.length) throw new ChatApiError()
        return {kind:data.kind,reason:data.reason,citations}
      }
      const result=messageRow(data)
      if (result.assistant?.provider!=='axforge' || result.assistant?.model!==publicAxModel ||
          !['grounded','partial'].includes(result.assistant?.outcome) ||
          !result.citations.length || result.citations.some(c=>c.document_id!==doc)) throw new ChatApiError()
      return result
    },

    async assistantStatus({signal} = {}) {
      const {data} = await call('GET','/assistant/status',{signal})
      return assistantStatusRow(data)
    },
    async assistantConsent(input, {idempotencyKey, signal} = {}) {
      const {notice_version,accepted,include_recent_context,include_tasks} = input ?? {}
      if (!notice(notice_version) || typeof accepted !== 'boolean' ||
          [include_recent_context,include_tasks].some(value => value !== undefined && typeof value !== 'boolean')) {
        throw new ChatApiError()
      }
      const body = {notice_version,accepted}
      if (accepted && include_recent_context !== undefined) body.include_recent_context = include_recent_context
      if (accepted && include_tasks !== undefined) body.include_tasks = include_tasks
      return call('POST','/assistant/consent',{body,idempotencyKey:requireUuid(idempotencyKey),signal})
    },
    async listAssistantDocuments(courseId, options = {}) {
      return call('GET', '/courses/' + requireUuid(courseId) + '/documents' + pageQuery(options), { signal:options.signal })
    },
    async provisionalExcerpt(threadId,input,{idempotencyKey,signal,noticeVersion}={}) {
      if (!notice(noticeVersion)) throw new ChatApiError()
      const doc=requireUuid(input?.document_id)
      const {data}=await call('POST','/threads/'+requireUuid(threadId)+'/assistant/local-excerpt',{
        body:{...input,notice_version:noticeVersion},signal,idempotencyKey:requireUuid(idempotencyKey),
      })
      // No canonical message ID, provider, or synthetic assistant prose.
      if (!data || Object.keys(data).sort().join(',')!=='citations,status' || !Array.isArray(data.citations) ||
          !(data.status==='provisional_excerpt' && data.citations.length>=1 && data.citations.length<=2 ||
            data.status==='no_matching_excerpt' && data.citations.length===0)) throw new ChatApiError()
      const citations=data.citations.map(sourceRow)
      if (citations.some(c=>c.document_id!==doc || new TextEncoder().encode(c.quote).length>600)) throw new ChatApiError()
      return {status:data.status,citations}
    },
    async localAnswerStatus(threadId, {idempotencyKey,signal} = {}) {
      const {data} = await call('GET','/threads/' + requireUuid(threadId) + '/assistant/local-answer', {
        idempotencyKey:requireUuid(idempotencyKey),signal,
      })
      if (data?.state === 'saved') return {state:'saved',id:requireUuid(data.id)}
      if (!['ready','waiting','no_evidence'].includes(data?.state)) throw new ChatApiError()
      return {state:data.state}
    },
    async sendLocalAnswer(threadId, input, {idempotencyKey,signal} = {}) {
      const response = await call('POST','/threads/' + requireUuid(threadId) + '/assistant/local-answer', {
        body:input,idempotencyKey:requireUuid(idempotencyKey),signal,
      })
      const row = messageRow(response?.data)
      if (row.role !== 'assistant' || row.assistant || !row.citations.length ||
          row.citations.some(c => c.document_id !== input.document_id)) throw new ChatApiError()
      return row
    },
    async sendAssistantMessage(threadId, input, {idempotencyKey,signal,beforeDispatch} = {}) {
      const {question,locale,document_id,include_recent_context} = input ?? {}
      if (!textValue(question,600) || !locales.has(locale) ||
          [...question].some(char => /[\p{Cc}\p{Cs}\u202a-\u202e\u2066-\u2069]/u.test(char) && !['\n','\t'].includes(char)) ||
          (include_recent_context !== undefined && typeof include_recent_context !== 'boolean')) {
        throw new ChatApiError()
      }
      const body = {question:question.trim(),locale,document_id:requireUuid(document_id)}
      if (include_recent_context !== undefined) body.include_recent_context = include_recent_context
      const response = await call('POST','/threads/' + requireUuid(threadId) + '/assistant/messages', {
        body,idempotencyKey:requireUuid(idempotencyKey),signal,beforeDispatch,
      })
      if (response?.data?.pending === true || ['pending','sending','uncertain'].includes(response?.data?.state)) {
        const error = new ChatApiError()
        error.code = 'assistant_pending'
        throw error
      }
      try {
        if (messageRow(response?.data).role !== 'assistant') throw new ChatApiError()
      } catch {
        const error = new ChatApiError()
        error.code = 'protocol'
        throw error
      }
      return response
    },
    async getSource(documentId, { chunkId, signal } = {}) {
      return call('GET', '/documents/' + requireUuid(documentId) + '/source?chunk_id=' + requireUuid(chunkId), { signal })
    },
  }
}

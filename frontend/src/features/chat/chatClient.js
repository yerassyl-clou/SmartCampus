const uuidPattern = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const locales = new Set(['en', 'ru', 'kk'])
const publicGroqHelp = new Map([
  ['withdraw-groq-consent','How do I withdraw Groq consent?'],
  ['change-language','Where can I change language?'],
  ['switch-theme','Where can I switch the theme?'],
])
export const publicAxNotice = 'axforge-public-eea-overnight-ram-v1'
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

function assistantHistoryMetadata(value) {
  const {provider, model, outcome, kind} = value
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
  return {
    available: data.available && recipients.length > 0,
    followUp: data.follow_up_references === true,
    noticeVersion: data.notice_version ?? inConsent.notice_version ?? null,
    consent, recipients, used:data.used, limit:data.daily_limit,
    resetsAt:data.resets_at,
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
  assistant_consent_required:'needConsent', text_incomplete:'incomplete',
  assistant_text_incomplete:'incomplete', processing:'processing', assistant_processing:'processing',
  assistant_low_quality:'incomplete', document_changed:'changed', assistant_document_changed:'changed',
  consent_version_changed:'needConsent', assistant_notice_changed:'needConsent',
  assistant_follow_up_changed:'followUpChanged',
  context_too_large:'oversize', assistant_context_too_large:'oversize',
  assistant_rate_limit:'quickLimit', assistant_daily_limit:'dailyLimit',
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
      return { used: data.used, limit: data.daily_limit, resetIn }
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
    async sendMessage(threadId, input, { idempotencyKey, signal } = {}) {
      const { question, locale = 'en', local_only = false, local_document_id } = input ?? {}
      if (typeof question !== 'string' || !question.trim() || [...question].length > 600 || !locales.has(locale) ||
          typeof local_only !== 'boolean' || (local_document_id!==undefined && !local_only)) {
        throw new ChatApiError()
      }
      return call('POST', '/threads/' + requireUuid(threadId) + '/messages', {
        body: { question, locale, ...(local_only ? {local_only:true,...(local_document_id!==undefined ? {local_document_id:requireUuid(local_document_id)} : {})} : {}) }, idempotencyKey: requireUuid(idempotencyKey), signal,
      })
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
          data.recipient !== 'groq-personal-inference-short-v1' || !notice(data.notice_version) ||
          typeof data.notice_sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(data.notice_sha256) ||
          [...locales].some(lang => typeof data.disclosure?.[lang] !== 'string' ||
            !data.disclosure[lang].trim() || data.disclosure[lang].length > 2000)) throw new ChatApiError()
      const available = data.available === true
      const withdrawable = data.withdrawable === true ||
        (data.withdrawable === undefined && data.accepted === true)
      if (!available && !withdrawable) return {configured:false}
      return {...data,available,withdrawable,accepted:available && withdrawable && data.accepted}
    },
    async ordinaryGroqConsent(input,{idempotencyKey,signal} = {}) {
      const {accepted,notice_version,notice_sha256} = input ?? {}
      if (typeof accepted !== 'boolean' || (accepted && (!notice(notice_version) ||
          typeof notice_sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(notice_sha256)))) throw new ChatApiError()
      return call('POST','/chat/privacy/groq',{idempotencyKey:requireUuid(idempotencyKey),signal,
        body:accepted ? {accepted,notice_version,notice_sha256} : {accepted}})
    },

    async publicAxStatus(thread,{signal}={}) {
      const {data} = await call('GET',publicPath(thread),{signal})
      const n = data?.notice
      if (typeof data?.available!=='boolean' || typeof data?.accepted!=='boolean' || typeof data?.withdrawable!=='boolean' ||
          !['single_use_no_rollover','bounded_nonrenewing','closed'].includes(data?.capacity_mode) ||
          (data.available && data.capacity_mode==='closed') ||
          ((data.available || data.accepted) && !data.document_id) ||
          (data.document_id!==null && requireUuid(data.document_id)!==data.document_id) ||
          n?.version!==publicAxNotice || n?.provider!=='axforge' || n?.model!==publicAxModel ||
          n?.operator!=='AxForge' || !sha(n.sha256) ||
          [...locales].some(lang=>!textValue(n.disclosure?.[lang],1400))) throw new ChatApiError()
      return data
    },
    async publicAxConsent(thread,{accepted,notice_sha,document_id},{idempotencyKey,signal}={}) {
      if (typeof accepted!=='boolean' || !sha(notice_sha) || (!accepted && document_id!==undefined))
        throw new ChatApiError()
      const {data} = await call('POST', publicPath(thread) + '/consent', {
        body:{accepted,notice:publicAxNotice,notice_sha,...(accepted?{document_id:requireUuid(document_id)}:{})},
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
    async sendAssistantMessage(threadId, input, {idempotencyKey,signal} = {}) {
      const {question,locale,document_id,include_recent_context} = input ?? {}
      if (!textValue(question,600) || !locales.has(locale) ||
          [...question].some(char => /[\p{Cc}\p{Cs}\u202a-\u202e\u2066-\u2069]/u.test(char) && !['\n','\t'].includes(char)) ||
          (include_recent_context !== undefined && typeof include_recent_context !== 'boolean')) {
        throw new ChatApiError()
      }
      const body = {question:question.trim(),locale,document_id:requireUuid(document_id)}
      if (include_recent_context !== undefined) body.include_recent_context = include_recent_context
      const response = await call('POST','/threads/' + requireUuid(threadId) + '/assistant/messages', {
        body,idempotencyKey:requireUuid(idempotencyKey),signal,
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

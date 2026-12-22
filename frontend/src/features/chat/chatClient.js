const uuidPattern = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const locales = new Set(['en', 'ru', 'kk'])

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
  return { id, role: row.role, text: row.text, locale: row.locale, citations: row.citations.map(sourceRow) }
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
      const { question, locale = 'en' } = input ?? {}
      if (typeof question !== 'string' || !question.trim() || [...question].length > 600 || !locales.has(locale)) {
        throw new ChatApiError()
      }
      return call('POST', '/threads/' + requireUuid(threadId) + '/messages', {
        body: { question, locale }, idempotencyKey: requireUuid(idempotencyKey), signal,
      })
    },
    async getSource(documentId, { chunkId, signal } = {}) {
      return call('GET', '/documents/' + requireUuid(documentId) + '/source?chunk_id=' + requireUuid(chunkId), { signal })
    },
  }
}

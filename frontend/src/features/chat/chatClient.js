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
  if (typeof value !== 'string' || !uuidPattern.test(value)) throw new ChatApiError()
  return value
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
    async listThreads(courseId, options = {}) {
      return call('GET', '/courses/' + requireUuid(courseId) + '/threads' + pageQuery(options), { signal: options.signal })
    },
    async createThread(courseId, { idempotencyKey, signal } = {}) {
      return call('POST', '/courses/' + requireUuid(courseId) + '/threads', {
        idempotencyKey: requireUuid(idempotencyKey), signal, body: {},
      })
    },
    async listMessages(threadId, options = {}) {
      return call('GET', '/threads/' + requireUuid(threadId) + '/messages' + pageQuery(options), { signal: options.signal })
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
    async getSource(documentId, { signal } = {}) {
      return call('GET', '/documents/' + requireUuid(documentId) + '/source', { signal })
    },
  }
}

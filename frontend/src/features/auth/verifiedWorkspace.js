import { authState, safeOrigin } from './config.js'
import { phase2AxForgePreview, phase2GroqPreview } from '../../app/v2Routes.js'
import { publicAxForgeEnabled } from '../../app/v2Routes.js'
import { autoTurnsEnabled } from '../../app/v2Routes.js'
import { requestWorkspaceApi, verifySession } from './workspaceApi.js'

const uuidSegment = '[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}'
const uuidPattern = new RegExp('^' + uuidSegment + '$')
const assistantMessagePath = '/threads/' + uuidSegment + '/assistant/messages'
const assistantMessagePattern = new RegExp('^' + assistantMessagePath + '$')
const assistantLocalAnswerPath = '/threads/' + uuidSegment + '/assistant/local-answer'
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
  ...(publicAxForgeEnabled ? [
    ['/threads/' + uuidSegment + '/assistant/public-material', ['GET','POST']],
    ['/threads/' + uuidSegment + '/assistant/public-material/consent', ['POST']],
  ] : []),
  ['/assistant/status', ['GET']],
  ['/assistant/consent', ['POST']],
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
  ...(import.meta.env?.VITE_SMARTCAMPUS_GROQ_PUBLIC_HELP === '1' ? [
    ['/courses/' + uuidSegment + '/chat/groq-public-help', ['POST']],
  ] : []),
  ['/deadlines', ['GET']],
  ['/deadlines/' + uuidSegment, ['PATCH', 'DELETE']],
  ['/documents/' + uuidSegment, ['DELETE']],
  ['/documents/' + uuidSegment + '/source', ['GET']],
  ['/documents/' + uuidSegment + '/(finalize|retry)', ['POST']],
  ['/candidates/' + uuidSegment + '/(confirm|reject)', ['POST']],
  ['/threads/' + uuidSegment + '/messages', ['GET', 'POST']],
  ...(autoTurnsEnabled ? [[autoTurnPath,['GET','POST']],[autoTurnPath+'/'+uuidSegment,['GET']]] : []),
].map(([path, methods]) => [new RegExp('^' + path + '$'), methods])

function requireOwnedPath(method, path) {
  if (typeof path !== 'string' || /[^!-~]|#/.test(path)) {
    throw new WorkspaceApiError('invalid-input')
  }
  const [pathname] = path.split('?', 1)
  if (pathname !== path && (pathname.startsWith('/assistant/') || pathname.endsWith('/assistant/messages') ||
      pathname.endsWith('/assistant/local-answer') || pathname.endsWith('/assistant/local-excerpt') ||
      pathname.includes('/assistant/public-material') || pathname==='/chat/privacy/groq' || pathname.startsWith('/_ops/phase2/') ||
      pathname.endsWith('/chat/groq-questions') || pathname.endsWith('/chat/groq-public-help') || autoTurnStatusPattern.test(pathname))) {
    throw new WorkspaceApiError('invalid-input')
  }
  if (!routes.some(([route, methods]) => methods.includes(method) && route.test(pathname))) {
    throw new WorkspaceApiError('invalid-input')
  }
}

async function readEnvelope(response, signal) {
  const payload = await response.json().catch(() => null)
  signal?.throwIfAborted()
  const requestId = typeof payload?.request_id === 'string' && payload.request_id ? payload.request_id : undefined
  if (!response.ok) {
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
  if (eligibility.state !== authState.verified) return eligibility

  async function call(method, path, { body, idempotencyKey, signal, raw } = {}) {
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
    let response
    try {
      response = await requestWorkspaceApi(apiOrigin, path, {
        method, accessToken, body, signal: requestSignal, idempotencyKey: key,
      })
    } catch {
      requestSignal.throwIfAborted()
      throw new WorkspaceApiError('network')
    }
    requestSignal.throwIfAborted()
    if ([401, 403].includes(response.status)) {
      const reason = await response.clone().json().catch(() => null)
      onAccessDenied?.(reason?.error?.code)
    }
    if (raw && response.ok && ['/admin/metrics/export','/admin/metrics/accounts/export'].includes(path.split('?')[0])) return response
    return readEnvelope(response, requestSignal)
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

import { authState } from './config.js'

// Internal transport for code-owned V2 paths and the server-verified session.
export function requestWorkspaceApi(apiOrigin, path, { accessToken, method, body, idempotencyKey, signal }) {
  const sameOrigin = apiOrigin === '' || (typeof location !== 'undefined' && apiOrigin === location.origin)
  const headers = { Authorization: `Bearer ${accessToken}` }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (idempotencyKey !== undefined) headers['Idempotency-Key'] = idempotencyKey
  return fetch(apiOrigin + '/api/v2' + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
    credentials: sameOrigin ? 'same-origin' : 'omit',
    redirect: 'error',
    signal,
  })
}

export async function verifySession(config, session, signal) {
  if (!session?.access_token) return {state:authState.signedOut}
  try {
    const timeout = AbortSignal.timeout(8000)
    const response = await requestWorkspaceApi(config.apiOrigin, '/session', {
      accessToken: session.access_token,
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    })
    if ([401,403].includes(response.status)) return {state:authState.denied}
    if (!response.ok) return {state:authState.unavailable}
    const {data} = await response.json()
    if (data?.verified !== true || data.allowed_mode !== 'workspace' ||
      !['student', 'admin'].includes(data.role)) return {state:authState.denied}
    return {state: authState.verified, role: data.role}
  } catch {
    return {state:authState.unavailable}
  }
}

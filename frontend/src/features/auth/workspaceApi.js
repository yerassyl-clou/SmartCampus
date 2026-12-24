import { authState } from './config.js'

// Internal transport for code-owned V2 paths and the server-verified session.
export function requestWorkspaceApi(apiOrigin, path, { accessToken, method, body, idempotencyKey, regionProof, signal }) {
  const sameOrigin = apiOrigin === '' || (typeof location !== 'undefined' && apiOrigin === location.origin)
  const headers = { Authorization: `Bearer ${accessToken}` }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (idempotencyKey !== undefined) headers['Idempotency-Key'] = idempotencyKey
  if (typeof regionProof==='string' && /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{43}$/.test(regionProof) && regionProof.length<=2500)
    headers['X-SmartCampus-Gemini-Region'] = regionProof
  return fetch(apiOrigin + '/api/v2' + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
    credentials: sameOrigin ? 'same-origin' : 'omit',
    redirect: 'error', referrerPolicy: 'no-referrer',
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
    if (data?.verified === true && data.allowed_mode === 'adult_attestation' &&
        data.notice_version === 'workspace-adult-v1') {
      return {state:authState.adultPending, adultNoticeVersion:data.notice_version}
    }
    if (data?.verified !== true || data.allowed_mode !== 'workspace' ||
      !['student', 'admin'].includes(data.role)) return {state:authState.denied}
    return {
      state: authState.verified, role: data.role,
      displayName: typeof data.display_name === 'string' ? data.display_name : '',
      nameSource: data.name_source,
      email: typeof data.email === 'string' ? data.email : '',
      noticeVersion: typeof data.current_notice_version === 'string' ? data.current_notice_version : '',
      accountCleanup: data.role === 'student' && data.account_cleanup_available === true,
      consentGranted: data.consent_state === 'accepted' && !!data.current_notice_version &&
        data.notice_version === data.current_notice_version,
    }
  } catch {
    return {state:authState.unavailable}
  }
}

import { createClient } from '@supabase/supabase-js'
import { authState } from './config.js'
import { sameSessionScope, sessionScope } from './accountLifecycle.js'

// Supabase sessions survive reloads. Verifiers stay with the initiating tab,
// and Google API tokens are unnecessary for a SmartCampus session.
const authStorage = {
  getItem(key) {
    return (key.endsWith('-code-verifier') ? sessionStorage : localStorage).getItem(key)
  },
  setItem(key, value) {
    if (key.endsWith('-code-verifier')) {
      sessionStorage.setItem(key, value)
      return
    }
    const {provider_token, provider_refresh_token, ...session} = JSON.parse(value)
    localStorage.setItem(key, JSON.stringify(session))
  },
  removeItem(key) {
    (key.endsWith('-code-verifier') ? sessionStorage : localStorage).removeItem(key)
  },
}

let client
export function authClient(config) {
  client ??= createClient(config.authOrigin, config.key, {
    auth: {
      flowType: 'pkce', detectSessionInUrl: false, persistSession: true,
      autoRefreshToken: true, storage: authStorage,
    },
  })
  return client
}

function sessionRequest(config, session, method, signal) {
  const endpoint = new URL('/api/v2/session', config.apiOrigin || location.origin)
  const timeout = AbortSignal.timeout(8000)
  return fetch(endpoint, {
    method, headers: {Authorization: `Bearer ${session.access_token}`},
    cache: 'no-store', referrerPolicy: 'no-referrer', redirect: 'error',
    credentials: endpoint.origin === location.origin ? 'same-origin' : 'omit',
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  })
}

export async function verifySession(config, session, signal) {
  if (!session?.access_token) return {state:authState.signedOut}
  try {
    const response = await sessionRequest(config, session, 'GET', signal)
    if ([401,403].includes(response.status)) return {state:authState.denied, hasSession:true}
    if (!response.ok) return {state:authState.unavailable, hasSession:true}
    const {data} = await response.json()
    if (data?.verified === true && data.allowed_mode === 'adult_attestation' &&
        data.notice_version === 'workspace-adult-v1') {
      return {state:authState.adultPending, hasSession:true}
    }
    if (data?.verified !== true || data.allowed_mode !== 'workspace' ||
      typeof data.role !== 'string') return {state:authState.denied, hasSession:true}
    return {
      state: authState.verified, role: data.role, hasSession: true,
      displayName: typeof data.display_name === 'string' ? data.display_name : '',
      email: typeof data.email === 'string' ? data.email : '',
    }
  } catch {
    return {state:authState.unavailable, hasSession:true}
  }
}

function sessionKey(config) {
  return 'sb-'+new URL(config.authOrigin).hostname.split('.')[0]+'-auth-token'
}
function persistedScope(config) {
  return sessionScope(JSON.parse(localStorage.getItem(sessionKey(config))))
}

// Clear only this application's SDK session and PKCE storage. Leave locale,
// theme and unrelated site storage untouched. Verify that the SDK's local
// removal completed even when provider logout could not be confirmed.
export async function clearLocalSession(config, expected) {
  return removeSession(config, expected, false)
}

async function removeSession(config, expected, alreadyRevoked) {
  const key = sessionKey(config)
  const stored = persistedScope(config)
  if (expected && stored && !sameSessionScope(expected,stored)) throw new Error('Session changed')
  let authRevoked = alreadyRevoked
  if (alreadyRevoked) {
    // The backend revoked this exact session. The logout fence already
    // closed private views across tabs. SDK signOut would asynchronously
    // reload storage and could revoke a newer login from another tab.
    if (sameSessionScope(expected,stored)) localStorage.removeItem(key)
  } else {
    try {
      const result = await authClient(config).auth.signOut({scope:'local'})
      authRevoked = !result.error
    } catch { /* Local removal is checked below, even on SDK failure. */ }
  }
  for (const name of Object.keys(sessionStorage)) {
    if (name.startsWith(key+'-') && name.endsWith('-code-verifier')) sessionStorage.removeItem(name)
  }
  if (localStorage.getItem(key)!==null || localStorage.getItem(key+'-user')!==null ||
      Object.keys(sessionStorage).some(name=>name.startsWith(key+'-') && name.endsWith('-code-verifier'))) {
    throw new Error('Local session removal not confirmed')
  }
  return {authRevoked}
}

export async function revokeSession(config, expected) {
  const {auth} = authClient(config)
  let remoteConfirmed = false
  let identity = expected
  try {
    const {data,error} = await auth.getSession()
    if (error) throw error
    if (data.session) {
      const original = sessionScope(data.session)
      if (!original || (identity && !sameSessionScope(identity,original))) throw new Error('Session changed')
      identity = original
      let response = await sessionRequest(config, data.session, 'DELETE')
      if (response.status === 401) {
        const refreshed = await auth.refreshSession()
        const renewed = sessionScope(refreshed.data.session)
        // Never revoke a different login returned by an account switch.
        if (!refreshed.error && renewed && sameSessionScope(original,renewed))
          response = await sessionRequest(config, refreshed.data.session, 'DELETE')
      }
      remoteConfirmed = response.status === 204
    }
  } catch { /* Still remove local credentials. A network error is not a confirmed revocation. */ }
  const {authRevoked} = await removeSession(config,identity,remoteConfirmed)
  return {remoteConfirmed:remoteConfirmed && authRevoked}
}

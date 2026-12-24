import { createClient } from '@supabase/supabase-js'
import { authState } from './config.js'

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

export async function revokeSession(config) {
  const {auth} = authClient(config)
  const {data, error} = await auth.getSession()
  if (error) throw error
  if (data.session) {
    let response = await sessionRequest(config, data.session, 'DELETE')
    if (response.status === 401) {
      const refreshed = await auth.refreshSession()
      if (refreshed.error || !refreshed.data.session) throw new Error('Session refresh failed')
      response = await sessionRequest(config, refreshed.data.session, 'DELETE')
    }
    if (response.status !== 204) throw new Error('Session revocation failed')
  }
  const signedOut = await auth.signOut({scope:'local'})
  if (signedOut.error && (await auth.getSession()).data.session) throw signedOut.error
}

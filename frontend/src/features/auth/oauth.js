import { allowedReturn, v2Routes } from '../../app/v2Routes.js'
import { authState } from './config.js'
import { settingsPath, validReauthBinding } from './accountLifecycle.js'

export const callbackPath = v2Routes.callback.path
const pendingKey = 'sc-v2-oauth-pending'
const flowIdPattern = /^[a-f0-9]{32}$/
const expiredErrors = new Set([
  'flow_state_expired', 'flow_state_not_found', 'bad_code_verifier',
  'pkce_code_verifier_not_found', 'otp_expired',
])

export function callbackError(error) {
  if (error === 'access_denied' || error === 'user_cancelled') return authState.cancelled
  return expiredErrors.has(error) ? authState.expired : authState.failed
}

export function clearPendingSignIn() {
  try {
    sessionStorage.removeItem(pendingKey)
  } catch { /* Storage can be disabled. */ }
}

export function rememberSignIn(flowId, next, accountDeletion) {
  if (!flowIdPattern.test(flowId)) throw new Error('Missing OAuth flow')
  if (accountDeletion !== undefined && (!validReauthBinding(accountDeletion) || next !== settingsPath))
    throw new Error('Invalid account reauthentication')
  sessionStorage.setItem(pendingKey, JSON.stringify({flowId, next: allowedReturn(next),
    ...(accountDeletion ? {accountDeletion} : {})}))
}

function consumeSignIn() {
  try {
    const value = sessionStorage.getItem(pendingKey)
    sessionStorage.removeItem(pendingKey)
    return JSON.parse(value)
  } catch {
    return null
  }
}

export function readCallback() {
  if (![callbackPath, callbackPath + '/'].includes(location.pathname)) return null

  const search = location.search
  const hash = location.hash
  if (search || hash) history.replaceState(null, '', callbackPath)
  const params = new URLSearchParams(search)
  const fragment = new URLSearchParams(hash.slice(1))
  const pending = consumeSignIn()
  const error = params.get('error_code') || params.get('error') ||
    fragment.get('error_code') || fragment.get('error')
  // A cancelled or invalid reauthentication must never become a normal
  // sign-in continuation or leave a deletion confirmation behind.
  const deletionFlow = !!pending?.accountDeletion
  if (error) return {state: callbackError(error), deletionFlow}
  if (deletionFlow && (!validReauthBinding(pending.accountDeletion) || pending.next!==settingsPath))
    return {state:authState.expired, deletionFlow:true}
  if (!pending || !flowIdPattern.test(pending.flowId)) return {state: authState.expired}

  const codes = params.getAll('code')
  const flowIds = params.getAll('sb_flow_id')
  if (!codes.length && !hash) return {state: authState.expired, deletionFlow}
  if (hash || codes.length !== 1 || !/^[A-Za-z0-9._~-]{1,2048}$/.test(codes[0]) ||
    flowIds.length > 1 || (flowIds.length === 1 && flowIds[0] !== pending.flowId)) {
    return {state: authState.failed, deletionFlow}
  }
  return {code: codes[0], flowId: pending.flowId, next: allowedReturn(pending.next),
    ...(deletionFlow ? {deletionFlow,accountDeletion:pending.accountDeletion} : {})}
}

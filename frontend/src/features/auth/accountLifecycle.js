// Browser-only intent guards. These are never authority to delete an account;
// the server verifies the current actor, eligibility and fresh session.
export const settingsPath = '/app/settings'
const reviewKey = 'sc-v2-account-delete-review'
const attemptPrefix = 'sc-v2-account-delete-attempt:'
const reauthWindowMs = 5 * 60 * 1000
const digestPattern = /^[0-9a-f]{64}$/
const uuidPattern = /^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$/

export function sessionScope(session) {
  if (!session?.user?.id || !session.access_token) return null
  const token = session.access_token
  let id
  try {
    const parts = token.split('.')
    if (parts.length === 3) {
      const claims = JSON.parse(atob(parts[1].replace(/-/g,'+').replace(/_/g,'/')))
      if (claims.sub === session.user.id && typeof claims.session_id === 'string' && claims.session_id)
        id = claims.session_id
    }
  } catch { /* Opaque tokens cannot qualify for a deletion reauthentication. */ }
  return { user:session.user.id, token, id }
}
export function sameSessionScope(a,b) {
  return !!a && !!b && a.user === b.user &&
    (a.token === b.token || (!!a.id && a.id === b.id))
}

async function digest(value) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value))
  return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2,'0')).join('')
}
async function scopeBinding(scope) {
  if (!scope?.user || !scope.id) throw new Error('Verified session identity required')
  return {owner:await digest('sc-delete-owner:'+scope.user), session:await digest('sc-delete-session:'+scope.id)}
}
function validDeadline(expires, now) {
  return Number.isSafeInteger(expires) && now < expires && expires <= now + reauthWindowMs
}
export function validReauthBinding(binding, now=Date.now()) {
  return !!binding && digestPattern.test(binding.owner ?? '') && digestPattern.test(binding.session ?? '') &&
    validDeadline(binding.expires,now)
}
function read(key) {
  try { return JSON.parse(sessionStorage.getItem(key)) } catch { return null }
}
function clear(key) {
  try { sessionStorage.removeItem(key) } catch { /* No destructive fallback. */ }
}
export function cancelDeleteReview() {
  clear(reviewKey)
}
export async function beginDeleteReauth(scope,now=Date.now()) {
  const binding = await scopeBinding(scope)
  if (await readDeleteAttempt(scope)) throw new Error('Deletion status not resolved')
  cancelDeleteReview()
  return {...binding,expires:now+reauthWindowMs}
}
export async function finishDeleteReauth(original, current, now=Date.now(), signal) {
  if (!validReauthBinding(original,now)) return null
  const binding=await scopeBinding(current).catch(()=>null)
  if (!binding || binding.owner !== original.owner || binding.session === original.session) return null
  if (await readDeleteAttempt(current)) return null
  // Use the original conservative deadline, not a new TTL after the callback.
  const review={...binding,expires:original.expires,key:crypto.randomUUID()}
  signal?.throwIfAborted()
  sessionStorage.setItem(reviewKey,JSON.stringify(review))
  return review
}
export async function readDeleteReview(scope,now=Date.now()) {
  const review=read(reviewKey)
  if (!validReauthBinding(review,now) || !uuidPattern.test(review?.key ?? '')) {
    cancelDeleteReview()
    return null
  }
  const binding=await scopeBinding(scope).catch(()=>null)
  if (!binding || binding.owner!==review.owner || binding.session!==review.session) {
    cancelDeleteReview()
    return null
  }
  return review
}
// A post-dispatch/unknown-ACK guard is separate from the five-minute review.
// Reloads or renewed OAuth must not create another request for the same owner.
export async function readDeleteAttempt(scope) {
  // A known owner digest is sufficient to block a second request even if an
  // SDK fixture cannot produce a session_id. Never return another owner's mark.
  if (!scope?.user) return null
  const owner=await digest('sc-delete-owner:'+scope.user)
  const attempt=read(attemptPrefix+owner)
  return attempt?.owner===owner && uuidPattern.test(attempt.key ?? '') ? attempt : null
}
export async function markDeleteAttempt(scope,review) {
  const current=await readDeleteReview(scope)
  if (!current || current.key!==review?.key || await readDeleteAttempt(scope)) return false
  sessionStorage.setItem(attemptPrefix+current.owner,JSON.stringify({owner:current.owner,key:current.key}))
  return true
}
export function clearDeleteAttempt(review) {
  if (!digestPattern.test(review?.owner ?? '')) return
  const key=attemptPrefix+review.owner
  const attempt=read(key)
  if (attempt?.owner===review.owner && attempt?.key===review.key) clear(key)
}
export function logoutStorageKey(config) {
  return 'sc-v2-logout-pending:'+new URL(config.authOrigin).hostname
}
export function logoutPending(config) {
  try { return localStorage.getItem(logoutStorageKey(config))==='1' } catch { return false }
}
export function setLogoutPending(config,pending) {
  const key=logoutStorageKey(config)
  try {
    if (pending) localStorage.setItem(key,'1')
    else localStorage.removeItem(key)
  } catch { /* The mounted view is still synchronously fenced. */ }
}

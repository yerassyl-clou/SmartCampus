// Restrictive browser hint only. Never store external grants, tokens, consent,
// questions or document contents. A restored scope without a live grant is
// local, even if a browser write failed. IDs come from the verified workspace.
const prefix='sc-chat-local-mode-v1:'
export const chatModeChannel='sc-chat-local-mode-v1'
const uuid=/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const canonical=value=>typeof value==='string'&&uuid.test(value)?value.toLowerCase():null
function scopeKey(user,course,thread) {
  const owner=canonical(user),classroom=canonical(course),saved=canonical(thread)
  if (!owner||!classroom||(thread!==null&&!saved)) return null
  return prefix+JSON.stringify([owner,classroom,saved])
}

function vetoKey(key){return key+':veto'}
export function matchesChatModeKey(entry,key){
  const scope=entry?.chatMode?.key
  return !!scope&&(key===scope||key===vetoKey(scope))
}
function read(key) {
  if (!key) return {blocked:true,error:true,epoch:null}
  try {
    const value=localStorage.getItem(key),epoch=localStorage.getItem(vetoKey(key))
    const error=(value!==null&&value!=='local')||(epoch!==null&&!(epoch.startsWith('local:')&&uuid.test(epoch.slice(6))))
    return {blocked:value!==null||error,error,epoch}
  } catch { return {blocked:true,error:true,epoch:null} }
}

// Prove a restrictive write is possible before allowing a fresh/explicit
// in-memory grant. The probe is not an allow record or a real scope key.
function writable() {
  let key
  try {
    key=prefix+'probe:'+crypto.randomUUID()
    localStorage.setItem(key,'local')
    const confirmed=localStorage.getItem(key)==='local'
    localStorage.removeItem(key)
    return confirmed && localStorage.getItem(key)===null
  } catch {
    if(key)try {localStorage.removeItem(key)}catch{}
    return false
  }
}
function notifyRestriction(key) {
  if (!key) return
  try {
    const channel=new BroadcastChannel(chatModeChannel)
    channel.postMessage({key,local:true})
    channel.close()
  } catch { /* storage events still work if the restrictive write succeeded */ }
}
function restrict(key) {
  if (!key) return false
  notifyRestriction(key)
  try {
    // This revision records only a restrictive event, never an allow. A
    // later explicit re-enable removes the hint but preserves the event.
    const epoch='local:'+crypto.randomUUID()
    localStorage.setItem(vetoKey(key),epoch)
    localStorage.setItem(key,'local')
    return localStorage.getItem(key)==='local'&&localStorage.getItem(vetoKey(key))===epoch
  } catch { return false }
}

export function closeChatMode(entry,error=false) {
  if (entry?.chatMode) entry.chatMode={...entry.chatMode,allow:false,grant:null,error:error||entry.chatMode.error}
}
export function openChatMode(entry,user,course,thread,fresh=false) {
  const key=scopeKey(user,course,thread)
  const previous=entry.chatMode,state=read(key)
  const eligible=!state.blocked && (previous?.key===key&&previous.allow===true&&previous.epoch===state.epoch ||
    fresh&&thread===null&&!entry.intent&&!entry.text?.trim())
  const allow=eligible&&writable()
  entry.chatMode={key,allow,grant:allow?(previous?.key===key&&previous.allow&&previous.epoch===state.epoch?previous.grant:Symbol('chat-mode')):null,epoch:state.epoch,
    error:state.error||eligible&&!allow}
}

export function mayShareChatMode(entry,user,course,thread,grant=undefined) {
  const mode=entry?.chatMode,key=scopeKey(user,course,thread)
  if (!key || !mode?.allow || !mode.grant || mode.key!==key || (grant!==undefined&&grant!==mode.grant)) return false
  const state=read(key)
  if (state.blocked||state.epoch!==mode.epoch) {closeChatMode(entry,state.error);return false}
  return true
}

export function setChatMode(entry,allow,user,course,thread) {
  if (!entry?.chatMode) return false
  const key=scopeKey(user,course,thread)
  if (!key||entry.chatMode.key!==key) {closeChatMode(entry,true);return false}
  if (!allow) entry.chatMode={key,allow:false,grant:null,error:!restrict(key),epoch:read(key).epoch}
  else {
    // A click is not permission to share when the scoped veto is unreadable.
    // No other action clears a stored restrictive hint.
    try {
      const before=read(key)
      if (before.error||!writable()) throw new Error('Storage unavailable')
      localStorage.removeItem(key)
      const after=read(key)
      if (after.error||after.blocked||after.epoch!==before.epoch) {
        restrict(key) // A concurrent veto wins; do not create a new grant.
        throw new Error('Preference changed')
      }
      entry.chatMode={key,allow:true,grant:Symbol('chat-mode'),epoch:after.epoch,error:false}
    } catch { entry.chatMode={key,allow:false,grant:null,error:true,epoch:read(key).epoch} }
  }
  return entry.chatMode.allow
}

export function promoteChatMode(entry,user,course,thread) {
  const prior=entry.chatMode,key=scopeKey(user,course,thread),state=read(key)
  if (!key||prior?.key!==scopeKey(user,course,null)) {entry.chatMode={key,allow:false,grant:null,error:true};return}
  const canShare=mayShareChatMode(entry,user,course,null)
  const allow=canShare&&!state.blocked
  entry.chatMode={key,allow,grant:allow?prior.grant:null,epoch:state.epoch,error:state.error}
  if (!allow) {if(!restrict(key))entry.chatMode.error=true;entry.chatMode.epoch=read(key).epoch}
  // The null-draft veto is shared with other tabs. Never silently clear it
  // on promotion: only an explicit external choice may clear that scope.
}

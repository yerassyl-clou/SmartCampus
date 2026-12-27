import React, { useEffect, useRef, useState } from 'react'
import { allowedReturn, matchRoute, phase2AxForgePreview, phase2GroqPreview, v2Routes } from '../../app/v2Routes.js'
import { Glyph } from '../../app/Glyph.jsx'
import { Action, Card } from '../../app/components.jsx'
import { authState, readAuthConfig } from './config.js'
import { callbackError, callbackPath, clearPendingSignIn, rememberSignIn } from './oauth.js'

import { CourseUploadDraft } from '../documents/UploadDraft.jsx'
import { openWorkspaceSession } from './verifiedWorkspace.js'
import { loadServicePage, warmServicePage } from './serviceBundles.js'
import {
  beginDeleteReauth, cancelDeleteReview, finishDeleteReauth, logoutPending,
  logoutStorageKey, sameSessionScope, sessionScope, setLogoutPending, settingsPath,
} from './accountLifecycle.js'

const ServicePage = React.lazy(loadServicePage)
function needsServicePage(id) {
  return ['courses','course','deadlines','thread','admin','settings','profile'].includes(id) ||
    (phase2GroqPreview && id === 'groqPreview') || (phase2AxForgePreview && id === 'axForgePreview')
}

export const authConfig = readAuthConfig(import.meta.env)

const useService = import.meta.env.VITE_SMARTCAMPUS_WORKSPACE_SERVICE === '1' &&
  !!authConfig && (!authConfig.apiOrigin || authConfig.apiOrigin === location.origin)

async function startGoogleFlow(next, accountDeletion) {
  clearPendingSignIn()
  const { authClient } = await import('./client.js')
  const { data, error } = await authClient(authConfig).auth.signInWithOAuth({
    provider: 'google',
    options: {
      redirectTo: location.origin + callbackPath, skipBrowserRedirect: true,
      scopes: 'openid email profile', queryParams: {prompt: 'select_account'},
    },
  })
  if (error || !data?.url) throw new Error('OAuth authorization is unavailable')
  const url = new URL(data.url)
  if (url.origin !== authConfig.authOrigin || url.pathname !== '/auth/v1/authorize' ||
      url.searchParams.get('code_challenge_method') !== 's256') throw new Error('Invalid OAuth authorization URL')
  rememberSignIn(data.flowId,next,accountDeletion)
  location.assign(url)
}

export function SignIn({ t }) {
  const [state, setState] = useState('')
  async function start() {
    setState(authState.loading)
    const next = allowedReturn(new URLSearchParams(location.search).get('next'))
    try {
      cancelDeleteReview()
      if (logoutPending(authConfig)) {
        const {revokeSession} = await import('./client.js')
        await revokeSession(authConfig)
        setLogoutPending(authConfig,false)
      }
      await startGoogleFlow(next)
    } catch {
      clearPendingSignIn()
      setState(authState.failed)
    }
  }
  return <Card narrow>
    <h1>{t('signin')}</h1>
    {authConfig ? <>
      <p>{t(import.meta.env.VITE_WORKSPACE_ORIGIN === 'https://smartcampus.live' ? 'studentSignIn' : 'signIntro')}</p>
      <p>{t('adultAudience')}</p><a href="/privacy">{t('adultServiceTerms')}</a>
      {state && <p className={state===authState.failed?'sc-error':''} role="status">{t(state)}</p>}
      <div className="sc-actions">
        <Action onClick={start} primary disabled={state===authState.loading}>{t('google')}</Action>
        <Action href="/demo">{t('demo')}</Action>
      </div>
    </> : <>
      <p className="sc-warm" role="status">{t('held')}</p>
      <Action href="/demo" primary>{t('demo')}</Action>
    </>}
  </Card>
}

function callbackState(callback) {
  if (!authConfig && ![authState.cancelled, authState.failed].includes(callback.state)) return authState.held
  return callback.state || authState.loading
}

export function AuthCallback({ t, callback, signingIn }) {
  const initial = callbackState(callback)
  const [result, setResult] = useState(initial)
  const exchange = useRef(null)
  useEffect(() => {
    if (initial !== authState.loading) return
    const {code, flowId, next} = callback
    const controller = new AbortController()
    async function finish() {
      try {
        const {authClient, verifySession, clearLocalSession} = await import('./client.js')
        if (controller.signal.aborted) return
        if (logoutPending(authConfig)) {
          setResult(authState.failed)
          return
        }
        const {auth} = authClient(authConfig)
        if (useService && !callback.deletionFlow) warmServicePage(matchRoute(next).id)
        exchange.current ??= auth.exchangeCodeForSession(code, {flowId})
        const {data, error} = await exchange.current
        if (controller.signal.aborted) return
        if (error) {
          setResult(callbackError(error.code))
          return
        }
        if (useService && !callback.deletionFlow) {
          // Enter the protected shell without reloading the SDK. Only its
          // fresh /session check can unlock private UI or start data reads.
          const identity = sessionScope(data.session)
          if (!identity || logoutPending(authConfig)) throw new Error('Session unavailable')
          signingIn.current = identity
          history.replaceState(null, '', allowedReturn(next))
          window.dispatchEvent(new PopStateEvent('popstate'))
          return
        }
        const verified = await verifySession(authConfig, data.session, controller.signal)
        if (controller.signal.aborted) return
        if (callback.deletionFlow) {
          // This callback has no deletion side effect. It can only prepare a
          // new, same-owner verified session for a separate Settings action.
          const identity=sessionScope(data.session)
          if (verified.state===authState.verified && verified.role==='student' &&
              await finishDeleteReauth(callback.accountDeletion,identity,Date.now(),controller.signal)) {
            if (!controller.signal.aborted) location.replace(settingsPath)
            return
          }
          cancelDeleteReview()
          // A mismatched callback must not leave a newly selected account
          // open even if its local SDK cleanup fails or the page is reloaded.
          setLogoutPending(authConfig,true)
          await clearLocalSession(authConfig,identity)
          setLogoutPending(authConfig,false)
          if (!controller.signal.aborted) setResult('deleteReauthMismatch')
          return
        }
        if ([authState.verified, authState.adultPending].includes(verified.state)) {
          location.replace(next)
          return
        }
        if (verified.state === authState.denied) await auth.signOut({scope:'local'})
        if (!controller.signal.aborted) setResult(verified.state)
      } catch {
        if (!controller.signal.aborted) setResult(authState.failed)
      }
    }
    finish()
    return () => controller.abort()
  }, [callback, initial, signingIn])
  const retry = callback.deletionFlow ? '/signin?next='+encodeURIComponent(settingsPath) :
    result === authState.unavailable ? callback.next :
      '/signin?next=' + encodeURIComponent(allowedReturn(callback.next))
  return <Card narrow>
    <h1>{t('signin')}</h1>
    <p role="status">{t(result)}</p>
    {callback.deletionFlow && result!==authState.loading && <p>{t('deleteReauthNoRequest')}</p>}
    <div className="sc-actions">
      {result !== authState.loading && authConfig && <Action href={retry}>{t('retry')}</Action>}
      <Action href="/demo" primary>{t('demo')}</Action>
    </div>
  </Card>
}

const headings = {
  courses:'courses', course:'courseDetails', thread:'chat', deadlines:'deadlines',
  profile:'profile', settings:'settings', admin:'admin', missing:'routeMissing',
}

function useEligibility(attempt, routeId, enabled, signingIn) {
  const currentRoute = useRef(routeId)
  currentRoute.current = routeId
  const [result,setResult] = useState({state:authConfig ? authState.loading : authState.held})
  const sequence = useRef(0)
  const stop = useRef(()=>{})
  useEffect(() => {
    if (!authConfig || !enabled) return
    let current
    let checking
    let verified
    let subscription
    let active = true
    function discardVerified() {
      verified?.draftRef?.current?.clear()
      if (verified?.handoff) verified.handoff.current=null
      if (verified?.paneRef) verified.paneRef.current=null
      verified=undefined
    }
    function closeAccess() {
      active=false
      current?.abort()
      discardVerified()
      subscription?.unsubscribe()
    }
    stop.current=closeAccess
    const verify = async (session,verifySession) => {
      if (!active || logoutPending(authConfig)) return
      const identity = sessionScope(session)
      // INITIAL_SESSION and SIGNED_IN can describe the same in-flight
      // restore. A new token, account, explicit retry or settled check
      // always requires fresh verification.
      if (identity && checking?.token === identity.token && checking.user === identity.user &&
          !current.signal.aborted) return
      current?.abort()
      checking = identity
      const old = verified?.identity
      if (!sameSessionScope(identity,old)) discardVerified()
      const controller = new AbortController()
      current = controller
      if (active) setResult({state:authState.loading, uploadScope:verified?.uploadScope})
      // Download and evaluate public code concurrently with /session.
      // Rendering and all private API requests still wait for verification.
      if (useService && identity && needsServicePage(currentRoute.current)) warmServicePage(currentRoute.current)
      const next = useService
        ? await openWorkspaceSession(authConfig, session, {
          signal: controller.signal,
          onAccessDenied(reason) {
            if (!controller.signal.aborted && active) {
              controller.abort()
              discardVerified()
              if (['consent_required','adult_attestation_required'].includes(reason)) void verify(session,verifySession)
              else setResult({state:authState.denied,hasSession:true,identity})
            }
          },
        }).then(result => ({
          ...result, hasSession: !!session, accessToken: result.call ? session.access_token : undefined,
        })).catch(() => ({state:authState.unavailable,hasSession:!!session}))
        : await verifySession(authConfig,session,controller.signal)
      if (!active || controller.signal.aborted || logoutPending(authConfig)) return
      checking = undefined
      const login = signingIn.current
      signingIn.current = null
      if (next.state === authState.denied && sameSessionScope(identity, login)) {
        closeAccess()
        setResult({state:authState.denied})
        try {
          const {clearLocalSession} = await import('./client.js')
          await clearLocalSession(authConfig, identity)
        } catch {
          setResult({state:authState.denied,hasSession:true,identity})
        }
        return
      }
      next.identity=identity
      // Private UI is removed while checking. Only a matching verified scope
      // may recover unsent drafts; stale checks cannot restore a previous user.
      if (next.state === authState.verified && next.accessToken && next.consentGranted) {
        const sameScope = verified?.role === next.role && verified.noticeVersion === next.noticeVersion
        if (!sameScope) discardVerified()
        next.uploadScope = sameScope ? verified.uploadScope : ++sequence.current
        next.accessSignal = controller.signal
        next.draftRef = sameScope ? verified.draftRef : { current: new Map() }
        next.handoff = sameScope ? verified.handoff : React.createRef()
        next.paneRef = sameScope ? verified.paneRef : React.createRef()
        verified = next
      } else {
        discardVerified()
      }
      setResult(next)
    }
    import('./client.js').then(({authClient,verifySession}) => {
      if (!active || logoutPending(authConfig)) return
      const sdk = authClient(authConfig)
      const {data} = sdk.auth.onAuthStateChange((event,session) => {
        // Supabase releases its auth lock after this callback returns.
        if (event !== 'USER_UPDATED') queueMicrotask(() => {
          if (active) verify(session,verifySession)
        })
      })
      subscription = data.subscription
    }).catch(() => {
      if (active) setResult({state:authState.unavailable})
    })
    return closeAccess
  }, [attempt,enabled,signingIn])
  function updateName({display_name, name_source}) {
    setResult(current => current.call === result.call
      ? {...current, displayName:display_name, nameSource:name_source} : current)
  }
  return {...result, updateName, stopAccess:()=>{stop.current();setResult({state:authState.signedOut})}}
}

function AdultAttestation({ session, t, signOut, recheck }) {
  const [adult,setAdult] = useState(false)
  const [terms,setTerms] = useState(false)
  const [pending,setPending] = useState(false)
  const [error,setError] = useState(false)
  const [privacyAction,setPrivacyAction]=useState('')
  const [privacyResult,setPrivacyResult]=useState(null)
  async function privacyConfirm() {
    if (!privacyAction || pending || typeof session.adultPrivacyAction!=='function') return
    setPending(true);setError(false)
    try {
      setPrivacyResult(await session.adultPrivacyAction(privacyAction,true))
      setPrivacyAction('')
    } catch { setError(true) }
    finally { setPending(false) }
  }
  async function confirm() {
    if (!adult || !terms || pending || typeof session.acceptAdultAttestation !== 'function') return
    setPending(true); setError(false)
    try {
      await session.acceptAdultAttestation(adult,terms)
      recheck()
    } catch { setPending(false); setError(true) }
  }
  return <Card narrow>
    <h1>{t('adultVerification')}</h1>
    <p>{t('adultAudience')}</p>
    <p>{t('adultDataNotice')}</p>
    <p><a href="/privacy">{t('adultServiceTerms')} · {t('privacy')}</a></p>
    <p><label><input type="checkbox" checked={adult} disabled={pending} onChange={e=>setAdult(e.target.checked)} /> {t('adultAffirmation')}</label></p>
    <p><label><input type="checkbox" checked={terms} disabled={pending} onChange={e=>setTerms(e.target.checked)} /> {t('adultTermsAffirmation')}</label></p>
    {error && <p role="alert">{t('consentError')}</p>}
    <div className="sc-actions">
      <Action primary disabled={!adult || !terms || pending || typeof session.acceptAdultAttestation !== 'function'} onClick={confirm}>{t('acceptNotice')}</Action>
      <Action disabled={pending} onClick={signOut}>{t('declineNotice')}</Action>
    </div>
    <section aria-label={t('accountData')}>
      <h2>{t('accountData')}</h2>
      <p>{t('adultPrivacyRights')}</p>
      {privacyResult && <p role="status">{privacyResult.status==='withdrawn' ? t('adultPrivacyWithdrawn') :
        <>{t('adultPrivacyPending')} <code>{privacyResult.receipt_id}</code></>}</p>}
      {!privacyAction ? <div className="sc-actions">
        <Action disabled={pending} onClick={()=>setPrivacyAction('withdraw')}>{t('withdrawConsent')}</Action>
        <Action disabled={pending} onClick={()=>setPrivacyAction('request_delete')}>{t('adultPrivacyDelete')}</Action>
        <Action disabled={pending} onClick={()=>setPrivacyAction('request_data')}>{t('adultPrivacyData')}</Action>
      </div> : <div>
        <p>{t(privacyAction==='withdraw'?'withdrawEffect':privacyAction==='request_delete'?'adultPrivacyDeleteInfo':'adultPrivacyDataInfo')}</p>
        <Action disabled={pending} onClick={()=>setPrivacyAction('')}>{t('cancel')}</Action>
        <Action disabled={pending} onClick={privacyConfirm}>{t('confirm')}</Action>
      </div>}
    </section>
  </Card>
}

export function ProtectedPage({ route, t, locale, signingIn }) {
  const [attempt,setAttempt] = useState(0)
  const [logout,setLogout] = useState(()=>authConfig && logoutPending(authConfig) ? 'logoutError' : '')
  const [reauth,setReauth] = useState('')
  const [deletionReceipt,setDeletionReceipt] = useState('')
  const cleanupIdentity = useRef(null)
  const actionBusy = useRef(false)
  const session = useEligibility(attempt, route.id, !logout && !reauth && !deletionReceipt, signingIn)
  const {state, role, displayName, email, hasSession} = session
  const privateContent = useRef(null)
  const signIn = '/signin?next=' + encodeURIComponent(allowedReturn(location.pathname))
  const access = route.access === 'verified-admin' && role !== 'admin' && state === authState.verified
    ? authState.denied : state

  useEffect(() => {
    const hide = () => {
      if (privateContent.current) privateContent.current.hidden = true
    }
    const recheck = event => {
      if (event.persisted) location.reload()
    }
    window.addEventListener('pagehide', hide)
    window.addEventListener('pageshow', recheck)
    return () => {
      window.removeEventListener('pagehide', hide)
      window.removeEventListener('pageshow', recheck)
    }
  }, [])

  // Abort the verified transport *before* scheduling React state changes or
  // calling Auth. Late responses cannot restore a previous owner's view.
  function hideWorkspace() {
    if (privateContent.current) privateContent.current.hidden=true
    session.stopAccess()
  }
  useEffect(()=>{
    if (!authConfig) return
    const storage = event => {
      if (event.key===logoutStorageKey(authConfig) && event.newValue==='1') {
        if (actionBusy.current) return
        hideWorkspace()
        clearPendingSignIn()
        cancelDeleteReview()
        setLogout('logoutError')
      }
    }
    window.addEventListener('storage',storage)
    return ()=>window.removeEventListener('storage',storage)
  })

  function fenceLogout() {
    cleanupIdentity.current ??= session.identity
    hideWorkspace()
    setLogoutPending(authConfig,true)
    clearPendingSignIn()
    cancelDeleteReview()
  }
  async function signOut() {
    if (actionBusy.current) return
    actionBusy.current=true
    fenceLogout()
    setLogout('signingOut')
    try {
      const {revokeSession} = await import('./client.js')
      const {remoteConfirmed} = await revokeSession(authConfig,cleanupIdentity.current)
      setLogoutPending(authConfig,false)
      if (remoteConfirmed) location.replace('/signin')
      else setLogout('logoutLocalUnconfirmed')
    } catch {
      setLogout('logoutError')
    } finally { actionBusy.current=false }
  }

  async function startAccountReauth() {
    if (actionBusy.current || session.role!=='student' || !session.accountCleanup) return
    actionBusy.current=true
    const identity=session.identity
    hideWorkspace()
    setReauth('deleteReauthStarting')
    try {
      const binding=await beginDeleteReauth(identity)
      const {authClient}=await import('./client.js')
      const {data,error}=await authClient(authConfig).auth.getSession()
      if (error || !sameSessionScope(identity,sessionScope(data.session)) || logoutPending(authConfig))
        throw new Error('Session changed')
      await startGoogleFlow(settingsPath,binding)
    } catch {
      clearPendingSignIn()
      cancelDeleteReview()
      setReauth('deleteReauthFailed')
    } finally { actionBusy.current=false }
  }

  async function finishDeletion(receipt) {
    if (actionBusy.current) return
    actionBusy.current=true
    // The accepted server receipt is shown outside the verified app. It
    // records a pending erasure, not completion. The old session is revoked.
    fenceLogout()
    setDeletionReceipt(receipt)
    setLogout('signingOut')
    try {
      const {clearLocalSession}=await import('./client.js')
      await clearLocalSession(authConfig,cleanupIdentity.current)
      setLogoutPending(authConfig,false)
      setLogout('')
    } catch { setLogout('logoutError') }
    finally { actionBusy.current=false }
  }

  if (deletionReceipt) return <Card narrow>
    <h1>{t('deleteAccount')}</h1>
    <p role="status">{t('requestPending')} <code>{deletionReceipt}</code></p>
    {logout && <p role="alert">{t(logout)}</p>}
    {logout==='logoutError' && <Action onClick={()=>finishDeletion(deletionReceipt)}>{t('retry')}</Action>}
    {!logout && <Action href="/signin">{t('signin')}</Action>}
  </Card>

  if (logout) return <Card narrow>
    <h1>{t('personal')}</h1>
    <p role="status">{t(logout)}</p>
    <div className="sc-actions">
      {logout==='logoutError' && <Action onClick={signOut}>{t('retry')}</Action>}
      {['logoutError','logoutLocalUnconfirmed'].includes(logout) && <Action href="/signin">{t('signin')}</Action>}
    </div>
  </Card>

  if (reauth) return <Card narrow>
    <h1>{t('deleteAccount')}</h1>
    <p role="status">{t(reauth)}</p>
    {reauth==='deleteReauthFailed' && <Action href={settingsPath}>{t('settings')}</Action>}
  </Card>

  const course = route.id === 'course' ? route.params.id : route.id === 'thread' ? route.params.courseId : null
  const withDraft = content => (course || route.id === 'courses') && session.uploadScope && useService
    ? <CourseUploadDraft key={session.uploadScope + ':' + course} accessSignal={session.accessSignal}
        handoff={session.handoff} courseId={course}>{content}</CourseUploadDraft>
    : content
  if (access===authState.loading) return withDraft(<p className="sc-pending" role="status">{t(access)}</p>)
  if (access===authState.adultPending) return <AdultAttestation
    key={session.acceptAdultAttestation ? 'adult-pending' : 'adult-unavailable'}
    {...{session,t,signOut}} recheck={()=>setAttempt(n=>n+1)}/>
  if (access !== authState.verified) return <Card narrow>
    <h1>{t('personal')}</h1>
    <p role="status" className="sc-warm">{t(access)}</p>
    <div className="sc-actions">
      {authConfig && [authState.signedOut,authState.denied].includes(access) &&
        <Action href={signIn}>{t('signin')}</Action>}
      {access === authState.unavailable && <Action onClick={()=>setAttempt(attempt+1)}>{t('retry')}</Action>}
      {hasSession && <Action onClick={signOut}>{t('logout')}</Action>}
      {access===authState.denied && role && route.id==='admin' && <Action href="/app/courses">{t('backCourses')}</Action>}
      <Action href="/demo" primary>{t('demo')}</Action>
    </div>
  </Card>

  const compact = {admin:'reportLink', settings:'preferencesLink'}
  const active = ['course','thread'].includes(route.id) ? 'courses' : route.id
  const workspace = session.call && session.consentGranted
  return withDraft(<div ref={privateContent} className="sc-rail">
    <aside>
      <nav aria-label={t('workspace')}>
        {['courses','deadlines',...(role==='admin'?['admin']:[]),'settings'].map(id=>
          <Action key={id} aria-current={active===id?'page':undefined} href={v2Routes[id].path}>
            <Glyph n={id==='admin'?'read':id}/><span className="sc-full">{t(headings[id])}</span>
            <span className="sc-compact">{t(compact[id] ?? headings[id])}</span>
          </Action>)}
        {workspace && <a className="sc-identity" href={v2Routes.profile.path} aria-label={t('profile')}
          aria-current={route.id === 'profile' ? 'page' : undefined}>
          <Glyph n="person"/>
          <span>{t('profile')}<strong dir="auto">{session.nameSource === 'default' ? t('student') : displayName}</strong></span>
        </a>}
        {workspace && needsServicePage(route.id) && route.id!=='settings' &&
          <Action className="sc-rail-logout" aria-label={t('logout')} title={t('logout')} onClick={signOut}>
            <Glyph n="exit"/><span>{t('logout')}</span>
          </Action>}
        <a className="sc-privacy-link" href="/privacy">{t('privacy')}</a>
      </nav>
    </aside>
    <div className="sc-content">
    {session.call && needsServicePage(route.id)
      ? <React.Suspense fallback={<p role="status">{t('authChecking')}</p>}>
        <ServicePage {...{session,authConfig,route,t,locale,signOut,startAccountReauth,finishDeletion}}
          recheck={()=>setAttempt(n=>n+1)}/>
      </React.Suspense>
      : route.id === 'missing' ? <Card><h1>{t('routeMissing')}</h1>
        <Action href="/app/courses" primary>{t('backCourses')}</Action></Card>
      : <Card>
      <h1>{t(headings[route.id])}</h1>
      <p role="status">{t('workspaceConnected')}</p>
      {(displayName || email) && <div>
        {displayName && <p dir="auto"><strong>{displayName}</strong></p>}
        {email && <p dir="auto">{email}</p>}
      </div>}
      {route.id !== 'settings' && <p>{t('contentHold')}</p>}
      <Action onClick={signOut}>{t('logout')}</Action>
    </Card>}
    </div>
  </div>)
}

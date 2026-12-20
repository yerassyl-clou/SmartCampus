import React, { useEffect, useRef, useState } from 'react'
import { allowedReturn, v2Routes } from '../../app/v2Routes.js'
import { Glyph } from '../../app/Glyph.jsx'
import { Action, Card } from '../../app/components.jsx'
import { authState, readAuthConfig } from './config.js'
import { callbackError, callbackPath, clearPendingSignIn, rememberSignIn } from './oauth.js'

import { openWorkspaceSession } from './verifiedWorkspace.js'
const ServicePage = React.lazy(() => import('./ServicePage.jsx'))

export const authConfig = readAuthConfig(import.meta.env)

const useService = import.meta.env.VITE_SMARTCAMPUS_WORKSPACE_SERVICE === '1' &&
  !!authConfig && (!authConfig.apiOrigin || authConfig.apiOrigin === location.origin)

export function SignIn({ t }) {
  const [state, setState] = useState('')
  async function start() {
    setState(authState.loading)
    const next = allowedReturn(new URLSearchParams(location.search).get('next'))
    try {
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
      rememberSignIn(data.flowId, next)
      location.assign(url)
    } catch {
      clearPendingSignIn()
      setState(authState.failed)
    }
  }
  return <Card narrow>
    <h1>{t('signin')}</h1>
    {authConfig ? <>
      <p>{t(import.meta.env.VITE_WORKSPACE_ORIGIN === 'https://smartcampus.live' ? 'studentSignIn' : 'signIntro')}</p>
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

export function AuthCallback({ t, callback }) {
  const initial = callbackState(callback)
  const [result, setResult] = useState(initial)
  const exchange = useRef(null)
  useEffect(() => {
    if (initial !== authState.loading) return
    const {code, flowId, next} = callback
    const controller = new AbortController()
    async function finish() {
      try {
        const {authClient, verifySession} = await import('./client.js')
        if (controller.signal.aborted) return
        const {auth} = authClient(authConfig)
        exchange.current ??= auth.exchangeCodeForSession(code, {flowId})
        const {data, error} = await exchange.current
        if (controller.signal.aborted) return
        if (error) {
          setResult(callbackError(error.code))
          return
        }
        const verified = await verifySession(authConfig, data.session, controller.signal)
        if (controller.signal.aborted) return
        if (verified.state === authState.verified) {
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
  }, [callback, initial])
  const retry = result === authState.unavailable ? callback.next :
    '/signin?next=' + encodeURIComponent(allowedReturn(callback.next))
  return <Card narrow>
    <h1>{t('signin')}</h1>
    <p role="status">{t(result)}</p>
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

function useEligibility(attempt) {
  const [result,setResult] = useState({state:authConfig ? authState.loading : authState.held})
  useEffect(() => {
    if (!authConfig) return
    let current
    let verified
    let subscription
    let active = true
    const verify = async (session,verifySession) => {
      current?.abort()
      if (verified?.accessToken !== session?.access_token) verified = undefined
      const controller = new AbortController()
      current = controller
      if (active) setResult({state:authState.loading})
      const next = useService
        ? await openWorkspaceSession(authConfig, session, {
          signal: controller.signal,
          onAccessDenied(reason) {
            if (!controller.signal.aborted && active) {
              controller.abort()
              verified = undefined
              if (reason === 'consent_required') void verify(session,verifySession)
              else setResult({state:authState.denied,hasSession:true})
            }
          },
        }).then(result => ({
          ...result, hasSession: !!session, accessToken: result.call ? session.access_token : undefined,
        })).catch(() => ({state:authState.unavailable,hasSession:!!session}))
        : await verifySession(authConfig,session,controller.signal)
      if (!active || controller.signal.aborted) return
      // A tab returning to the foreground unmounts the private UI while access
      // is checked. Only the same verified session may recover unsent text.
      if (next.state === authState.verified && next.accessToken && next.consentGranted) {
        const sameScope = verified?.role === next.role && verified.noticeVersion === next.noticeVersion
        next.draftRef = sameScope ? verified.draftRef : React.createRef()
        next.paneRef = sameScope ? verified.paneRef : React.createRef()
        verified = next
      } else {
        verified = undefined
      }
      setResult(next)
    }
    import('./client.js').then(({authClient,verifySession}) => {
      if (!active) return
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
    return () => {
      active = false
      current?.abort()
      subscription?.unsubscribe()
    }
  }, [attempt])
  function updateName({display_name, name_source}) {
    setResult(current => current.call === result.call
      ? {...current, displayName:display_name, nameSource:name_source} : current)
  }
  return {...result, updateName}
}

export function ProtectedPage({ route, t, locale }) {
  const [attempt,setAttempt] = useState(0)
  const [logout,setLogout] = useState('')
  const session = useEligibility(attempt)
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

  async function signOut() {
    setLogout('signingOut')
    try {
      const {revokeSession} = await import('./client.js')
      await revokeSession(authConfig)
      clearPendingSignIn()
      location.replace('/signin')
    } catch {
      setLogout('logoutError')
    }
  }

  if (logout) return <Card narrow>
    <h1>{t('personal')}</h1>
    <p role="status">{t(logout)}</p>
    {logout==='logoutError' && <Action onClick={signOut}>{t('retry')}</Action>}
  </Card>

  if (access===authState.loading) return <p className="sc-pending" role="status">{t(access)}</p>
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
  return <div ref={privateContent} className="sc-rail">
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
        <a className="sc-privacy-link" href="/privacy">{t('privacy')}</a>
      </nav>
    </aside>
    <div className="sc-content">
    {session.call && ['courses','course','deadlines','thread','admin','settings','profile'].includes(route.id)
      ? <React.Suspense fallback={<p role="status">{t('authChecking')}</p>}>
        <ServicePage {...{session,authConfig,route,t,locale,signOut}} recheck={()=>setAttempt(n=>n+1)}/>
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
  </div>
}

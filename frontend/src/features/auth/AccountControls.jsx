import React, { useEffect, useRef, useState } from 'react'
import { Glyph } from '../../app/Glyph.jsx'
import { Action, Card } from '../../app/components.jsx'
import { requireWorkspaceUuid } from './verifiedWorkspace.js'
import {
  cancelDeleteReview, clearDeleteAttempt, markDeleteAttempt, readDeleteAttempt, readDeleteReview,
} from './accountLifecycle.js'

const AIPrivacyCenter=React.lazy(()=>import('./AIPrivacyCenter.jsx'))

// The same narrow control is also available before basic workspace consent,
// provided the server advertises the independent account-cleanup capability.
// It never loads courses, files, history or recipient controls on that screen.
export function AccountRemoval({session,t,startAccountReauth,finishDeletion}) {
  const enabled=session.role==='student' && session.accountCleanup===true
  const scope=session.identity
  const dialog=useRef(null)
  const heading=useRef(null)
  const busy=useRef(false)
  const [review,setReview]=useState(null)
  const [checking,setChecking]=useState(true)
  const [attempted,setAttempted]=useState(false)
  const [understood,setUnderstood]=useState(false)
  const [pending,setPending]=useState(false)
  const [error,setError]=useState('')
  useEffect(()=>{
    let active=true
    if (!scope) { setChecking(false);return }
    Promise.all([enabled ? readDeleteReview(scope) : null,readDeleteAttempt(scope)]).then(([next,attempt])=>{
      if (!active) return
      setAttempted(!!attempt)
      setReview(attempt ? null : next)
      setChecking(false)
      if (next && !attempt) heading.current?.focus()
    }).catch(()=>{
      if (active) {setChecking(false);setError('deleteReauthFailed')}
    })
    return ()=>{active=false}
  },[enabled,scope])

  function closeReview() {
    cancelDeleteReview()
    setReview(null);setUnderstood(false);setError('')
  }
  function start() {
    if (typeof startAccountReauth!=='function') return
    dialog.current?.close()
    startAccountReauth()
  }
  async function submit(event) {
    event.preventDefault()
    if (busy.current || !understood || !review || attempted || !enabled ||
        typeof finishDeletion!=='function') return
    busy.current=true;setPending(true);setError('')
    try {
      if (!await markDeleteAttempt(scope,review)) {
        closeReview();setError('deleteReauthExpired')
        busy.current=false;setPending(false)
        return
      }
    } catch {
      closeReview();setError('deleteReauthFailed')
      busy.current=false;setPending(false)
      return
    }
    try {
      const {data}=await session.call('DELETE','/account',{
        body:{confirm:true},idempotencyKey:review.key,
      })
      if (data?.status!=='pending') throw new Error('Receipt not confirmed')
      const receipt=requireWorkspaceUuid(data.receipt_id)
      clearDeleteAttempt(review)
      closeReview()
      // Do not display success here: the server still has a durable pending
      // request. The parent fences the workspace and clears local credentials.
      await finishDeletion(receipt)
    } catch (problem) {
      // These exact gate responses are a known preflight refusal. Only a
      // deliberate action can retry; no second write follows an unknown ACK.
      if (problem?.status===409 && problem.code==='account_cleanup_busy') {
        clearDeleteAttempt(review);setError('deleteBusy')
      } else if (problem?.status===503 && problem.code==='cleanup_unavailable') {
        clearDeleteAttempt(review);setError('deleteUnavailable')
      } else if (problem?.status===403 && problem.code==='reauthentication_required') {
        clearDeleteAttempt(review);closeReview();setError('deleteReauthExpired')
      } else {
        cancelDeleteReview();setReview(null);setUnderstood(false)
        setAttempted(true);setError('deleteUnknown')
      }
    } finally {
      busy.current=false;setPending(false)
    }
  }
  if (session.role!=='student') return null
  return <section className="sc-account-removal" aria-labelledby="account-removal-heading">
    <h2 id="account-removal-heading" ref={heading} tabIndex="-1">{t('deleteAccount')}</h2>
    <p>{t('removeEffect')}</p>
    <p>{t('deleteRetained')}</p>
    {attempted ? <>
      <p role="alert">{t('deleteUnknown')}</p>
      <p>{t('deleteOperatorRequest')}</p>
    </> : !enabled ? <>
      <p className="sc-muted">{t('accountHold')}</p>
      <p>{t('deleteOperatorRequest')}</p>
    </> : review ? <form onSubmit={submit} aria-busy={pending}>
      <p role="status">{t('deleteReauthReady')}</p>
      <label className="sc-delete-affirmation"><input type="checkbox" checked={understood} disabled={pending}
        onChange={event=>setUnderstood(event.target.checked)}/>{t('deleteAffirmation')}</label>
      {error && <p role="alert">{t(error)}</p>}
      <div className="sc-actions">
        <Action disabled={pending} onClick={closeReview}>{t('cancel')}</Action>
        <Action type="submit" className="sc-danger" disabled={!understood || pending}>
          {t(pending?'deleting':'deleteFinal')}
        </Action>
      </div>
    </form> : <>
      {error && <p role="alert">{t(error)}</p>}
      <Action className="sc-danger" disabled={checking || pending || !scope || typeof startAccountReauth!=='function'}
        onClick={()=>{setError('');dialog.current.showModal();dialog.current.querySelector('button').focus()}}>
        {t('deleteAccount')}
      </Action>
      <dialog ref={dialog} className="sc-dialog" aria-labelledby="delete-reauth-heading">
        <h2 id="delete-reauth-heading">{t('deleteAccount')}</h2>
        <p>{t('removeEffect')}</p>
        <p>{t('deleteRetained')}</p>
        <p>{t('deleteReauthInfo')}</p>
        <div className="sc-actions">
          <Action onClick={()=>dialog.current.close()}>{t('cancel')}</Action>
          <Action primary onClick={start}>{t('deleteReauthGoogle')}</Action>
        </div>
      </dialog>
    </>}
  </section>
}

export default function AccountControls({ session, t, locale, signOut, recheck, startAccountReauth, finishDeletion }) {
  const { call, noticeVersion } = session
  const dialog = useRef(null)
  const key = useRef(null)
  const busy = useRef(false)
  const [pending, setPending] = useState(false)
  const [failed, setFailed] = useState(false)

  function ask() {
    setFailed(false)
    dialog.current.showModal()
    dialog.current.querySelector('button').focus()
  }

  async function confirm(event) {
    event.preventDefault()
    if (busy.current) return
    busy.current = true
    setPending(true)
    setFailed(false)
    try {
      const { data } = await call('POST', '/session/consent', {
        body:{accepted:false,notice_version:noticeVersion},idempotencyKey:key.current??=crypto.randomUUID(),
      })
      if (data?.accepted!==false) throw new Error('consent')
      dialog.current.close()
      recheck()
    } catch {
      setFailed(true)
    } finally {
      busy.current=false
      setPending(false)
    }
  }

  return <Card className="sc-settings">
    <h1>{t('settings')}</h1>
    <div className="sc-between">
      <strong>{t('accountData')}</strong>
      <Action disabled={pending} onClick={signOut}><Glyph n="exit"/>{t('logout')}</Action>
    </div>
    <section><h2>{t('notice')} {noticeVersion}</h2>
      <p>{t('consentInfo')}</p>
      <p>{t('dataControls')}</p>
      <p><a href="/privacy">{t('privacy')}</a></p>
      <Action disabled={pending} onClick={ask}>{t('withdrawConsent')}</Action>
    </section>
    <React.Suspense fallback={<p role="status">{t('loading')}</p>}><AIPrivacyCenter call={call} locale={locale}/></React.Suspense>
    <AccountRemoval {...{session,t,startAccountReauth,finishDeletion}}/>
    <dialog ref={dialog} className="sc-dialog" aria-labelledby="control-heading"
      onCancel={e=>{if (busy.current) e.preventDefault()}}>
      <form onSubmit={confirm}>
        <h2 id="control-heading">{t('withdrawConsent')}</h2>
        <p>{t('withdrawEffect')}</p>
        {failed && <p role="alert">{t('controlFailed')}</p>}
        <div className="sc-actions">
          <Action disabled={pending} onClick={()=>dialog.current.close()}>{t('close')}</Action>
          <Action type="submit" primary disabled={pending}>{t('confirm')}</Action>
        </div>
      </form>
    </dialog>
  </Card>
}

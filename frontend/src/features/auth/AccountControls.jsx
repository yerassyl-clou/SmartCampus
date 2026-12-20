import React, { useRef, useState } from 'react'
import { Action, Card } from '../../app/components.jsx'
import { requireWorkspaceUuid } from './verifiedWorkspace.js'

export default function AccountControls({ session, t, signOut, recheck }) {
  const { call, noticeVersion, accountCleanup, role } = session
  const dialog = useRef(null)
  const keys = useRef({})
  const busy = useRef(false)
  const [choice, setChoice] = useState(null)
  const [pending, setPending] = useState(false)
  const [failed, setFailed] = useState(false)
  const [receipt, setReceipt] = useState(null)

  function ask(action) {
    setChoice(action)
    setFailed(false)
    dialog.current.showModal()
  }

  async function confirm(event) {
    event.preventDefault()
    if (busy.current || !choice) return
    busy.current = true
    setPending(true)
    setFailed(false)
    try {
      const idempotencyKey = keys.current[choice] ??= crypto.randomUUID()
      if (choice === 'withdrawConsent') {
        const { data } = await call('POST', '/session/consent', {
          body: { accepted: false, notice_version: noticeVersion }, idempotencyKey,
        })
        if (data?.accepted !== false) throw new Error('consent')
        dialog.current.close()
        recheck()
      } else if (choice === 'deleteAccount' && accountCleanup && role === 'student') {
        const { data } = await call('DELETE', '/account', { body: { confirm: true }, idempotencyKey })
        if (data?.status !== 'pending') throw new Error('receipt')
        setReceipt(requireWorkspaceUuid(data.receipt_id))
        dialog.current.close()
      }
    } catch {
      setFailed(true)
    } finally {
      busy.current = false
      setPending(false)
    }
  }

  return <Card narrow>
    <h1>{t('settings')}</h1>
    {receipt ? <p role="status">{t('requestPending')} <code>{receipt}</code></p> : <>
      <h2>{t('notice')} {noticeVersion}</h2>
      <p>{t('consentInfo')}</p>
      <p>{t('dataControls')}</p>
      <p><a href="/privacy">{t('privacy')}</a></p>
      <div className="sc-actions">
        <Action disabled={pending} onClick={() => ask('withdrawConsent')}>{t('withdrawConsent')}</Action>
        {accountCleanup && role === 'student' &&
          <Action disabled={pending} onClick={() => ask('deleteAccount')}>{t('deleteAccount')}</Action>}
      </div>
      {role === 'student' && !accountCleanup && <p className="sc-muted">{t('accountHold')}</p>}
    </>}
    <Action disabled={pending} onClick={signOut}>{t('logout')}</Action>
    <dialog ref={dialog} className="sc-dialog" aria-labelledby="control-heading"
      onCancel={e => { if (busy.current) e.preventDefault() }}>
      <form onSubmit={confirm}>
        <h2 id="control-heading">{choice && t(choice)}</h2>
        <p>{t(choice === 'deleteAccount' ? 'removeEffect' : 'withdrawEffect')}</p>
        {failed && <p role="alert">{t('controlFailed')}</p>}
        <div className="sc-actions">
          <Action disabled={pending} onClick={() => dialog.current.close()}>{t('close')}</Action>
          <Action type="submit" primary disabled={pending}>{t('confirm')}</Action>
        </div>
      </form>
    </dialog>
  </Card>
}

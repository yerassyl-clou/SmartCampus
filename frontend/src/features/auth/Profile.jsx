import React, { useState } from 'react'
import { Action, Card } from '../../app/components.jsx'
import { Glyph } from '../../app/Glyph.jsx'

function initials(name) {
  const words = name.split(/\s+/u)
  const parts = words.length > 1 ? [words[0], words.at(-1)] : words
  return parts.map(word => Array.from(word)[0]).join('').toLocaleUpperCase()
}

export default function Profile({ session, t }) {
  const name = session.nameSource === 'default' ? t('student') : session.displayName
  const [draft, setDraft] = useState(null)
  const [status, setStatus] = useState('')
  const value = draft ?? name
  const pending = status === 'nameSaving'
  const failed = status === 'nameInvalid' || status === 'nameFailed'

  async function save(next) {
    if (pending) return
    if (next !== null && (!next.trim() || Array.from(next.trim()).length > 80)) {
      setStatus('nameInvalid')
      return
    }
    setStatus('nameSaving')
    try {
      const { data } = await session.call('PATCH', '/profile', {
        body: { display_name: next }, idempotencyKey: crypto.randomUUID(),
      })
      if (!data?.display_name || !data.name_source) throw new Error('profile')
      session.updateName(data)
      setDraft(null)
      setStatus(next === null ? 'nameReset' : 'nameSaved')
    } catch (error) {
      setStatus(error.status === 422 ? 'nameInvalid' : 'nameFailed')
    }
  }

  return <Card className="sc-profile">
    <h1>{t('profile')}</h1>
    <div className="sc-profile-summary">
      <span aria-hidden="true">{initials(name)}</span>
      <div><h2 dir="auto">{name}</h2>
        <div><small>{t('email')}</small> <bdi>{session.email}</bdi></div>
        <div><small>{t('signInMethod')}</small> Google</div>
      </div>
    </div>
    <form aria-busy={pending} onSubmit={event => { event.preventDefault(); save(value) }}>
      <label htmlFor="display-name">{t('displayName')}</label>
      <input id="display-name" dir="auto" autoComplete="off" disabled={pending} value={value}
        aria-describedby={failed ? "name-info name-error" : "name-info"} aria-invalid={status === 'nameInvalid'}
        onChange={event => { setDraft(event.target.value); setStatus('') }}/>
      {failed && <p id="name-error" role="alert">{t(status)}</p>}
      <p id="name-info" className="sc-muted">{t('nameInfo')}</p>
      <div className="sc-actions">
        <Action className="sc-save" type="submit" primary disabled={pending || value === name}
          data-saved={status==='nameSaved'}>
          {status==='nameSaved' && <Glyph n="check"/>}
          {t(pending?'nameSaving':status==='nameSaved'?'savedLabel':'save')}
        </Action>
        {draft!==null && <Action disabled={pending} onClick={() => { setDraft(null); setStatus('') }}>{t('cancel')}</Action>}
      </div>
      <span className={status==='nameReset' ? '' : 'sc-sr'} role="status" aria-live="polite">
        {!failed && status && t(status)}
      </span>
      {session.nameSource === 'manual' &&
        <Action disabled={pending} onClick={() => save(null)}>{t('resetName')}</Action>}
    </form>

  </Card>
}

import React, {useEffect, useId, useRef, useState} from 'react'
import {Action} from '../../app/components.jsx'

export default function WorkspaceDialog({spec, dismiss, t, fallbackFocus}) {
  const dialog = useRef(null)
  const submitting = useRef(false)
  const [pending, setPending] = useState(false)
  const title = useId()
  const [error, setError] = useState('')
  useEffect(() => {
    const element = dialog.current
    element.showModal()
    return () => {
      element.close()
      requestAnimationFrame(() => {
        const target = spec.trigger?.isConnected && !spec.trigger.disabled ? spec.trigger : fallbackFocus.current
        target?.focus()
      })
    }
  }, [spec, fallbackFocus])

  function finish(problem) {
    if (problem) setError(problem)
    else dismiss()
  }

  function submit(event) {
    event.preventDefault()
    if (submitting.current) return
    const problem = spec.submit(new FormData(event.currentTarget))
    if (!problem?.then) return finish(problem)
    submitting.current = true
    setError('')
    setPending(true)
    problem.then(finish, () => setError('serviceSaveError')).finally(() => {
      submitting.current = false
      setPending(false)
    })
  }

  return <dialog ref={dialog} className={'sc-dialog' + (spec.source ? ' sc-source-drawer' : '')}
    aria-labelledby={title} onCancel={event => { event.preventDefault(); if (!submitting.current) dismiss() }}>
    <h2 id={title}>{spec.title}</h2>
    {spec.text && <p>{spec.text}</p>}
    {spec.source ? <>
      <p className="sc-muted">{spec.source.locator ?? (spec.source.name + ' · ' + t(spec.source.status))}</p>
      {spec.source.excerpt ? <blockquote lang={spec.source.locator ? undefined : 'en'}>{spec.source.excerpt}</blockquote>
        : <p>{t('noExcerpt')}</p>}
      <Action autoFocus onClick={dismiss}>{t('close')}</Action>
    </> : <form className="sc-work-form" onSubmit={submit} aria-busy={pending || undefined}>
      {spec.fields?.map((field, index) => <label key={field.name}>
        {field.label}
        {field.options ? <select name={field.name} defaultValue={field.value} autoFocus={index === 0} required disabled={pending}>
          {field.options.map(option => <option key={option.id} value={option.id}>{option.name}</option>)}
        </select> : <input name={field.name} type={field.type ?? 'text'} defaultValue={field.value}
          autoFocus={index === 0} required disabled={pending} aria-invalid={error ? true : undefined}/>}
      </label>)}
      {error && <p role="alert" className="sc-error">{t(error)}</p>}
      <div className="sc-actions">
        <Action autoFocus={!spec.fields?.length} onClick={dismiss} disabled={pending}>{t('cancel')}</Action>
        <button className="sc-action sc-primary" type="submit" disabled={pending}>{spec.action ?? t('save')}</button>
      </div>
    </form>}
  </dialog>
}

import React, {useEffect, useRef, useState} from 'react'
import {Action} from '../../app/components.jsx'
import {useUploadDraft} from '../documents/UploadDraft.jsx'
import {FileFields} from '../documents/ServiceUpload.jsx'

export default function NewCourse({t, client, validate, trigger}) {
  const {creation, handoff, name, setName, file, syllabus, problem, setDialog, clear,
    accessSignal, verified} = useUploadDraft()
  const dialog = useRef(null)
  const busy = useRef(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(creation.current ? 'serviceRetrySame' : '')
  useEffect(() => {
    const node = dialog.current
    node.showModal()
    return () => node.close()
  }, [])

  function dismiss() {
    if (busy.current) return
    clear()
    setName(creation.current?.name ?? null)
    setDialog(false)
    requestAnimationFrame(()=>trigger.current?.focus())
  }

  async function submit(event) {
    event.preventDefault()
    if (!verified() || busy.current || problem) return
    const value = name.trim().normalize('NFC')
    if (!value || [...value].length > 80) {
      setError('invalidName')
      dialog.current.querySelector('[name=name]').focus()
      return
    }
    if (creation.current && creation.current.name !== value) return setError('serviceRetrySame')
    creation.current ??= {name:value, key:crypto.randomUUID()}
    busy.current = true
    setPending(true)
    setError('')
    try {
      const result = await client.createCourse({name:value}, {signal:accessSignal,idempotencyKey:creation.current.key})
      accessSignal.throwIfAborted()
      const {id} = validate(result.data)
      if (file) handoff.current = {courseId:id, file, syllabus}
      history.pushState(null, '', '/app/courses/' + id)
      window.dispatchEvent(new PopStateEvent('popstate'))
    } catch (error) {
      if (!verified()) return
      const rejected = error.status >= 400 && error.status < 500 && error.status !== 408
      if (rejected) creation.current = null
      setError(error.code === 'course_limit' ? 'courseLimit' : error.status === 422 ? 'invalidName' : 'serviceSaveError')
      busy.current = false
      setPending(false)
    }
  }

  return <dialog className="sc-dialog sc-new" ref={dialog} aria-labelledby="course-title"
    onCancel={event=>{event.preventDefault(); dismiss()}}>
    <h2 id="course-title">{t('newCourse')}</h2>
    <p className="sc-muted">{t('introFile')}</p>
    <form onSubmit={submit} aria-busy={pending}>
      <FileFields {...{t,pending}} creating/>
      <label className="sc-course-name">{t('courseName')}
        <input name="name" dir="auto" value={name} disabled={pending} aria-invalid={error==='invalidName'}
          onChange={event=>{setName(event.target.value); setError('')}}/>
      </label>
      <footer>
        {error && <p role="alert" className="sc-error">{t(error)}</p>}
        <div className="sc-actions">
          <Action onClick={dismiss} disabled={pending}>{t('cancel')}</Action>
          <Action primary type="submit" disabled={pending || !!problem}>{t(pending?'loading':file || problem?'createUpload':'createEmpty')}</Action>
        </div>
      </footer>
    </form>
  </dialog>
}

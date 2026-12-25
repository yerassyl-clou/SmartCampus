import React, { useMemo, useRef, useState } from 'react'
import { Action, Card } from '../../app/components.jsx'
import { loadCourseChat, loadServiceAdmin } from './serviceBundles.js'
import ServiceWorkspace from '../courses/ServiceWorkspace.jsx'
import Profile from './Profile.jsx'
import AccountControls, { AccountRemoval } from './AccountControls.jsx'
import { workspaceClient } from '../courses/workspaceClient.js'
import { phase2AxForgePreview, phase2GroqPreview } from '../../app/v2Routes.js'
import { GroqPreviewCanary } from '../qa/GroqPreviewCanary.jsx'
import { AxForgePreviewCanary } from '../qa/AxForgePreviewCanary.jsx'

const CourseChat = React.lazy(loadCourseChat)
const AdminReport = React.lazy(loadServiceAdmin)

function Consent({ session, t, signOut, recheck, startAccountReauth, finishDeletion }) {
  const { call, noticeVersion } = session
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(false)
  const intent = useRef(null)
  async function choose(accepted) {
    if (pending || !noticeVersion) return
    if (intent.current?.accepted !== accepted) intent.current = { accepted, key: crypto.randomUUID() }
    setPending(true)
    setError(false)
    try {
      await call('POST', '/session/consent', {
        body: { accepted, notice_version: noticeVersion }, idempotencyKey: intent.current.key,
      })
      if (accepted) recheck()
      else signOut()
    } catch {
      setPending(false)
      setError(true)
    }
  }
  return <Card narrow>
    <h1>{t('notice')} {noticeVersion}</h1>
    <p>{t('consentInfo')}</p>
    <a href="/privacy">{t('privacy')}</a>
    {(error || !noticeVersion) && <p role="alert">{t('consentError')}</p>}
    <div className="sc-actions">
      <Action primary disabled={pending || !noticeVersion} onClick={() => choose(true)}>{t('acceptNotice')}</Action>
      <Action disabled={pending || !noticeVersion} onClick={() => choose(false)}>{t('declineNotice')}</Action>
      <Action disabled={pending} onClick={signOut}>{t('logout')}</Action>
    </div>
    <AccountRemoval {...{session,t,startAccountReauth,finishDeletion}}/>
  </Card>
}

export default function ServicePage({ session, authConfig, route, t, locale, signOut, recheck, startAccountReauth, finishDeletion }) {
  const { call, accessToken, noticeVersion, consentGranted } = session
  const client = useMemo(() => workspaceClient(call), [call])
  if (!consentGranted) return <Consent {...{session,t,signOut,recheck,startAccountReauth,finishDeletion}}/>
  if (route.id === 'groqPreview' && phase2GroqPreview) return <GroqPreviewCanary call={call}/>
  if (route.id === 'axForgePreview' && phase2AxForgePreview) return <AxForgePreviewCanary call={call} locale={locale}/>
  if (route.id === 'profile') return <Profile {...{session,t}}/>
  if (route.id === 'settings') return <AccountControls {...{session,t,locale,signOut,recheck,startAccountReauth,finishDeletion}}/>
  if (route.id === 'admin') return session.role === 'admin' ? <AdminReport {...{call,t,locale}}/> :
    <Card><h1>{t('admin')}</h1><p role="alert">{t('analyticsUnavailable')}</p><Action onClick={signOut}>{t('logout')}</Action></Card>
  const thread = route.id === 'thread'
  const workspaceRoute = thread ? {id:'course',params:{id:route.params.courseId}} : route
  return <ServiceWorkspace route={workspaceRoute} paneRef={session.paneRef} {...{client,locale}}
    translate={t} inspectDocuments
    documentProps={{accessToken,recheck,consentGranted,noticeVersion,
      partialOwner:session.identity?.user,partialThread:thread ? route.params.threadId.toLowerCase() : null}}
    courseContent={(course, options) => <React.Suspense fallback={<p role="status">{t('loading')}</p>}>
      <CourseChat key={session.identity?.user} call={call} courseId={course.id} locale={locale}
        preferenceUser={session.identity?.user} draftRef={session.draftRef} requested={thread ? route.params.threadId.toLowerCase() : null} {...options}/>
    </React.Suspense>}/>
}

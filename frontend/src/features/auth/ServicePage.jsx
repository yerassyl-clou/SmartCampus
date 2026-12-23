import React, { useMemo, useRef, useState } from 'react'
import { Action, Card } from '../../app/components.jsx'
import { AdminReport } from '../admin/AdminReport.jsx'
import * as reporting from '../admin/report.js'
import { CourseChat } from '../chat/WorkspaceChat.jsx'
import { createChatClient } from '../chat/chatClient.js'
import ServiceWorkspace from '../courses/ServiceWorkspace.jsx'
import Profile from './Profile.jsx'
import AccountControls from './AccountControls.jsx'
import { workspaceClient } from '../courses/workspaceClient.js'
import { phase2AxForgePreview, phase2GroqPreview } from '../../app/v2Routes.js'
import { GroqPreviewCanary } from '../qa/GroqPreviewCanary.jsx'
import { AxForgePreviewCanary } from '../qa/AxForgePreviewCanary.jsx'

function Consent({ session, t, signOut, recheck }) {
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
  </Card>
}

export default function ServicePage({ session, authConfig, route, t, locale, signOut, recheck }) {
  const { call, accessToken, noticeVersion, consentGranted } = session
  const client = useMemo(() => workspaceClient(call), [call])
  const chat = useMemo(() => createChatClient(call), [call])
  const source = useMemo(() => route.id === 'admin' && session.role === 'admin' && consentGranted
    ? reporting.createAdminSource(call) : null, [call, route.id, session.role, consentGranted])
  if (!consentGranted) return <Consent {...{session,t,signOut,recheck}}/>
  if (route.id === 'groqPreview' && phase2GroqPreview) return <GroqPreviewCanary call={call}/>
  if (route.id === 'axForgePreview' && phase2AxForgePreview) return session.role==='admin' ?
    <AxForgePreviewCanary call={call} locale={locale}/> : <Card><p role="alert">{t('analyticsUnavailable')}</p></Card>
  if (route.id === 'profile') return <Profile {...{session,t}}/>
  if (route.id === 'settings') return <AccountControls {...{session,t,signOut,recheck}}/>
  if (route.id === 'admin') return source ? <AdminReport {...{source,t,locale}}/> :
    <Card><h1>{t('admin')}</h1><p role="alert">{t('analyticsUnavailable')}</p><Action onClick={signOut}>{t('logout')}</Action></Card>
  const thread = route.id === 'thread'
  const workspaceRoute = thread ? {id:'course',params:{id:route.params.courseId}} : route
  return <ServiceWorkspace route={workspaceRoute} paneRef={session.paneRef} {...{client,locale}}
    translate={t} inspectDocuments
    documentProps={{accessToken,recheck,consentGranted,noticeVersion}}
    courseContent={(course, options) => <CourseChat client={chat} courseId={course.id} locale={locale}
      draftRef={session.draftRef} requested={thread ? route.params.threadId.toLowerCase() : null} {...options}/>}/>
}

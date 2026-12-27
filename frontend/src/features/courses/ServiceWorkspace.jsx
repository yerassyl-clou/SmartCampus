import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import campusImage from '../../assets/campus.webp'
import { Glyph } from '../../app/Glyph.jsx'
import { Action, Card, CourseTabs, Loading, MoreActions } from '../../app/components.jsx'
import { formatDemoDate } from '../demo/syntheticReplay.js'
import { isCalendarDate } from '../../lib/deadlines.js'
import ServiceCourseDocuments from '../documents/ServiceCourseDocuments.jsx'
import WorkspaceDialog from './WorkspaceDialog.jsx'
import { workspaceTranslator } from './workspaceCopy.js'
import {useUploadDraft} from '../documents/UploadDraft.jsx'
import ServiceUpload, {documentTranslator} from '../documents/ServiceUpload.jsx'
import NewCourse from './NewCourse.jsx'
import {gradesEnabled} from '../grades/gradeRoutes.js'
import {gradeCopy} from '../grades/gradeCopy.js'
import './workspace.css'

const GradePlanner = gradesEnabled ? React.lazy(()=>import('../grades/GradePlanner.jsx')) : null

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const deadlineGroups = { overdue: 'overdue', due_today: 'today', upcoming: 'upcoming', completed: 'completed' }

function courseRow(row) {
  if (typeof row?.id !== 'string' || !uuid.test(row.id) || typeof row.name !== 'string') throw new Error('Invalid course')
  return row
}

function deadlineRow(row) {
  if (!uuid.test(row?.id) || !uuid.test(row.course_id) || typeof row.title !== 'string' ||
      !isCalendarDate(row.date) || typeof row.completed !== 'boolean' ||
      !Object.hasOwn(deadlineGroups, row.state) || !['manual', 'document'].includes(row.origin)) {
    throw new Error('Invalid deadline')
  }
  return row
}

function pageData(data, parse) {
  if (!Array.isArray(data?.items) || (data.next_cursor !== null &&
      (typeof data.next_cursor !== 'string' || !data.next_cursor))) throw new Error('Invalid page')
  return { items: data.items.map(parse), next: data.next_cursor }
}

function replaceRow(items, row) {
  return items.some(item => item.id === row.id)
    ? items.map(item => item.id === row.id ? row : item)
    : [...items, row]
}

function saveProblem(error, validationKey) {
  if (error.code === 'course_limit') return 'courseLimit'
  if (error.code === 'invalid-input' || error.status === 422) return validationKey
  return 'serviceSaveError'
}

/** Render a course workspace from an already verified service client. */
export default function ServiceWorkspace(props) {
  const { client, route } = props
  const path = route.id + ':' + (route.params.id ?? '')
  const [scope, setScope] = useState({ client, path, version: 0 })
  if (scope.client !== client || scope.path !== path) {
    setScope({ client, path, version: scope.version + 1 })
    return null
  }
  return <ServiceWorkspaceView key={scope.version} {...props}/>
}

function ServiceWorkspaceView({ client, route, paneRef, locale, translate, inspectDocuments, documentProps, courseContent }) {
  const t = documentTranslator(locale, workspaceTranslator(locale, translate))
  const draft = useUploadDraft()
  const trigger = useRef(null)
  const [revision, refresh] = useState(0)
  const [chatToolbar,setChatToolbar] = useState(null)
  const [hasHistory, setHasHistory] = useState(false)
  const courseId = route.id === 'course' ? route.params.id.toLowerCase() : null
  const listCourses = route.id === 'courses'
  const [fullTitle,setFullTitle] = useState(false)
  const [datesState,setDatesState] = useState('loading')
  const [datesAttempt,retryDates] = useState(0)
  const [materials, setMaterials] = useState(null)
  const [pane,selectPane] = useState(() => courseId && paneRef?.current?.courseId === courseId
    ? paneRef.current.pane : 'chat')
  const [openedGrades,setOpenedGrades]=useState(gradesEnabled && pane==='grades')
  function setPane(value) {
    if (gradesEnabled && value==='grades') setOpenedGrades(true)
    if (value!==pane) cancelToggleFocus()
    if (paneRef && courseId) paneRef.current = {courseId, pane:value}
    if (courseId && value==='deadlines' && pane!=='deadlines') setDatesState('loading')
    selectPane(value)
    if (value==='chat' && materials?.documents?.length===0 && !hasHistory) {
      requestAnimationFrame(()=>document.querySelector('#work-chat [data-document-picker]')?.focus())
    }
  }
  const [snapshot, setSnapshot] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const [problem, setProblem] = useState('')
  const [notice, setNotice] = useState('')
  const [spec, setSpec] = useState(null)
  const [pending, setPending] = useState(false)
  const heading = useRef(null)
  const controller = useRef(null)
  const running = useRef(false)
  const revoked = useRef(false)
  const toggleKey = useRef(new Map())
  const [changing, setChanging] = useState(null)
  const [failedToggle, setFailedToggle] = useState(null)
  const mutations = useRef(new Map())
  const toggleFocus = useRef(null)
  const [focusCommit, commitFocus] = useState(0)

  function cancelToggleFocus(intent = toggleFocus.current) {
    if (!intent) return
    intent.cleanup()
    if (toggleFocus.current===intent) toggleFocus.current=null
  }

  // During the mutation the native disabled button may lose focus, and its
  // row may move to another React section. Restore only that exact control
  // after the settled DOM commit, unless the user navigated elsewhere.
  function rememberToggleFocus(row, origin) {
    cancelToggleFocus()
    const intent={id:row.id,pane,settled:false,cleanup:()=>{}}
    function belongs(target) {
      const toggle=document.getElementById('service-deadline-'+intent.id)
      return target instanceof Node && ((origin!==document.body && origin?.contains(target)) || toggle?.contains(target))
    }
    function onFocus(event) {
      if (event.target!==document.body && !belongs(event.target)) cancelToggleFocus(intent)
    }
    function onPointer(event) {if (!belongs(event.target)) cancelToggleFocus(intent)}
    function onNavigation() {cancelToggleFocus(intent)}
    function onVisibility() {if (document.hidden) cancelToggleFocus(intent)}
    document.addEventListener('focusin',onFocus,true)
    document.addEventListener('pointerdown',onPointer,true)
    document.addEventListener('visibilitychange',onVisibility)
    window.addEventListener('popstate',onNavigation)
    window.addEventListener('blur',onNavigation)
    window.addEventListener('pagehide',onNavigation)
    intent.cleanup=()=>{
      document.removeEventListener('focusin',onFocus,true)
      document.removeEventListener('pointerdown',onPointer,true)
      document.removeEventListener('visibilitychange',onVisibility)
      window.removeEventListener('popstate',onNavigation)
      window.removeEventListener('blur',onNavigation)
      window.removeEventListener('pagehide',onNavigation)
    }
    toggleFocus.current=intent
    return intent
  }

  useLayoutEffect(()=>()=>cancelToggleFocus(),[])
  useLayoutEffect(()=>{
    const intent=toggleFocus.current
    if (!intent?.settled || pending || changing!==null) return
    cancelToggleFocus(intent)
    if (revoked.current || pane!==intent.pane || (courseId && pane!=='deadlines') || !document.hasFocus() || document.activeElement!==document.body) return
    const target=document.getElementById('service-deadline-'+intent.id)
    if (target?.isConnected && !target.disabled && target.closest('#work-deadlines')?.dataset.active==='true' && target.getClientRects().length) target.focus()
  },[focusCommit,pending,changing,pane,courseId])

  const recheck = useRef()
  recheck.current = documentProps?.recheck
  const deny = useCallback(error => {
    if (![401, 403].includes(error.status)) return false
    revoked.current = true
    cancelToggleFocus()
    controller.current?.abort()
    setSnapshot(null)
    setSpec(null)
    setNotice('')
    setPending(false)
    setProblem('denied')
    if (error.status === 403) recheck.current?.()
    return true
  }, [])

  useEffect(() => {
    const load = new AbortController()
    controller.current = load
    const { signal } = load
    setProblem('')
    async function initial() {
      if (listCourses) {
        const response = await client.listCourses({ signal })
        return pageData(response.data, courseRow)
      }
      if (courseId) {
        const course = courseRow((await client.getCourse(courseId, { signal })).data)
        if (course.id !== courseId) throw new Error('Course mismatch')
        // A slow deadline index must not hold up a verified course or a thread deep link.
        return {courses:[course],items:[],next:null}
      }
      const [courseResponse, deadlineResponse] = await Promise.all([
        client.listCourses({ limit: 50, signal }), client.listDeadlines({ signal }),
      ])
      const courses = pageData(courseResponse.data, courseRow).items
      const deadlines = pageData(deadlineResponse.data, deadlineRow)
      return { ...deadlines, courses }
    }
    initial().then(next => {
      if (!signal.aborted) setSnapshot(next)
    }).catch(error => {
      if (!signal.aborted && !deny(error)) {
        setProblem(courseId && (error.status === 404 || error.code === 'invalid-input')
          ? 'missingCourse' : 'serviceLoadError')
      }
    })
    return () => load.abort()
  }, [client, courseId, listCourses, attempt, deny])

  const pendingDates = useRef(null)
  const datesView = useRef(null)
  const loadedCourseId = courseId && snapshot?.courses?.[0]?.id
  useEffect(()=>{
    if (!loadedCourseId || pane!=='deadlines') return
    const scope = new AbortController()
    datesView.current = scope
    const signal = AbortSignal.any([controller.current.signal,scope.signal])
    const changes = new Map()
    pendingDates.current = changes
    setDatesState('loading')
    client.listDeadlines({signal}).then(response=>{
      if (signal.aborted) return
      const page = pageData(response.data,deadlineRow)
      // Only receipts newer than this read take precedence over the server.
      const items = [...changes.values()].reduce(replaceRow, page.items)
      pendingDates.current = null
      setSnapshot(current=>current && { ...current, next:page.next, items })
      setDatesState('ready')
    }).catch(error=>{
      if (signal.aborted) return
      pendingDates.current = null
      if (!deny(error)) setDatesState('error')
    })
    return ()=>{
      scope.abort()
      if (datesView.current === scope) datesView.current = null
      if (pendingDates.current === changes) pendingDates.current = null
    }
  },[client, loadedCourseId, pane, datesAttempt, attempt, deny])

  async function perform(operation, onError) {
    if (running.current || revoked.current) return 'serviceSaveError'
    const { signal } = controller.current
    running.current = true
    setPending(true)
    setProblem('')
    setNotice('')
    try {
      const data = await operation(signal)
      signal.throwIfAborted()
      return data
    } catch (error) {
      if (!signal.aborted && !deny(error)) return onError(error)
      return 'serviceSaveError'
    } finally {
      running.current = false
      if (!signal.aborted) setPending(false)
    }
  }

  async function more() {
    const dateScope = courseId ? datesView.current : null
    if (courseId && (pane!=='deadlines' || datesState!=='ready' || !dateScope || dateScope.signal.aborted)) return
    await perform(async signal => {
      const viewSignal = dateScope ? AbortSignal.any([signal,dateScope.signal]) : signal
      const options = { cursor: snapshot.next, signal:viewSignal }
      const response = listCourses ? await client.listCourses(options) : await client.listDeadlines(options)
      const next = pageData(response.data, listCourses ? courseRow : deadlineRow)
      if (next.next === snapshot.next) throw new Error('Unchanged cursor')
      viewSignal.throwIfAborted()
      setSnapshot(previous => viewSignal.aborted ? previous :
        ({ ...previous, next: next.next, items: next.items.reduce(replaceRow, previous.items) }))
    }, () => { if (!dateScope?.signal.aborted) setProblem('serviceLoadError') })
  }

  function openMutation(event, scopeKey, modal, values, mutate, update, validationKey, message = 'saved') {
    const trigger = event.currentTarget.closest('.sc-more')?.querySelector('button') ?? event.currentTarget
    setSpec({ ...modal, trigger, submit: async form => {
      const fields = values(form)
      const payload = JSON.stringify(fields)
      let operation = mutations.current.get(scopeKey)
      if (operation?.uncertain && operation.payload !== payload) return 'serviceRetrySame'
      if (operation?.payload !== payload) operation = { payload, idempotencyKey: crypto.randomUUID() }
      mutations.current.set(scopeKey, operation)
      return perform(async signal => {
        const response = await mutate(fields, { signal, idempotencyKey: operation.idempotencyKey })
        signal.throwIfAborted()
        update(response.data)
        mutations.current.delete(scopeKey)
        setNotice(message)
      }, error => {
        const localValidation = error.code === 'invalid-input' && error.status === undefined
        operation.uncertain ||= !localValidation && (!error.status || error.status >= 500 || error.code === 'protocol')
        if (!operation.uncertain) mutations.current.delete(scopeKey)
        return saveProblem(error, validationKey)
      })
    } })
  }

  function editCourse(event, row) {
    openMutation(event, 'rename-course:' + row.id, {
      title: t('rename'),
      fields: [{ name: 'name', label: t('courseName'), value: row?.name }],
    }, form => ({ name: form.get('name').trim().normalize('NFC') }),
    (fields, options) => client.renameCourse(row.id, fields, options),
    data => {
      const course = courseRow(data)
      if (course.id !== row.id) throw new Error('Course mismatch')
      setSnapshot(previous => ({ ...previous, courses: [course] }))
    }, 'invalidName')
  }

  function deleteCourse(event, row) {
    openMutation(event, 'delete-course:' + row.id,
      { title: t('deleteCourse'), text: t('confirmCourse'), action: t('deleteCourse') },
      () => null, (_, options) => client.deleteCourse(row.id, options), data => {
        if (data?.status !== 'deleted') throw new Error('Invalid deletion result')
        setSnapshot(null)
        setProblem('missingCourse')
      }, 'serviceSaveError', 'removed')
  }

  function updateDeadline(data) {
    const row = deadlineRow(data)
    pendingDates.current?.set(row.id, row)
    // An edit receipt can confirm a status change whose response was lost.
    toggleKey.current.delete(row.id + ':' + row.completed)
    setFailedToggle(failure => failure?.id === row.id && failure.completed === row.completed ? null : failure)
    setSnapshot(previous => ({ ...previous, items: replaceRow(previous.items, row) }))
  }

  function editDeadline(event, row) {
    const fields = [
      { name: 'title', label: t('title'), value: row?.title },
      { name: 'date', label: t('date'), type: 'date', value: row?.date },
    ]
    if (!courseId && !row) fields.unshift({ name: 'course', label: t('courseName'), options: snapshot.courses })
    openMutation(event, row ? 'edit-deadline:' + row.id : 'new-deadline',
      { title: t(row ? 'editDeadline' : 'newDeadline'), fields },
      form => ({ title: form.get('title').trim(), date: form.get('date'), course: courseId ?? form.get('course') }),
      ({ course, ...values }, options) => row
        ? client.updateDeadline(row.id, values, options) : client.createDeadline(course, values, options),
      updateDeadline, 'invalidDeadline')
  }

  function deleteDeadline(event, row) {
    openMutation(event, 'delete-deadline:' + row.id,
      { title: t('deleteDeadline'), text: t('confirmDeadline'), action: t('deleteDeadline') },
      () => null, (_, options) => client.deleteDeadline(row.id, options), data => {
        if (data?.status !== 'deleted') throw new Error('Invalid deletion result')
        setSnapshot(previous => ({ ...previous, items: previous.items.filter(item => item.id !== row.id) }))
      }, 'invalidDeadline', 'removed')
  }

  async function toggleDeadline(row, completed = !row.completed, origin = document.activeElement) {
    if (running.current || revoked.current) return
    const focusIntent=rememberToggleFocus(row,origin)
    setFailedToggle(null)
    setChanging(row.id)
    const intent = row.id + ':' + completed
    if (!toggleKey.current.has(intent)) toggleKey.current.set(intent, crypto.randomUUID())
    await perform(async signal => {
      const response = await client.updateDeadline(row.id, { completed }, {
        signal, idempotencyKey: toggleKey.current.get(intent),
      })
      signal.throwIfAborted()
      const saved = deadlineRow(response.data)
      if (saved.id !== row.id || saved.course_id !== row.course_id) {
        throw new Error('Unexpected deadline receipt')
      }
      // A replay can return a later edit. Retire the consumed key and show the current state.
      toggleKey.current.delete(intent)
      updateDeadline(saved)
      if (saved.completed !== completed) {
        setFailedToggle({id: row.id, completed, reason: 'deadlineChanged'})
        return
      }
      setNotice('saved')
    }, error => setFailedToggle({ id:row.id, completed, reason:saveProblem(error, 'invalidDeadline') }))
    setChanging(null)
    if (toggleFocus.current===focusIntent) {
      focusIntent.settled=true
      commitFocus(value=>value+1)
    }
  }

  const course = courseId && snapshot?.courses?.[0]
  const upload = course && <ServiceUpload {...documentProps} {...{client,courseId,t,perform,pending}}
    refresh={()=>refresh(n=>n+1)}/>
  const ready = materials?.documents?.filter(row=>row.status==='ready') ?? []
  function ask() {
    setPane('chat')
    requestAnimationFrame(()=>document.getElementById('sc-chat-question')?.focus())
  }
  useEffect(()=>{
    if (!notice) return
    const timeout = setTimeout(()=>setNotice(''), 3200)
    return ()=>clearTimeout(timeout)
  }, [notice])
  const title = course?.name ?? t(problem === 'missingCourse' ? problem : courseId ? 'courseDetails' : route.id)
  const deadlines = !listCourses && snapshot
    ? snapshot.items.filter(row => !courseId || row.course_id === courseId).sort((a, b) => a.date.localeCompare(b.date))
    : []
  const failedRow = failedToggle && deadlines.find(row =>
    row.id === failedToggle.id && row.completed !== failedToggle.completed)
  const coursesById = new Map(snapshot?.courses?.map(row => [row.id, row.name]))

  return <div className={'sc-workspace' + (courseId ? ' sc-study' : '')}>
    <div className="sc-heading">
      {course && pane==='chat' && <Action className="sc-v3-course-back" href="/app/courses"
        aria-label={t('backCourses')} title={t('backCourses')}><Glyph n="back"/></Action>}
      <h1 ref={heading} tabIndex="-1" dir="auto">
        {course && Array.from(title).length > 26 ?
          <button type="button" className="sc-long-title" aria-expanded={fullTitle}
            onClick={()=>setFullTitle(value=>!value)}>
            <span>{title}</span><Glyph n="down"/>
          </button> : title}
      </h1>
      {listCourses && snapshot && <Action primary disabled={pending} onClick={event => {trigger.current=event.currentTarget; draft.setDialog(true)}}>
        <Glyph n="plus"/>{t('newCourse')}
      </Action>}
      {course && <div ref={setChatToolbar} className="sc-v3-course-actions" hidden={pane!=='chat'} />}
      {course && <MoreActions label={t('courseActions')}>
        <Action disabled={pending} onClick={event=>editCourse(event,course)}><Glyph n="edit"/>{t('rename')}</Action>
        <Action className="sc-danger" disabled={pending} onClick={event=>deleteCourse(event,course)}><Glyph n="remove"/>{t('deleteCourse')}</Action>
      </MoreActions>}
      {!courseId && !listCourses && snapshot && !!snapshot.courses.length &&
        <Action primary disabled={pending} onClick={event=>editDeadline(event)}><Glyph n="plus"/>{t('newDeadline')}</Action>}
    </div>
    {problem==='missingCourse' && <Action href="/app/courses">{t('backCourses')}</Action>}
    {problem && problem!=='missingCourse' && <p role="alert" className="sc-error">{t(problem)}</p>}
    {notice && <p className="sc-notice" role="status"><Glyph n="check"/> {t(notice)}</p>}
    {!snapshot && !problem && <Loading>{t('loading')}</Loading>}
    {!snapshot && problem==='serviceLoadError' && <Action onClick={()=>setAttempt(attempt+1)}>{t('retry')}</Action>}
    {snapshot && listCourses && <>
      {draft.dialog && <NewCourse {...{t,client,trigger}} validate={courseRow}/>}
      <img className="sc-echo" src={campusImage} width="2172" height="724" loading="lazy" decoding="async" alt=""/>
      {!snapshot.items.length && <p className="sc-first">{t('emptyCourses')}</p>}
      <div className="sc-course-list">
        {snapshot.items.map(row => <h2 key={row.id}>
          <a href={'/app/courses/' + row.id}><Glyph n="book"/><bdi>{row.name}</bdi></a>
        </h2>)}
      </div>
    </>}
    {course && failedRow && pane !== 'deadlines' &&
      <p role="alert" className="sc-error"><bdi>{failedRow.title}</bdi> · {t(failedToggle.reason)}</p>}
    {course && draft.status==='duplicate' && <p role="status" className="sc-muted">{t('duplicate')}</p>}
    {course && pane==='deadlines' && draft.status && ready.length>0 && !hasHistory &&
      <div className="sc-ready" role="status">{t('ready')}<Action onClick={ask}>{t('askNow')}</Action></div>}
    {course && <CourseTabs value={pane} change={setPane} prefix="work-" t={t}
      extraTab={gradesEnabled?{id:'grades',icon:'edit',label:gradeCopy(locale).tab}:null}/>}
    <div className={course ? 'sc-course-grid' : undefined}>
    {course && gradesEnabled && <div id="work-grades" data-active={pane==='grades'}>
      {openedGrades && <React.Suspense fallback={<Loading>{t('loading')}</Loading>}>
        <GradePlanner key={course.id} {...{client,courseId,locale,deny}} documents={ready}/>
      </React.Suspense>}
    </div>}
    {course && <div id="work-documents" data-active={pane==='documents'}>
      {inspectDocuments && <ServiceCourseDocuments {...documentProps} key={course.id} client={client}
        courseId={course.id} locale={locale} t={t} denied={deny} perform={perform} pending={pending}
        active={pane==='documents'} onMaterials={setMaterials} revision={revision}
        upload={pane==='documents' && upload} ask={ask} hasHistory={hasHistory}
        openSource={(trigger, source) => setSpec({ title:t('source'), trigger, source })}
        openMutation={openMutation} updateDeadline={updateDeadline}
        documentDeclared={()=>refresh(n=>n+1)}
        documentRemoved={()=>{
          draft.setStatus('')
          setMaterials(null)
          setSnapshot(null)
          setAttempt(value=>value+1)
        }}/>}
    </div>}
    {course && <div id="work-chat" data-active={pane==='chat'}>
      {courseContent?.(course,{t,materials,ready,chatToolbar,upload:pane==='chat' && upload,
        openMaterials:()=>setPane('documents'), setHasHistory, retryMaterials:()=>refresh(n=>n+1)})}
    </div>}
    {snapshot && !listCourses && <div id="work-deadlines" data-active={!course || pane==='deadlines'}>
      {courseId && datesState!=='ready' ? (datesState==='loading'
        ? <p role="status">{t('loading')}</p>
        : <><p role="alert">{t('datesFailed')}</p><Action onClick={()=>retryDates(n=>n+1)}>{t('retry')}</Action></>)
        : <Card className="sc-work-pane" id="deadlines">
        {course && <Action primary disabled={pending} onClick={event=>editDeadline(event)}><Glyph n="plus"/>{t('newDeadline')}</Action>}
        {!snapshot.courses.length && <Action href="/app/courses">{t('newCourse')}</Action>}
        {!deadlines.length && !snapshot.next && <p className="sc-work-result sc-muted">{t(courseId ? 'emptyCourseDates' : 'emptyDeadlines')}</p>}
        {!!deadlines.length && <p className="sc-muted">{t('calendarDateOnly')}</p>}
        {Object.entries(deadlineGroups).map(([state,label])=>{
          const rows = deadlines.filter(row=>row.state===state)
          return rows.length > 0 && <section key={state} className="sc-work-result" data-state={state}>
            <h2>{t(label)}</h2>
            <ul className="sc-work-list">
              {rows.map(row=><li key={row.id}>
                <Action className="sc-complete" id={'service-deadline-'+row.id} disabled={pending}
                  aria-label={t(row.completed?'reopen':'complete')+' — '+row.title}
                  title={t(row.completed?'reopen':'complete')} aria-busy={changing === row.id} onClick={event=>toggleDeadline(row,!row.completed,event.currentTarget)}>
                  <span data-checked={changing === row.id ? !row.completed : row.completed}
                    data-changing={changing === row.id}><Glyph n="check"/></span>
                </Action>
                <div><strong dir="auto">{row.title}</strong>
                  {changing === row.id && <span className="sc-sr" role="status">{t('savingDeadline')}</span>}
                  {failedRow === row && <div className="sc-toggle-error" role="alert">
                    {t(failedToggle.reason)}
                    <Action disabled={pending} onClick={event => toggleDeadline(row, failedToggle.completed,event.currentTarget)}>{t('retry')}</Action>
                  </div>}
                  <div className="sc-details">
                    {!courseId && <a href={'/app/courses/'+row.course_id}>{coursesById.get(row.course_id) ?? t('courseDetails')}</a>}
                    <span>{t(row.origin==='document'?'extracted':'manual')}</span>
                  </div>
                </div>
                <time dateTime={row.date}>{formatDemoDate(row.date,locale)}</time>
                <MoreActions label={t('deadlineActions')+' — '+row.title}>
                  <Action disabled={pending} onClick={event=>editDeadline(event,row)}><Glyph n="edit"/>{t('editDeadline')}</Action>
                  <Action className="sc-danger" disabled={pending} onClick={event=>deleteDeadline(event,row)}><Glyph n="remove"/>{t('deleteDeadline')}</Action>
                </MoreActions>
              </li>)}
            </ul>
          </section>
        })}
      </Card>}
      {snapshot.next && (!courseId || datesState==='ready') &&
        <Action disabled={pending} onClick={more}>{t('serviceLoadMore')}</Action>}
    </div>}
    </div>
    {listCourses && snapshot?.next && <Action disabled={pending} onClick={more}>{t('serviceLoadMore')}</Action>}
    {spec && <WorkspaceDialog spec={spec} dismiss={()=>setSpec(null)} t={t} fallbackFocus={heading}/>}
  </div>
}

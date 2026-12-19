import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Glyph } from '../../app/Glyph.jsx'
import { Action, Card } from '../../app/components.jsx'
import { formatDemoDate } from '../demo/syntheticReplay.js'
import ServiceCourseDocuments from '../documents/ServiceCourseDocuments.jsx'
import WorkspaceDialog from './WorkspaceDialog.jsx'
import { workspaceTranslator } from './workspaceCopy.js'
import './workspace.css'

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const deadlineGroups = { overdue: 'overdue', due_today: 'today', upcoming: 'upcoming', completed: 'completed' }

function courseRow(row) {
  if (!uuid.test(row?.id) || typeof row.name !== 'string') throw new Error('Invalid course')
  return row
}

function deadlineRow(row) {
  if (!uuid.test(row?.id) || !uuid.test(row.course_id) || typeof row.title !== 'string' ||
      !/^\d{4}-\d{2}-\d{2}$/.test(row.date) || typeof row.completed !== 'boolean' ||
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

function ServiceWorkspaceView({ client, route, locale, translate, signOut, inspectDocuments, documentProps, conversation, courseContent }) {
  const t = workspaceTranslator(locale, translate)
  const courseId = route.id === 'course' ? route.params.id.toLowerCase() : null
  const listCourses = route.id === 'courses'
  const [pane,setPane] = useState('chat')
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
  const mutations = useRef(new Map())

  const recheck = useRef()
  recheck.current = documentProps?.recheck
  const deny = useCallback(error => {
    if (![401, 403].includes(error.status)) return false
    revoked.current = true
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
      const courses = courseId
        ? [courseRow((await client.getCourse(courseId, { signal })).data)]
        : pageData((await client.listCourses({ limit: 50, signal })).data, courseRow).items
      if (courseId && courses[0].id !== courseId) throw new Error('Course mismatch')
      const deadlines = pageData((await client.listDeadlines({ signal })).data, deadlineRow)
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
    await perform(async signal => {
      const options = { cursor: snapshot.next, signal }
      const response = listCourses ? await client.listCourses(options) : await client.listDeadlines(options)
      const next = pageData(response.data, listCourses ? courseRow : deadlineRow)
      if (next.next === snapshot.next) throw new Error('Unchanged cursor')
      signal.throwIfAborted()
      setSnapshot(previous => ({ ...previous, next: next.next, items: next.items.reduce(replaceRow, previous.items) }))
    }, () => setProblem('serviceLoadError'))
  }

  function openMutation(event, scopeKey, modal, values, mutate, update, validationKey, message = 'saved') {
    setSpec({ ...modal, trigger: event.currentTarget, submit: async form => {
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
    openMutation(event, row ? 'rename-course:' + row.id : 'new-course', {
      title: t(row ? 'rename' : 'newCourse'),
      fields: [{ name: 'name', label: t('courseName'), value: row?.name }],
    }, form => ({ name: form.get('name').trim().normalize('NFC') }),
    (fields, options) => row ? client.renameCourse(row.id, fields, options) : client.createCourse(fields, options),
    data => {
      const course = courseRow(data)
      setSnapshot(previous => listCourses
        ? { ...previous, items: replaceRow(previous.items, course) }
        : { ...previous, courses: [course] })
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

  async function toggleDeadline(row) {
    const intent = row.id + ':' + !row.completed
    if (!toggleKey.current.has(intent)) toggleKey.current.set(intent, crypto.randomUUID())
    await perform(async signal => {
      const response = await client.updateDeadline(row.id, { completed: !row.completed }, {
        signal, idempotencyKey: toggleKey.current.get(intent),
      })
      signal.throwIfAborted()
      updateDeadline(response.data)
      toggleKey.current.delete(intent)
      setNotice('saved')
      requestAnimationFrame(() => document.getElementById('service-deadline-' + row.id)?.focus())
    }, error => setProblem(saveProblem(error, 'invalidDeadline')))
  }

  const course = courseId && snapshot?.courses?.[0]
  const title = course?.name ?? t(problem === 'missingCourse' ? problem : courseId ? 'courseDetails' : route.id)
  const deadlines = !listCourses && snapshot
    ? snapshot.items.filter(row => !courseId || row.course_id === courseId).sort((a, b) => a.date.localeCompare(b.date))
    : []
  const coursesById = new Map(snapshot?.courses?.map(row => [row.id, row.name]))

  return <div className="sc-workspace">

    <div className="sc-heading">
      <div>
        {courseId && <a href="/app/courses">{t('courses')}</a>}
        <h1 ref={heading} tabIndex="-1">{title}</h1>
      </div>
      <div className="sc-actions">
        {listCourses && snapshot && <Action primary disabled={pending} onClick={event => editCourse(event)}>{t('newCourse')}</Action>}
        {course && <>
          <Action disabled={pending} onClick={event => editCourse(event, course)}>{t('rename')}</Action>
          <Action disabled={pending} onClick={event => deleteCourse(event, course)}>{t('deleteCourse')}</Action>
        </>}
        {signOut && <Action onClick={signOut}>{t('logout')}</Action>}
      </div>
    </div>
    {problem && problem !== 'missingCourse' && <p role="alert" className="sc-error">{t(problem)}</p>}
    {notice && <p role="status">{t(notice)}</p>}
    {!snapshot && !problem && <p role="status">{t('authChecking')}</p>}
    {!snapshot && problem === 'serviceLoadError' && <Action onClick={() => setAttempt(attempt + 1)}>{t('retry')}</Action>}
    {snapshot && listCourses && <>
      {!snapshot.items.length && <Card><p>{t('emptyCourses')}</p></Card>}
      <div className="sc-course-list">
        {snapshot.items.map(row => <div className="sc-course-row" key={row.id}>
          <h2><a href={'/app/courses/' + row.id}><span className="sc-book"><Glyph n="book"/></span>{row.name}<Glyph n="next"/></a></h2>
        </div>)}
      </div>
    </>}
    {course && <div className="sc-tabs sc-actions" role="group" aria-label={t('courseDetails')}>
      {['documents','chat','deadlines'].map(id=>
        <Action key={id} aria-pressed={pane===id} aria-controls={'work-'+id}
          onClick={()=>setPane(id)}>{t(id)}</Action>)}
    </div>}
    <div className={course ? 'sc-course-grid' : undefined}>
    {course && <div id="work-documents" data-active={pane==='documents'}>
    {course && inspectDocuments && <ServiceCourseDocuments {...documentProps} key={course.id} client={client}
      courseId={course.id} locale={locale} t={t} denied={deny} perform={perform} pending={pending}
      openSource={(trigger, source) => setSpec({ title: t('source'), trigger, source })}
      openMutation={openMutation} updateDeadline={updateDeadline}
      documentRemoved={() => {
        setSnapshot(null)
        setAttempt(value => value + 1)
      }} />}
    {conversation && courseContent?.(course)}
    </div>}
    {course && <div id="work-chat" data-active={pane==='chat'}>
      {conversation || courseContent?.(course)}
    </div>}
    {snapshot && !listCourses && <div id="work-deadlines" data-active={!course || pane==='deadlines'}><Card className="sc-work-pane" id="deadlines">
      {courseId && <h2>{t('deadlines')}</h2>}
      <Action primary disabled={pending || !snapshot.courses.length} onClick={event => editDeadline(event)}>{t('newDeadline')}</Action>
      {!deadlines.length && !snapshot.next && <p className="sc-work-result sc-muted">{t('emptyDeadlines')}</p>}
      {Object.entries(deadlineGroups).map(([state, label]) => {
        const rows = deadlines.filter(row => row.state === state)
        return rows.length > 0 && <section key={state} className="sc-work-result">
          <h3>{t(label)}</h3>
          <ul className="sc-work-list">
            {rows.map(row => <li key={row.id}>
              <strong>{row.title}</strong>
              <p className="sc-muted">
                <time dateTime={row.date}>{formatDemoDate(row.date, locale)}</time>
                {coursesById.has(row.course_id) && ' · ' + coursesById.get(row.course_id)}
              </p>
              <p><span className="sc-tag">{t(row.origin === 'document' ? 'extracted' : 'manual')}</span></p>
              <div className="sc-actions">
                <Action id={'service-deadline-' + row.id} disabled={pending} onClick={() => toggleDeadline(row)}>
                  {t(row.completed ? 'reopen' : 'complete')}
                </Action>
                <Action disabled={pending} onClick={event => editDeadline(event, row)}>{t('editDeadline')}</Action>
                <Action disabled={pending} onClick={event => deleteDeadline(event, row)}>{t('deleteDeadline')}</Action>
              </div>
            </li>)}
          </ul>
        </section>
      })}
    </Card>
    {snapshot.next && <Action disabled={pending} onClick={more}>{t('serviceLoadMore')}</Action>}
    </div>}
    </div>
    {listCourses && snapshot?.next && <Action disabled={pending} onClick={more}>{t('serviceLoadMore')}</Action>}
    {spec && <WorkspaceDialog spec={spec} dismiss={() => setSpec(null)} t={t} fallbackFocus={heading}/>}
  </div>
}

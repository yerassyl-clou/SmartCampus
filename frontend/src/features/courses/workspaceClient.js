import {gradeOperations, gradesEnabled} from '../grades/gradeRoutes.js'
import { documentOperations } from '../documents/documentOperations.js'
import { WorkspaceApiError, openWorkspaceTransport, requireWorkspaceUuid as uuid } from '../auth/verifiedWorkspace.js'

export { WorkspaceApiError } from '../auth/verifiedWorkspace.js'

function nonemptyText(value) {
  if (typeof value !== 'string' || !value.trim()) throw new WorkspaceApiError('invalid-input')
  return value
}

function courseBody(fields) {
  const name = nonemptyText(fields?.name)
  if ([...name.trim()].length > 80) throw new WorkspaceApiError('invalid-input')
  return { name }
}

function calendarDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith('0000-')) {
    throw new WorkspaceApiError('invalid-input')
  }
  const time = Date.parse(value + 'T00:00:00Z')
  if (!Number.isFinite(time) || new Date(time).toISOString().slice(0, 10) !== value) {
    throw new WorkspaceApiError('invalid-input')
  }
  return value
}

function deadlinePatch(fields) {
  const { title, date, completed } = fields ?? {}
  const body = {}
  if (title !== undefined) body.title = nonemptyText(title)
  if (date !== undefined) body.date = calendarDate(date)
  if (completed !== undefined) {
    if (typeof completed !== 'boolean') throw new WorkspaceApiError('invalid-input')
    body.completed = completed
  }
  if (!Object.keys(body).length) throw new WorkspaceApiError('invalid-input')
  return body
}

function pagination({ cursor, limit }) {
  const params = new URLSearchParams()
  if (cursor !== undefined) {
    if (typeof cursor !== 'string' || !cursor) throw new WorkspaceApiError('invalid-input')
    params.set('cursor', cursor)
  }
  if (limit !== undefined) {
    if (!Number.isInteger(limit) || limit < 1 || limit > 50) throw new WorkspaceApiError('invalid-input')
    params.set('limit', String(limit))
  }
  return params.size ? '?' + params : ''
}

export async function createWorkspaceClient(config, session, options) {
  return workspaceClient(await openWorkspaceTransport(config, session, options))
}

export function workspaceClient(call) {
  return {
    ...(gradesEnabled ? gradeOperations({call,uuid}) : {}),
    ...documentOperations({ call, uuid, pagination, invalidInput: () => new WorkspaceApiError('invalid-input') }),
    async listCourses(options = {}) {
      return call('GET', '/courses' + pagination(options), { signal: options.signal })
    },
    async getCourse(id, options) {
      return call('GET', '/courses/' + uuid(id), { signal: options?.signal })
    },
    async createCourse(fields, options) {
      return call('POST', '/courses', { ...options, body: courseBody(fields) })
    },
    async renameCourse(id, fields, options) {
      return call('PATCH', '/courses/' + uuid(id), { ...options, body: courseBody(fields) })
    },
    async deleteCourse(id, { idempotencyKey, signal } = {}) {
      return call('DELETE', '/courses/' + uuid(id), { idempotencyKey, signal })
    },
    async listDeadlines(options = {}) {
      return call('GET', '/deadlines' + pagination(options), { signal: options.signal })
    },
    async createDeadline(courseId, fields, options) {
      const body = { title: nonemptyText(fields?.title), date: calendarDate(fields?.date) }
      return call('POST', '/courses/' + uuid(courseId) + '/deadlines', { ...options, body })
    },
    async updateDeadline(id, fields, options) {
      return call('PATCH', '/deadlines/' + uuid(id), { ...options, body: deadlinePatch(fields) })
    },
    async deleteDeadline(id, { idempotencyKey, signal } = {}) {
      return call('DELETE', '/deadlines/' + uuid(id), { idempotencyKey, signal })
    },
  }
}

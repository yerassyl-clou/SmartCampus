import assert from 'node:assert/strict'
import { test } from 'node:test'
import { publicPageURL, safeReferrer, beforePublicPageview, mayMeasurePage } from '../src/app/publicAnalytics.js'

const base = 'https://smartcampus.live'
test('only known public pages are retained; labels never contain a URL parameter or an ID', () => {
  for (const path of ['/', '/privacy', '/demo', '/demo/course/design-research']) {
    assert.equal(publicPageURL(base + path + '?email=invalid%40example.test#token'), base + path)
  }
  for (const path of ['/signin','/auth/callback?code=x','/app/courses/student-id',
    '/app/profile', '/app/admin', '/demo/course/unknown', '/unknown', '/demo/%2Fstudent']) {
    assert.equal(publicPageURL(base + path), null)
  }
  for (const url of ['https://preview.vercel.app/', '/relative', 'https://name:pass@smartcampus.live/']) {
    assert.equal(publicPageURL(url), null)
  }
})

test('uncontrolled vendor referrer cannot contain a path, credentials or parameters', () => {
  for (const ref of ['', 'https://www.google.com/']) assert.ok(safeReferrer(ref))
  for (const ref of ['https://student.example.com/', 'https://not-allowlisted.example/', 'https://www.google.com/account/123', 'https://www.google.com/?email=x',
    'https://example.com/#token', 'https://student@example.com/', '/app/courses/id', 'not a URL']) {
    assert.equal(safeReferrer(ref), false)
  }
})

test('SDK callback fails closed on private pages, opt out, SDK identity or blocked storage', t => {
  const mockGlobal = (name, value) => {
    const prev = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, {configurable: true, value})
    t.after(() => prev ? Object.defineProperty(globalThis, name, prev) : delete globalThis[name])
    return value
  }
  const location = mockGlobal('location', {href:base + '/demo?private=id'})
  const document = mockGlobal('document', {referrer:''})
  const nav = mockGlobal('navigator', {})
  const storage = mockGlobal('localStorage', {getItem: () => null})
  const event = {type:'pageview', url:location.href, payload:{secret:'no'}}
  assert.deepEqual(beforePublicPageview(event), {type:'pageview', url:base + '/demo'})
  assert.equal(beforePublicPageview({...event, type:'event'}), null)
  nav.globalPrivacyControl = true
  assert.equal(mayMeasurePage(), false)
  nav.globalPrivacyControl = false
  nav.doNotTrack = '1'
  assert.equal(beforePublicPageview(event), null)
  nav.doNotTrack = '0'
  location.href = base + '/auth/callback'
  assert.equal(beforePublicPageview(event), null)
  location.href = base + '/'
  document.referrer = 'https://example.com/?secret=test'
  assert.equal(mayMeasurePage(), false)
  document.referrer = ''
  storage.getItem = () => '{"userId":"test"}'
  assert.equal(beforePublicPageview(event), null)
  storage.getItem = () => { throw Error('Storage blocked') }
  assert.equal(mayMeasurePage(), false)
})

import React, { createContext, useContext, useId, useLayoutEffect, useRef, useState } from 'react'
import { maxFileBytes } from './tusUpload.js'
import { mimeTypes } from './documentOperations.js'

const UploadDraft = createContext(null)
export const useUploadDraft = () => useContext(UploadDraft)

export function suggestedName(filename) {
  const name = filename.normalize('NFC').replace(/\.(pdf|docx)$/i, '')
    .replace(/^\d{1,3}[-_.\s]+/u, '').replace(/_+/g, ' ').replace(/\s+/gu, ' ').trim()
  return /\p{L}/u.test(name) && !/^(scan|document|untitled|img|file)[- .\d]*$/i.test(name) ? name : ''
}

// Suggest only explicit syllabus words in a supported filename. The visibly
// checked control remains editable and upload still requires the user's action.
export function syllabusFilename(filename) {
  const parts=filename.normalize('NFKC').toLocaleLowerCase('en-US')
    .replace(/\.(pdf|docx)$/i,'').split(/[^\p{L}\p{N}]+/u)
  return parts.some(part=>['syllabus','syllabuses','syllabi','силлабус','силлабусы'].includes(part))
}

function selectionError(files) {
  if (files.length !== 1) return 'oneFile'
  const file = files[0]
  if ([...file.name].length > 200 || /[\\/\x00-\x1f\x7f]/.test(file.name)) return 'invalidFilename'
  const ext = /\.(pdf|docx)$/i.exec(file.name)?.[1].toLowerCase()
  if (!ext || (file.type && file.type !== mimeTypes[ext])) return 'invalidType'
  if (!file.size || file.size > maxFileBytes) return 'invalidSize'
  return ''
}

// This provider survives a check of the same login, even when the private view
// is absent. A change event may arrive anywhere in that interval.
export function CourseUploadDraft({ children, accessSignal, courseId, handoff }) {
  const formId = useId()
  const input = useRef(null)
  const armed = useRef(false)
  const transfer = useRef(null)
  const creation = useRef(null)
  const [initial, release] = useState(() => courseId && handoff?.current?.courseId === courseId ? handoff.current : null)
  useLayoutEffect(() => {
    if (initial && handoff?.current === initial) handoff.current = null
    if (initial) release(null)
  }, [initial, handoff])
  const automatic = useRef(!!initial)
  const [created, setCreated] = useState(!!initial)
  const [dialog, setDialog] = useState(false)
  const [name, setName] = useState(null)
  const [expanded, setExpanded] = useState(false)
  const [file, setFile] = useState(initial?.file ?? null)
  const [syllabus, setSyllabusValue] = useState(initial?.syllabus ?? false)
  // Before the native chooser, the visible checkbox is an explicit choice
  // for the next file. Keep it in this surviving draft (not the mounted
  // private form) through foreground/auth rechecks. Once selected, a
  // manual choice is bound to that file, never inherited by a replacement.
  const preselectionSyllabus = useRef(null)
  function setSyllabus(value) {
    if (!file) preselectionSyllabus.current = value
    setSyllabusValue(value)
  }
  const [problem, setProblem] = useState('')
  const [status, setStatus] = useState('')
  const [progress, setProgress] = useState(null)
  useLayoutEffect(()=>{
    if (!accessSignal && transfer.current) {
      setProgress(null)
      setProblem('uploadError')
    }
  },[accessSignal])
  const verified = () => !!accessSignal && !accessSignal.aborted
  function clear() {
    armed.current = false
    transfer.current = null
    if (input.current) input.current.value = ''
    setFile(null)
    setCreated(false)
    preselectionSyllabus.current = null
    setSyllabusValue(false)
    setProblem('')
    setStatus('')
    setProgress(null)
    setExpanded(false)
  }
  function choose() {
    if (!verified() || transfer.current) return
    armed.current = true
    input.current.value = ''
    input.current.click()
  }
  function select(files) {
    if (transfer.current || !files.length) return
    const error = selectionError(files)
    setProblem(error)
    setProgress(null)
    setStatus('')
    setFile(error ? null : files[0])
    const explicit = preselectionSyllabus.current
    preselectionSyllabus.current = null
    setSyllabusValue(!error && (explicit ?? syllabusFilename(files[0].name)))
  }
  function change(event) {
    const acceptResult = armed.current || verified()
    armed.current = false
    if (acceptResult) select(event.currentTarget.files)
  }
  return <UploadDraft.Provider value={{ formId, accessSignal, verified, choose, clear, transfer,
    drop: files => { if (verified()) select(files) }, creation, handoff, created, automatic,
    name: name ?? (file ? suggestedName(file.name) : ''), setName, dialog, setDialog, expanded, setExpanded,
    file, syllabus, setSyllabus, problem, setProblem, status, setStatus, progress, setProgress }}>
    <form id={formId} hidden onSubmit={e=>e.preventDefault()}>
      <input ref={input} type="file" accept=".pdf,.docx" tabIndex={-1}
        onChange={change} onCancel={()=>{armed.current=false}}/>
    </form>
    {children}
  </UploadDraft.Provider>
}

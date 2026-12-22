import React, { createContext, useContext, useId, useRef, useState } from 'react'
import { maxFileBytes } from './tusUpload.js'

const UploadDraft = createContext(null)
export const useUploadDraft = () => useContext(UploadDraft)

// The native picker may deliver change before, during, or after revalidation.
// Keep its actual input and File in this memory-only, course-and-session-keyed
// form. The private view and its actionable controls still unmount completely.
export function CourseUploadDraft({ children, accessSignal }) {
  const formId = useId()
  const input = useRef(null)
  const armed = useRef(false)
  const transfer = useRef(null)
  const [file, setFile] = useState(null)
  const [syllabus, setSyllabus] = useState(false)
  const [problem, setProblem] = useState('')
  const [status, setStatus] = useState('')
  const [progress, setProgress] = useState(null)
  const verified = () => !!accessSignal && !accessSignal.aborted
  function clear() {
    armed.current = false
    transfer.current = null
    if (input.current) input.current.value = ''
    setFile(null)
    setSyllabus(false)
    setProblem('')
    setStatus('')
    setProgress(null)
  }
  function choose() {
    if (!verified() || transfer.current) return
    armed.current = true
    input.current.click()
  }
  function change(event) {
    const next = event.currentTarget.files[0]
    const acceptResult = armed.current || verified()
    armed.current = false
    if (!acceptResult || transfer.current || !next) return
    const error = !/\.(pdf|docx)$/i.test(next.name) ? 'invalidType'
      : !next.size || next.size > maxFileBytes ? 'invalidSize' : ''
    setProblem(error)
    setProgress(null)
    setStatus('')
    setFile(error ? null : next)
    if (error) event.currentTarget.value = ''
  }
  return <UploadDraft.Provider value={{ formId, accessSignal, verified, choose, clear, transfer,
    file, syllabus, setSyllabus, problem, setProblem, status, setStatus, progress, setProgress }}>
    <form id={formId} hidden onSubmit={e=>e.preventDefault()}>
      <input ref={input} type="file" accept=".pdf,.docx" tabIndex={-1}
        onChange={change} onCancel={()=>{armed.current=false}}/>
    </form>
    {children}
  </UploadDraft.Provider>
}

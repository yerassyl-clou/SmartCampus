import React, { useRef, useState } from 'react'
import { Action } from '../../app/components.jsx'
import { createTransfer } from './serviceTransfer.js'
import { maxFileBytes } from './tusUpload.js'
import './serviceDocuments.css'

const labels = {
  chooseFile:['Choose a file','Выбрать файл','Файлды таңдау'],
  isSyllabus:['This is a syllabus','Это силлабус','Бұл силлабус'],
  uploadFile:['Upload file','Загрузить файл','Файлды жүктеу'],
  textOnly:['After processing we keep the extracted text and file details. The original is removed.',
    'После обработки сохраняются текст и сведения о файле. Оригинал удаляется.',
    'Өңдеуден кейін мәтін мен файл туралы мәліметтер сақталады. Түпнұсқа жойылады.'],
  failed:['Could not read the document. Delete it and upload a readable file.','Не удалось прочитать документ. Удалите его и загрузите читаемый файл.','Құжатты оқу мүмкін болмады. Оны жойып, оқылатын файлды жүктеңіз.'],
  processing:['Recognizing text','Распознаём','Мәтін танылуда'],
  waitProcessing:['Another file is being processed. Retry shortly.','Другой файл ещё обрабатывается. Повторите чуть позже.','Басқа файл әлі өңделуде. Кейінірек қайталаңыз.'],
  uploadLimit:['Upload or processing quota reached.','Исчерпан лимит загрузок или обработки.','Жүктеу немесе өңдеу шегіне жеттіңіз.'],
  reserved:['Awaiting upload','Ожидание загрузки','Жүктеуді күтуде'],
  reloadNotice:['Review the current privacy notice','Открыть действующее уведомление','Қолданыстағы хабарламаны қарау'],
  uploaded:['Document ready','Документ готов','Құжат дайын'],
}

export function documentTranslator(locale,t) {
  const index = ['en','ru','kk'].indexOf(locale)
  return key => labels[key]?.[index] ?? t(key)
}

export default function ServiceUpload({client,courseId,accessToken,t,perform,pending,refresh}) {
  const input = useRef(null)
  const transfer = useRef(null)
  const [file,setFile] = useState(null)
  const [syllabus,setSyllabus] = useState(false)
  const [progress,setProgress] = useState(null)
  const [status,setStatus] = useState('')
  const [problem,setProblem] = useState('')

  function select(next) {
    transfer.current = null
    setProgress(null)
    setStatus('')
    const error = !next ? '' : !/\.(pdf|docx)$/i.test(next.name) ? 'invalidType'
      : !next.size || next.size > maxFileBytes ? 'invalidSize' : ''
    setProblem(error)
    setFile(error ? null : next)
    if (!next || error) input.current.value = ''
  }

  function cancel() {
    if (!transfer.current) return select(null)
    perform(async signal => {
      await transfer.current.cancel(signal)
      signal.throwIfAborted()
      select(null)
      refresh()
    }, () => setProblem('uploadError'))
  }

  function upload() {
    if (!file || pending) return
    transfer.current ??= createTransfer({client,file,courseId,syllabus,accessToken})
    setProblem('')
    setProgress(0)
    perform(async signal => {
      const receipt = await transfer.current(AbortSignal.any([signal, AbortSignal.timeout(120000)]), setProgress)
      signal.throwIfAborted()
      select(null)
      setSyllabus(false)
      if (receipt.status === 'ready') setStatus('uploaded')
      refresh()
    }, error => {
      const known = {quota_reached:'uploadLimit', processing_in_progress:'waitProcessing', expired:'expiredUpload', 'invalid-input':'invalidType', document_limit:'documentLimit',
        duplicate_document:'duplicate', duplicate:'duplicate', consent_required:'reloadNotice'}
      const reason = error.status === 403 ? 'reloadNotice' :
        Object.hasOwn(known,error.code) ? known[error.code] : null
      if ((reason && !['waitProcessing','uploadLimit'].includes(reason)) || error.status === 422) transfer.current = null
      if (error.status === 403) {
        location.reload()
        return
      }
      setProblem(reason || 'uploadError')
      setProgress(null)
    })
  }

  return <div className="sc-upload">
    <small id="document-formats">{t('formats')}</small>
    <small className="sc-muted">{t('textOnly')}</small>
    <div className="sc-work-file">
      <label className="sc-action">{t('chooseFile')}
        <input ref={input} type="file" accept=".pdf,.docx" disabled={pending || !!transfer.current}
          aria-describedby="document-formats" onChange={event=>select(event.target.files[0])}/>
      </label>
      {file && <span dir="auto">{file.name}</span>}
    </div>
    <label>
      <input type="checkbox" checked={syllabus} disabled={pending || !!transfer.current}
        onChange={event=>setSyllabus(event.target.checked)}/>
      {t('isSyllabus')}
    </label>
    <Action primary disabled={pending || !file} onClick={upload}>{t(problem && file ? 'retry' : 'uploadFile')}</Action>
    {file && !pending && <Action onClick={cancel}>{t('cancel')}</Action>}
    {progress !== null && file && <div role="status">
      <progress aria-label={t('uploadFile')} value={progress} max={file.size}/>
      {progress === file.size ? t('processing') : Math.floor(progress/file.size*100)+'%'}
    </div>}
    {problem && <div role="alert" className="sc-error">
      {problem === 'reloadNotice' ? <a href={location.pathname}>{t(problem)}</a> : t(problem)}
    </div>}
    {status && <p role="status">{t(status)}</p>}
  </div>
}

import React, {useEffect} from 'react'
import {Glyph} from '../../app/Glyph.jsx'
import { Action } from '../../app/components.jsx'
import { createTransfer } from './serviceTransfer.js'
import { useUploadDraft } from './UploadDraft.jsx'
import './serviceDocuments.css'

const labels = {
  chooseFile:['Choose a file','Выбрать файл','Файлды таңдау'],
  isSyllabus:['This is a syllabus','Это силлабус','Бұл силлабус'],
  uploadFile:['Upload file','Загрузить файл','Файлды жүктеу'],
  syllabusType:['Syllabus','Силлабус','Силлабус'],
  materialType:['Material (not marked as syllabus)','Материал (не отмечен как силлабус)','Материал (силлабус ретінде белгіленбеген)'],
  declareSyllabus:['Mark as syllabus','Отметить как силлабус','Силлабус ретінде белгілеу'],
  confirmSyllabus:['Confirm that this file is the syllabus for this course. No re-upload is needed and AI consent is separate.',
    'Подтвердите, что это силлабус данного курса. Повторная загрузка не нужна, согласие на ИИ даётся отдельно.',
    'Бұл файл осы курстың силлабусы екенін растаңыз. Қайта жүктеу қажет емес, ЖИ келісімі бөлек беріледі.'],
  syllabusSaved:['Syllabus marked. You can ask a new question.','Силлабус отмечен. Можно задать новый вопрос.','Силлабус белгіленді. Жаңа сұрақ қоюға болады.'],
  partialOcrStatus:['Partly recognized','Распознано частично','Ішінара танылды'],
  partialOcrMissing:['Unreadable PDF pages','Нераспознанные страницы PDF','Танылмаған PDF беттері'],
  legacyDoc:['.DOC is not supported. Open it in a local word processor and save as DOCX or PDF; do not just rename the extension.',
    'Формат .DOC не поддерживается. Откройте файл в локальном текстовом редакторе и сохраните как DOCX или PDF, а не просто смените расширение.',
    '.DOC пішімі қолдау таппайды. Файлды жергілікті мәтіндік редакторда ашып, DOCX немесе PDF ретінде сақтаңыз; тек кеңейтімін өзгертпеңіз.'],
  oversizeFile:['This file is over 10 MB. Save a smaller local copy or split it into files of up to 10 MB each.',
    'Файл больше 10 МБ. Сохраните уменьшенную локальную копию или разделите файл на части до 10 МБ.',
    'Файл 10 МБ-тан үлкен. Кіші жергілікті көшірме сақтаңыз немесе әрқайсысы 10 МБ-қа дейінгі файлдарға бөліңіз.'],
  recoveryMaterial:['For a file part, leave the syllabus checkbox unchecked. Each part has its own PDF page numbers. Mark it only if it is a full syllabus.',
    'Для части файла оставьте поле «Это силлабус» пустым. У каждой части своя нумерация страниц PDF. Отмечайте только полный силлабус.',
    'Файлдың бөлігі үшін «Бұл силлабус» белгісін қоймаңыз. Әр бөліктің PDF беттері бөлек нөмірленеді. Тек толық силлабусты белгілеңіз.'],
  uploadRecoveryTitle:['File help: .DOC or over 10 MB','Помощь с файлом: .DOC или больше 10 МБ','Файл бойынша көмек: .DOC немесе 10 МБ-тан үлкен'],
  uploadRecoveryHelp:['Open .DOC in a local word processor and save as DOCX/PDF; just renaming the extension will not work. For files over 10 MB, make a smaller local copy or split them. Keep file parts as materials, not a full syllabus. No online converter needed.',
    'Откройте .DOC в локальном текстовом редакторе и сохраните как DOCX/PDF. Простая смена расширения не поможет. Файлы больше 10 МБ уменьшите в локальной программе или разделите. Части добавляйте как материалы, а не как полный силлабус. Онлайн-конвертер не нужен.',
    'Ескі .DOC файлын жергілікті мәтіндік редакторда ашып, DOCX/PDF ретінде сақтаңыз; тек кеңейтімін өзгерту жеткіліксіз. 10 МБ-тан үлкен файлды жергілікті бағдарламада кішірейтіңіз немесе бөліңіз. Бөліктерді толық силлабус емес, бөлек материал ретінде қосыңыз. Онлайн конвертер қажет емес.'],
  partialOcrRecovered:['Pages with recovered text','Страниц с распознанным текстом','Мәтіні танылған беттер'],
  partialOcrUnavailable:['You can read the recovered excerpts below. This incomplete PDF is not used for ordinary AI answers or deadline suggestions.',
    'Распознанные фрагменты можно прочитать ниже. Неполный PDF не используется для обычных ответов ИИ или подсказок о сроках.',
    'Танылған үзінділерді төменде оқуға болады. Толық емес PDF әдеттегі ЖИ жауаптары мен мерзім ұсыныстарына қолданылмайды.'],
  partialOcrLookupAvailable:['Read the recovered excerpts or search them locally for information you need. Missing pages are not searched; this is not an ordinary AI answer or deadline suggestion.',
    'Прочитайте распознанные фрагменты или найдите нужную информацию локальным поиском по ним. Нераспознанные страницы не участвуют в поиске; это не обычный ответ ИИ и не подсказка о сроке.',
    'Танылған үзінділерді оқыңыз немесе қажетті ақпаратты олардан жергілікті іздеумен табыңыз. Танылмаған беттер ізделмейді; бұл әдеттегі ЖИ жауабы не мерзім ұсынысы емес.'],
  partialOcrChatUnavailable:['Open Course materials to read recovered excerpts and, if available, search those pages locally. This incomplete PDF is not used for ordinary course answers.',
    'В материалах курса можно прочитать распознанные фрагменты и, если доступно, найти информацию локальным поиском по этим страницам. Неполный PDF не используется для обычных ответов по курсу.',
    'Курс материалдарында танылған үзінділерді оқып, қолжетімді болса, сол беттерден жергілікті іздеумен ақпарат табуға болады. Толық емес PDF курс бойынша әдеттегі жауаптарға қолданылмайды.'],
  partialOcrRecoveryTitle:['Need information from a missing page?','Нужна информация с нераспознанной страницы?','Танылмаған беттен ақпарат қажет пе?'],
  partialOcrRecoveryHint:['Keep your original PDF locally. If needed, rescan only the unreadable pages or save a clear local copy of them. Add them as separate material; a new PDF has its own page numbers.',
    'Сохраните исходный PDF у себя. При необходимости пересканируйте только нераспознанные страницы или сохраните их чёткую локальную копию. Добавьте их как отдельный материал: у нового PDF своя нумерация страниц.',
    'Түпнұсқа PDF-ті жергілікті жерде сақтаңыз. Қажет болса, тек танылмаған беттерді қайта сканерлеңіз немесе олардың анық жергілікті көшірмесін сақтаңыз. Бөлек материал ретінде қосыңыз: жаңа PDF беттері бөлек нөмірленеді.'],
  partialOcrRecoveryAction:['Add missing pages as material','Добавить недостающие страницы как материал','Жетіспейтін беттерді материал ретінде қосу'],
  unreadableChat:['No reliable extracted text is available for course answers.',
    'Нет надёжно распознанного текста для ответов по курсу.',
    'Курс бойынша жауаптарға сенімді танылған мәтін қолжетімсіз.'],
  partialOcrExcerpts:['View recovered excerpts','Посмотреть распознанные фрагменты','Танылған үзінділерді көру'],
  partialOcrPage:['PDF page','Страница PDF','PDF беті'],
  partialOcrPrevious:['Previous excerpts','Предыдущие фрагменты','Алдыңғы үзінділер'],
  partialOcrNext:['Next excerpts','Следующие фрагменты','Келесі үзінділер'],
  textOnly:['After processing we keep the extracted text and file details. The original is removed.',
    'После обработки сохраняются текст и сведения о файле. Оригинал удаляется.',
    'Өңдеуден кейін мәтін мен файл туралы мәліметтер сақталады. Түпнұсқа жойылады.'],
  failed:['Could not read this file reliably. Its text is unavailable for course answers.',
    'Не удалось надёжно распознать файл. Его текст недоступен для ответов по курсу.',
    'Файл мәтінін сенімді тану мүмкін болмады. Ол курс бойынша жауаптарға қолжетімсіз.'],
  processing:['Processing document','Обрабатываем документ','Құжат өңделуде'],
  waitProcessing:['Another file is being processed. Retry shortly.','Другой файл ещё обрабатывается. Повторите чуть позже.','Басқа файл әлі өңделуде. Кейінірек қайталаңыз.'],
  uploadPolicy:['Up to 15 uploads per person each day. Everyone shares up to 150 processing attempts, depending on available CPU.','До 15 загрузок на человека в сутки. На всех до 150 обработок в сутки, пока хватает вычислительных ресурсов.','Бір адамға күніне 15 жүктеуге дейін. Есептеу ресурстары жеткілікті болса, барлығына күніне 150 өңдеу әрекетіне дейін.'],
  cpuLimit:['Processing capacity is temporarily exhausted. Try later.','Сейчас не хватает ресурсов для обработки. Попробуйте позже.','Өңдеу ресурстары уақытша таусылды. Кейінірек қайталаңыз.'],
  personalLimit:['You used all 15 uploads. Resets at midnight in Almaty.','Вы использовали все 15 загрузок. Сброс в 00:00 по Алматы.','15 жүктеуді пайдаландыңыз. Алматы уақытымен 00:00-де жаңарады.'],
  sharedLimit:['All 150 shared processing attempts have been used today.','Общий лимит в 150 обработок на сегодня исчерпан.','Бүгінгі ортақ 150 өңдеу әрекеті таусылды.'],
  storageLimit:['Your 40 MB allowance has no room for another 10 MB reservation.','В ваших 40 МБ нет места для резерва ещё 10 МБ.','40 МБ көлемінде тағы 10 МБ резервке орын жоқ.'],
  capacityLimit:['Shared storage is full. Try again later.','Общее хранилище заполнено. Попробуйте позже.','Ортақ қойма толы. Кейінірек қайталаңыз.'],
  uploadLimit:['Upload or processing quota reached.','Исчерпан лимит загрузок или обработки.','Жүктеу немесе өңдеу шегіне жеттіңіз.'],
  reserved:['Upload incomplete. Select the file again.','Загрузка не завершена. Выберите файл снова.','Жүктеу аяқталмады. Файлды қайта таңдаңыз.'],
  reloadNotice:['Review the current privacy notice','Открыть действующее уведомление','Қолданыстағы хабарламаны қарау'],
}

export function documentTranslator(locale,t) {
  const index = ['en','ru','kk'].indexOf(locale)
  return key => labels[key]?.[index] ?? t(key)
}

export function FileFields({t,pending,creating=false,cancel}) {
  const {formId, choose, drop, clear, file, syllabus, setSyllabus, problem, transfer, created, recoveryMaterial} = useUploadDraft()
  const locked = pending || !!transfer.current
  return <div className="sc-upload">
    <div className="sc-drop" onDragOver={e=>e.preventDefault()} onDrop={e=>{
      e.preventDefault()
      if (!locked) drop(e.dataTransfer.files)
    }}>
      <Glyph n={file?'file':'plus'}/>
      <div>
        <strong dir="auto">{file?.name ?? t('drag')}</strong>
        <small id={formId+'-formats'}>{file
          ? file.name.split('.').pop().toUpperCase()+' · '+file.size.toLocaleString()+' '+t('bytes')
          : t('formats')}</small>
      </div>
      <div className="sc-actions">
        <Action data-document-picker="" form={formId} disabled={locked} aria-describedby={formId+'-formats'}
          onClick={choose}>{t(file?'replaceFile':'chooseFile')}</Action>
        {(file || problem) && <Action disabled={pending} onClick={cancel ?? clear}>
          {t(creating?'removeFile':'cancel')}
        </Action>}
      </div>
    </div>
    {problem && <div role="alert" className="sc-error">
      {created && <strong>{t('partial')} </strong>}{t(problem)}
    </div>}
    {recoveryMaterial && <small className="sc-upload-recovery-tip">{t('recoveryMaterial')}</small>}
    {(file || !creating) && <label>
      <input type="checkbox" form={formId} checked={syllabus} disabled={locked}
        aria-label={t('isSyllabus')} onChange={event=>setSyllabus(event.target.checked)}/>
      <span>{t('isSyllabus')}<small>{t('findDates')}</small></span>
    </label>}
    <small className="sc-muted">{t('textOnly')}</small>
    <details className="sc-upload-help"><summary>{t('uploadRecoveryTitle')}</summary><small>{t('uploadRecoveryHelp')}</small></details>
    <details><summary>{t('uploadLimits')}</summary><small>{t('formats')} · {t('uploadPolicy')}</small></details>
  </div>
}

export default function ServiceUpload({client,courseId,accessToken,t,perform,pending,refresh,recheck}) {
  const {accessSignal,verified,clear,transfer,file,syllabus,automatic,
    progress,setProgress,setStatus,problem,setProblem} = useUploadDraft()

  function cancel() {
    if (!verified() || pending) return
    if (!transfer.current) return clear()
    perform(async signal => {
      const lease = AbortSignal.any([signal,accessSignal])
      await transfer.current.cancel(lease,accessToken)
      lease.throwIfAborted()
      clear()
      refresh()
    }, () => setProblem('uploadError'))
  }

  function upload() {
    if (!verified() || !file || pending) return
    transfer.current ??= createTransfer({file,courseId,syllabus})
    setProblem('')
    setStatus('')
    setProgress(0)
    perform(async signal => {
      const lease = AbortSignal.any([signal,accessSignal,AbortSignal.timeout(120000)])
      const receipt = await transfer.current(lease,setProgress,{client,accessToken})
      lease.throwIfAborted()
      clear()
      setStatus(receipt.existing ? 'duplicate' : receipt.status)
      refresh()
    }, error => {
      const known = {processing_cpu_limit:'cpuLimit', upload_daily_limit:'personalLimit', processing_daily_limit:'sharedLimit',
        upload_storage_limit:'storageLimit', upload_capacity_limit:'capacityLimit', quota_reached:'uploadLimit', processing_in_progress:'waitProcessing', expired:'expiredUpload',
        upload_expired:'expiredUpload', upload_size_limit_exceeded:'invalidSize', unsupported_file_type:'invalidType',
        'invalid-input':'invalidType', document_limit:'documentLimit',
        duplicate_document:'duplicate', duplicate:'duplicate', consent_required:'reloadNotice'}
      const reason = error.status === 413 ? 'invalidSize' : error.status === 415 ? 'invalidType' :
        Object.hasOwn(known,error.code) ? known[error.code] : null
      if ((reason && !['waitProcessing','uploadLimit','sharedLimit','cpuLimit'].includes(reason)) || error.status === 422) transfer.current = null
      if ([401,403].includes(error.status)) {
        clear()
        recheck()
        return
      }
      setProblem(reason || (error.status === 422 ? 'failed' : 'uploadError'))
      setProgress(null)
    })
  }

  useEffect(() => {
    if (automatic.current && verified() && file && !pending) {
      automatic.current = false
      upload()
    }
  }, [automatic, file, pending, accessSignal])

  const busy = pending && progress !== null && file
  const canRetry = !problem || ['uploadError','expiredUpload','waitProcessing'].includes(problem)
  return busy ? <div className="sc-transfer" role="status">
    <strong dir="auto">{file.name}</strong>
    {progress === file.size ? <>
      <progress aria-label={t('processing')}/>{t('processing')}
    </> : <>
      <progress aria-label={t('uploadFile')} value={progress} max={file.size}/>
      {t('transferring')} · {Math.floor(progress/file.size*100)}%
    </>}
  </div> : <div className="sc-file-form">
    <FileFields {...{t,pending,cancel}}/>
    {file && canRetry && <Action primary disabled={pending} onClick={upload}>{t(problem ? 'retry' : 'uploadFile')}</Action>}
  </div>
}

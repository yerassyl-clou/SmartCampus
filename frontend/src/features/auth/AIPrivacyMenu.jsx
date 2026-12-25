import React,{useId,useLayoutEffect,useRef,useState} from 'react'
import {Action} from '../../app/components.jsx'
import {Glyph} from '../../app/Glyph.jsx'
import {translator} from '../../i18n/locale.js'
import {assistantLabel,providerLabel} from '../chat/assistantCopy.js'
import './ai-privacy-menu.css'

const copy={
  title:['Privacy and AI','Конфиденциальность и ИИ','Құпиялылық және ЖИ'],
  mode:['Processing of the next course question','Обработка следующего вопроса по курсу','Курс бойынша келесі сұрақты өңдеу'],
  local:['Local search only','Только локальный поиск','Тек жергілікті іздеу'],
  localHelp:['Search course materials without external AI.','Поиск по материалам курса без внешнего ИИ.','Курс материалдарынан сыртқы ЖИ-сыз іздеу.'],
  external:['External AI when permitted','Внешний ИИ при допуске','Рұқсат етілген сыртқы ЖИ'],
  externalHelp:['Use an eligible service only with its current separate consent.','Только допущенный сервис и только при действующем отдельном согласии.','Тек рұқсат етілген қызмет және қолданыстағы бөлек келісім болғанда.'],
  modeNote:['Local-only is retained for this account, course and chat. External mode is a live choice, not saved after reload. Provider consent remains separate.','Локальный режим сохраняется для аккаунта, курса и чата. Внешний режим действует временно и не сохраняется после перезагрузки. Согласия сервисам остаются отдельными.','Жергілікті режим аккаунт, курс және чат үшін сақталады. Сыртқы режим уақытша және қайта жүктелгеннен кейін сақталмайды. Қызметтерге келісімдер бөлек беріледі.'],
  providerTitle:['Provider permissions','Разрешения сервисов','Қызметтерге рұқсаттар'],
  providerNote:['Expand a service to review its notice, availability and separate consent or withdrawal.','Откройте нужный сервис, чтобы проверить уведомление, доступность, отдельное согласие или отзыв.','Хабарламасын, қолжетімділігін және бөлек келісім не қайтаруды көру үшін қажетті қызметті ашыңыз.'],
  legacyBudget:['Request limit details','Подробнее о лимите запросов','Сұраулар лимиті туралы'],
  checking:['Checking availability…','Проверяем доступность…','Қолжетімділік тексерілуде…'],
  unknown:['Status not verified','Статус не подтверждён','Күйі расталмаған'],
  unavailable:['Unavailable','Недоступен','Қолжетімсіз'],
  available:['When eligible','При допуске','Рұқсат етілгенде'],
  accepted:['Consent recorded','Согласие зарегистрировано','Келісім тіркелген'],
  stale:['Previous consent on record','Есть прежнее согласие','Бұрынғы келісім бар'],
  noConsent:['No consent','Нет согласия','Келісім жоқ'],
  syllabus:['AI for syllabus','ИИ по силлабусу','Силлабусқа арналған ЖИ'],
  axScope:['Saved chat and reviewed public syllabus','Сохранённый чат и проверенный открытый силлабус','Сақталған чат және тексерілген ашық силлабус'],
  policyLink:['I agree to the privacy policy','Согласен с политикой конфиденциальности','Құпиялылық саясатымен келісемін'],
  policyLinkNote:['This link only opens the document. Reading it is not consent.','Ссылка только открывает документ. Просмотр не является согласием.','Сілтеме тек құжатты ашады. Онымен танысу келісім болып саналмайды.'],
  policyTitle:['Privacy policy and AI recipient notices','Политика конфиденциальности и уведомления ИИ','Құпиялылық саясаты және ЖИ хабарламалары'],
  policyIntro:['Information only. The current base notice and each versioned provider notice govern the actual permission. Opening or closing this document does not send a question or give consent.','Это справочный документ. Разрешения определяются действующим базовым уведомлением и конкретными версиями уведомлений сервисов. Открытие и закрытие документа не отправляет вопрос и не даёт согласия.','Бұл ақпараттық құжат. Рұқсаттар қолданыстағы негізгі хабарлама мен қызметтердің нақты нұсқалы хабарламаларына байланысты. Құжатты ашу не жабу сұрақ жібермейді және келісім бермейді.'],
  baseTitle:['SmartCampus workspace and basic privacy','Рабочее пространство и базовая конфиденциальность SmartCampus','SmartCampus жұмыс кеңістігі және негізгі құпиялылық'],
  baseLink:['Open basic workspace notice','Открыть базовое уведомление рабочего пространства','Жұмыс кеңістігінің негізгі хабарламасын ашу'],
  dataTitle:['Your choice and data sent to external AI','Ваш выбор и данные, передаваемые внешнему ИИ','Таңдауыңыз және сыртқы ЖИ-ге жіберілетін деректер'],
  recentOptIn:['Only with the separate follow-up option enabled:','Только при включении отдельного разрешения для уточняющих вопросов:','Тек нақтылау сұрақтарына бөлек рұқсат қосылғанда:'],
  recipientSet:['Syllabus AI consent applies to the exact named recipient set in the current notice. Other provider permissions have separate notices and scope. A listed service is not necessarily admitted or currently available.','Согласие на ИИ по силлабусу действует только для точного состава получателей в текущем уведомлении. Остальные разрешения имеют отдельные уведомления и область действия. Указание сервиса не означает допуск или текущую доступность.','Силлабус ЖИ келісімі қазіргі хабарламада нақты көрсетілген алушылар жиынына ғана қатысты. Өзге рұқсаттардың бөлек хабарламасы мен ауқымы бар. Қызметтің аталуы оның рұқсатын не қолжетімділігін білдірмейді.'],
  recipientsTitle:['Current named syllabus recipients','Получатели по текущему уведомлению силлабуса','Қазіргі силлабус хабарламасындағы алушылар'],
  recipientUnknown:['Check the versioned recipient notices in provider permissions. No availability or transfer approval is implied by this list.','Проверьте действующие версии уведомлений в разрешениях сервисов. Список не означает доступность или разрешение передачи.','Қызмет рұқсаттарынан хабарламалардың қолданыстағы нұсқасын тексеріңіз. Тізім қолжетімділікті не жіберу рұқсатын білдірмейді.'],
  cf:['Cloudflare Workers AI can process the question and recognized text of one selected syllabus when its current named-recipient notice, source and server eligibility permit.','Cloudflare Workers AI может обрабатывать вопрос и распознанный текст одного выбранного силлабуса, только если это разрешают действующее уведомление, источник и серверный допуск.','Cloudflare Workers AI сұрақ пен бір таңдалған силлабустың танылған мәтінін тек қолданыстағы хабарлама, дереккөз және сервер рұқсаты болғанда өңдей алады.'],
  gemini:['The separate Gemini Free route is for eligible, reviewed public non-personal and non-confidential source questions. Its notice describes Google processing, including possible service improvement and human review.','Отдельный маршрут Gemini Free предназначен для допущенных вопросов по проверенным открытым источникам без личных и конфиденциальных данных. Его уведомление описывает обработку Google, включая возможное улучшение сервисов и проверку человеком.','Gemini Free бөлек маршруты жеке және құпия деректері жоқ, тексерілген ашық дереккөздер бойынша рұқсат етілген сұрақтарға арналған. Хабарлама Google өңдеуін, соның ішінде қызметті жақсарту және адам тексеруі мүмкін екенін түсіндіреді.'],
  ax:['AxForge public-syllabus permission is limited to the exact reviewed public document in a specific saved chat. Its positive offer and withdrawal are checked independently. The test lane is not permission to send private student files.','Разрешение AxForge для открытого силлабуса ограничено точным проверенным открытым документом и конкретным сохранённым чатом. Допуск и отзыв проверяются отдельно. Тестовый режим не разрешает отправку личных файлов студентов.','AxForge ашық силлабус рұқсаты нақты тексерілген ашық құжат пен белгілі сақталған чатпен шектеледі. Допуск пен келісімді қайтару бөлек тексеріледі. Сынақ режимі студенттердің жеке файлдарын жіберуге рұқсат бермейді.'],
  groq:['Optional Groq public help uses eligible reviewed short public questions and excerpts, not private syllabus text or conversation. Its separate current notice describes processing and limits.','Необязательная справка Groq использует допущенные проверенные короткие открытые вопросы и выдержки, а не личный силлабус или переписку. Обработка и ограничения объясняются в отдельном действующем уведомлении.','Groq қосымша ашық анықтамасы рұқсат етілген тексерілген қысқа ашық сұрақтар мен үзінділерді қолданады, жеке силлабус не хат алмасуды емес. Өңдеу мен шектеулер бөлек қолданыстағы хабарламада түсіндіріледі.'],
  openrouter:['OpenRouter is a possible syllabus recipient only when the current server-approved notice explicitly identifies its eligible model and operator. Listing it here is not approval or a fallback entitlement.','OpenRouter может быть получателем по силлабусу лишь когда действующее серверное уведомление явно указывает допущенные модель и оператора. Упоминание здесь не является разрешением или гарантией резервного маршрута.','OpenRouter қазіргі сервер мақұлдаған хабарламада рұқсат етілген модель мен оператор нақты көрсетілсе ғана силлабус алушысы болуы мүмкін. Мұнда аталуы рұқсат не резервтік маршрут кепілдігі емес.'],
  zai:['Direct Z.AI is a dormant test candidate, not an enabled student provider or an available consent option here. A GLM model through another operator does not authorize direct Z.AI transfer.','Прямой Z.AI — неактивный тестовый кандидат, не действующий студенческий провайдер и не доступное здесь согласие. Модель GLM через другого оператора не разрешает прямую передачу в Z.AI.','Тікелей Z.AI — белсенді емес сынақ кандидаты; студенттерге қосылған қызмет не мұндағы келісім опциясы емес. GLM моделінің басқа оператор арқылы қолданылуы Z.AI-ға тікелей жіберуді рұқсат етпейді.'],
  withdrawal:['Withdraw each permission through its separate provider control, including recorded consent for a paused service. Withdrawal limits future use; it does not reverse processing already performed.','Отзывайте каждое разрешение в соответствующем управлении сервисом, включая зарегистрированное согласие на приостановленный сервис. Отзыв ограничивает дальнейшее использование, но не отменяет уже выполненную обработку.','Әр рұқсатты тиісті қызмет басқаруынан, оның ішінде тоқтатылған қызметке тіркелген келісімді де қайтарыңыз. Қайтару болашақ пайдалануды шектейді, бірақ бұрын орындалған өңдеуді кері қайтармайды.'],
}
export const privacyMenuText=(locale,key)=>copy[key]?.[({en:0,ru:1,kk:2})[locale]??0]??''

export function PrivacyPolicyLink({locale,recipients=[]}){
  const t=key=>privacyMenuText(locale,key),base=translator(locale),a=key=>assistantLabel(locale,key)
  const id=useId(),node=useRef(null),opener=useRef(null),title=useRef(null)
  const [open,setOpen]=useState(false)
  useLayoutEffect(()=>{
    if(!open)return
    const dialog=node.current,from=opener.current
    dialog.showModal()
    title.current?.focus({preventScroll:true})
    return ()=>{
      if(dialog.open)dialog.close()
      if(from?.isConnected)from.focus({preventScroll:true})
    }
  },[open])

  return <div className="sc-ai-policy-link">
    <a ref={opener} href={'#'+id} aria-haspopup="dialog" aria-describedby={id+'-note'}
      onClick={event=>{event.preventDefault();setOpen(true)}}>{t('policyLink')}</a>
    <small id={id+'-note'} className="sc-muted">{t('policyLinkNote')}</small>
    {open&&<dialog ref={node} id={id} className="sc-ai-policy-dialog" aria-labelledby={id+'-title'}
      onCancel={event=>{event.preventDefault();event.stopPropagation();setOpen(false)}}>
      <header className="sc-ai-policy-header">
        <h2 ref={title} tabIndex={-1} id={id+'-title'}>{t('policyTitle')}</h2>
        <Action aria-label={base('close')} onClick={()=>setOpen(false)}><Glyph n="close"/></Action>
      </header>
      <article className="sc-ai-policy-body" lang={locale} tabIndex={0} aria-label={t('policyTitle')}>
        <p className="sc-ai-policy-callout">{t('policyIntro')}</p>
        <section><h3>{t('baseTitle')}</h3><p>{base('privacyText')}</p><p>{base('publicTraffic')}</p>
          <p>{base('adultAudience')}</p><p>{base('adultDataNotice')}</p><p>{base('consentInfo')}</p>
          <p>{base('dataControls')}</p><p>{base('adultPrivacyRights')}</p><p>{base('guestReadOnly')}</p>
          <a href="/privacy" target="_blank" rel="noopener noreferrer">{t('baseLink')}</a>
        </section>
        <section><h3>{t('dataTitle')}</h3><p>{t('localHelp')}</p><p>{a('disclosure')}</p>
          <p>{t('recentOptIn')} {a('consentRecent')}</p><p>{t('recipientSet')}</p><p>{a('budget')}</p><p>{a('noFact')}</p>
        </section>
        <section><h3>{t('providerTitle')}</h3>
          <dl className="sc-ai-policy-providers">
            {[
              ['Cloudflare Workers AI','cf'],['Google Gemini Free','gemini'],['AxForge','ax'],
              ['Groq','groq'],['OpenRouter','openrouter'],['Z.AI','zai'],
            ].map(([name,key])=><div key={key}><dt>{name}</dt><dd>{t(key)}</dd></div>)}
          </dl>
          {recipients.length>0&&<><h4>{t('recipientsTitle')}</h4>
            <ul>{recipients.map(({provider,operator,model,handling})=><li key={provider} dir="auto">
              <b>{providerLabel[provider]} · {operator}</b>{model&&<small> · {model}</small>}
              {handling&&<p>{handling}</p>}
            </li>)}</ul>
          </>}
          <p>{t('recipientUnknown')}</p><p>{t('withdrawal')}</p>
        </section>
      </article>
    </dialog>}
  </div>
}

export function PrivacyModeChoice({locale,active,checking,canChooseExternal,locked,onLocal,onExternal}){
  const t=key=>privacyMenuText(locale,key),id=useId()
  return <fieldset className="sc-ai-mode-choice" aria-describedby={id+'-note'} disabled={locked}>
    <legend>{t('mode')}</legend>
    <label className="sc-ai-mode-option">
      <input type="radio" name={id} checked={active===false} aria-label={t('local')} aria-describedby={id+'-local-help'} onChange={()=>onLocal()}/>
      <span><strong>{t('local')}</strong><small id={id+'-local-help'}>{t('localHelp')}</small></span>
    </label>
    <label className="sc-ai-mode-option">
      <input type="radio" name={id} checked={!!active} disabled={!canChooseExternal} aria-label={t('external')} aria-describedby={id+'-external-help'} onChange={()=>onExternal()}/>
      <span><strong>{t('external')}</strong><small id={id+'-external-help'}>{t('externalHelp')}</small></span>
    </label>
    <p id={id+'-note'} className="sc-muted">{t('modeNote')}{checking?' '+t('checking'):''}</p>
  </fieldset>
}

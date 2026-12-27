import React from 'react'
import './chat-ai-budget.css'
import {budgetWindowCurrent} from './budgetFreshness.js'

const labels = {
  provider:['Cloudflare personal budget','Личный бюджет Cloudflare','Cloudflare жеке бюджеті'],
  general:['Provider AI budget','Бюджет провайдера ИИ','ЖИ провайдерінің бюджеті'],
  requests:['Personal request slots left','Остаток личных запросов','Қалған жеке сұраулар'],
  left:['{percent}% left','Осталось {percent}%','{percent}% қалды'],
  unknown:['Balance not reported','Остаток недоступен','Қалдық көрсетілмеген'],
  checking:['Checking balance…','Проверяем баланс…','Қалдық тексерілуде…'],
  limited:['Available AI capacity is limited','Доступный ресурс ИИ ограничен','Қолжетімді ЖИ ресурсы шектеулі'],
  details:['Budget details','Подробнее о бюджете','Бюджет туралы толығырақ'],
  used:['Personal requests used today: {used}/{limit}','Личных запросов использовано сегодня: {used}/{limit}','Бүгін пайдаланылған жеке сұраулар: {used}/{limit}'],
  requestsUnknown:['Personal request count unavailable','Личный счётчик запросов недоступен','Жеке сұраулар саны қолжетімсіз'],
  requestReset:['Request limit resets at {time} (Almaty)','Лимит запросов обновится в {time} (Алматы)','Сұраулар шегі {time} (Алматы) жаңартылады'],
  share:['Daily share','Дневная доля','Күндік үлес'],
  spent:['Accounted','Учтено','Есептелді'],
  held:['Reserved','Зарезервировано','Резервте'],
  burst:['Additional shared capacity is available.','Дополнительный общий ресурс доступен.','Қосымша ортақ ресурс қолжетімді.'],
  noBurst:['No additional shared capacity.','Дополнительного общего ресурса нет.','Қосымша ортақ ресурс жоқ.'],
  budgetReset:['Provider budget resets at {time} (Almaty)','Бюджет провайдера обновится в {time} (Алматы)','Провайдер бюджеті {time} (Алматы) жаңартылады'],
  separate:['Local answers do not use external AI. Request slots and provider capacity are separate limits. Other provider balances are not included.','Локальные ответы не расходуют внешний ИИ. Количество запросов и ресурс провайдера — разные лимиты. Остаток других провайдеров здесь не учитывается.','Жергілікті жауаптар сыртқы ЖИ-ді пайдаланбайды. Сұраулар саны мен провайдер ресурсы — бөлек шектер. Басқа провайдерлердің қалдығы есептелмейді.'],
}
const label=(locale,key)=>labels[key][({ru:1,kk:2})[locale]??0]
const integer=value=>Number.isSafeInteger(value)&&value>=0

// This is a presentation-only guard. The source of truth is the existing
// AssistantBudgetV1 own-actor wire contract, not an inferred provider limit.
// Keep the status parser, admission, consent and request behavior untouched.
function budgetView(value) {
  const {status,budgetReceipt,checking=false,write={}}=value??{}
  const hasCf=status?.recipients?.some(item=>item.provider==='cloudflare')===true
  const providerNamed=hasCf
  const pending=!!(checking || write.pending)
  const fresh=!!status && !pending && !write.revokedRequested && !write.revoked
  const current=!!(fresh && status.available===true && status.consent?.current===true && !status.qaOnly)
  const b=status?.budget
  let provider=null
  if (current && status.recipients.length===1 && hasCf && b &&
      ['available','limited'].includes(b.state) && [b.remainingPercent,b.entitlement,b.accounted,b.held].every(integer) &&
      b.remainingPercent<=100 && b.entitlement<=7000 && typeof b.burst==='boolean' && budgetWindowCurrent(b.resetsAt,budgetReceipt)) {
    const remaining=Math.max(0,b.entitlement-b.accounted-b.held)
    const expected=Math.min(100,Math.floor(100*remaining/Math.max(1,b.entitlement)))
    if (b.remainingPercent===expected && !(b.state==='limited' && b.burst) &&
        !(b.state==='available' && remaining===0 && !b.burst)) provider=b
  }
  // A request-count percentage describes exactly the server's known,
  // separate 15-request fence. A synthetic rehearsal count or an unverified
  // count, over-limit/malformed value, or stale consent is not a balance.
  const personal=current && status.limit===15 && integer(status.used) && status.used<=15 && budgetWindowCurrent(status.resetsAt,budgetReceipt)
    ? {used:status.used,limit:15,percent:Math.floor(100*(15-status.used)/15),resetsAt:status.resetsAt}
    : null
  return {provider,personal,providerNamed,pending,
    // Before consent there is no provider balance to present inline. The
    // menu still shows an explicit unavailable/checking state.
    showCompact:!!(status && status.consent?.current && !write.revokedRequested && !write.revoked),
  }
}

function Reading({name,percent,locale}) {
  return <>
    <span className="sc-ai-budget-name">{name}</span>
    <meter className="sc-ai-budget-meter" min={0} max={100} value={percent} aria-label={name}
      aria-valuetext={label(locale,'left').replace('{percent}',percent)}/>
    <strong className="sc-ai-budget-percent">{percent}%</strong>
  </>
}

function BalanceRows({view,locale,details=false}) {
  const t=key=>label(locale,key)
  const {provider,personal,providerNamed,pending}=view
  return <>
    <div className="sc-ai-budget-row" data-balance="provider">
      {provider ? <>
        <Reading name={t('provider')} percent={provider.remainingPercent} locale={locale}/>
        {provider.state==='limited' && <small className="sc-ai-budget-caption">{t('limited')}</small>}
      </> : <>
        <span className="sc-ai-budget-name">{t(providerNamed?'provider':'general')}</span>
        <small className="sc-ai-budget-caption" role="status">{t(pending?'checking':'unknown')}</small>
      </>}
    </div>
    {(!provider && personal) && <div className="sc-ai-budget-row" data-balance="requests">
      <Reading name={t('requests')} percent={personal.percent} locale={locale}/>
    </div>}
    {details && !provider && !personal && <small className="sc-ai-budget-caption">{t('requestsUnknown')}</small>}
  </>
}

export function CompactAiBudget({value,locale}) {
  const view=budgetView(value)
  if (!view.showCompact || !view.provider) return null
  return <div className="sc-v3-quota-strip sc-ai-budget-strip" data-state={view.provider.state}>
    <BalanceRows view={view} locale={locale}/>
  </div>
}

export function AiBudgetDetails({value,locale}) {
  const view=budgetView(value)
  const {provider,personal}=view
  const t=key=>label(locale,key)
  const number=new Intl.NumberFormat(locale)
  const time=value=>new Intl.DateTimeFormat(locale,{timeZone:'Asia/Almaty',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(value))
  return <section className="sc-ai-budget-details" aria-label={t('details')}>
    <BalanceRows view={view} locale={locale} details/>
    <details className="sc-v3-budget">
      <summary>{t('details')}</summary>
      {provider && <>
        <dl>
          <div><dt>{t('share')}</dt><dd>{number.format(provider.entitlement)}</dd></div>
          <div><dt>{t('spent')}</dt><dd>{number.format(provider.accounted)}</dd></div>
          <div><dt>{t('held')}</dt><dd>{number.format(provider.held)}</dd></div>
        </dl>
        <p>{t(provider.burst?'burst':'noBurst')}</p>
        <p>{t('budgetReset').replace('{time}',time(provider.resetsAt))}</p>
      </>}
      {personal ? <>
        <p>{t('used').replace('{used}',personal.used).replace('{limit}',personal.limit)}</p>
        <p>{t('requestReset').replace('{time}',time(personal.resetsAt))}</p>
      </> : <p>{t('requestsUnknown')}</p>}
      <p>{t('separate')}</p>
    </details>
  </section>
}

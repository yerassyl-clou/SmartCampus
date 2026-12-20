import React, { useEffect, useRef, useState } from 'react'
import { locales, readPreference, translator, writePreference } from '../i18n/locale.js'
import { Glyph } from './Glyph.jsx'
import { Action, Card, ExampleAnswer } from './components.jsx'
import { matchRoute } from './v2Routes.js'
import { AuthCallback, ProtectedPage, SignIn, authConfig } from '../features/auth/WorkspaceAuth.jsx'
import { DemoCourse, DemoHome } from '../features/demo/Demo.jsx'
import { sampleCourseSlug } from '../features/demo/syntheticReplay.js'
import '../styles/shell.css'

function Landing({ t }) {
  return <div className="sc-landing">
    <section className="sc-intro">
      <h1>{t('headline')}</h1>
      <div>
        <p>{t('intro')}</p>
        <div className="sc-actions">
          {authConfig ? <>
            <Action primary href="/signin">{t('google')} <Glyph n="next"/></Action>
            <Action href="/demo">{t('demo')}</Action>
          </> : <>
            <Action primary href="/demo">{t('demo')} <Glyph n="next"/></Action>
            <Action href="/signin">{t('uiHold')}</Action>
          </>}
        </div>
      </div>
    </section>
    <img className="sc-panorama" src="/campus.png" alt={t('panorama')}/>
    <section className="sc-example">
      <div>
        <small><Glyph n="book"/> {t('course')} · {t('synthetic')}</small>
        <h2>{t('question')}</h2>
      </div>
      <div>
        <ExampleAnswer t={t} text={t('answer')}/>
        <Action href={'/demo/course/'+sampleCourseSlug}><Glyph n="file"/>{t('citation')}</Action>
      </div>
    </section>
    <footer><a href="/privacy">{t('privacy')}</a></footer>
  </div>
}

function Page({ route, locale, t, callback }) {
  if (route.access.startsWith('verified')) return <ProtectedPage locale={locale} route={route} t={t} />
  switch (route.id) {
    case 'landing': return <Landing locale={locale} t={t} />
    case 'signIn': return <SignIn t={t} />
    case 'callback': return <AuthCallback t={t} callback={callback} />
    case 'demo': return <DemoHome locale={locale} t={t} />
    case 'demoCourse': return <DemoCourse slug={route.params.slug} locale={locale} t={t} />
    case 'privacy': return <Card narrow>
      <h1>{t('privacy')}</h1><p>{t('privacyText')}</p><p>{t('consentInfo')}</p><p>{t('dataControls')}</p><p>{t('guestReadOnly')}</p>
      <Action href="/demo">{t('demo')}</Action>
    </Card>
    default: return <Card narrow>
      <h1>{t('routeMissing')}</h1><Action href="/" primary>{t('home')}</Action>
    </Card>
  }
}

export default function Shell({ pathname, callback }) {
  const [locale,setLocale] = useState(()=>{
    const preferred = readPreference('sc-v2-locale')
    return locales.includes(preferred) ? preferred : 'en'
  })
  const [theme,setTheme] = useState(()=>readPreference('sc-v2-theme')==='dark'?'dark':'light')
  const t = translator(locale)
  const route = matchRoute(pathname)
  const main = useRef(null)

  useEffect(()=>{
    document.documentElement.lang = locale
    writePreference('sc-v2-locale',locale)
  },[locale])
  useEffect(()=>{
    document.documentElement.dataset.scTheme = theme
    writePreference('sc-v2-theme',theme)
  },[theme])
  const privateRoute = route.access.startsWith('verified-')
  const nav = [
    {href:'/demo',key:'demo',active:route.access==='synthetic'},
    {href:'/signin',key:'signin',active:['signIn','callback'].includes(route.id)},
    {href:'/privacy',key:'privacy',active:route.id==='privacy'},
  ]

  return <div className="sc-shell">
    <a href="#sc-main" className="sc-skip" onClick={event=>{
      event.preventDefault()
      main.current.focus()
    }}>{t('skip')}</a>
    <header className="sc-header">
      <div className="sc-bar">
        <a href="/" className="sc-brand" aria-current={route.id==='landing'?'page':undefined}>
          <img src="/mark.svg" alt="" width="40" height="40" />SmartCampus
        </a>
        <div className="sc-actions sc-preferences">
          <select value={locale} aria-label={t('language')} onChange={event=>setLocale(event.target.value)}>
            {locales.map(value=><option key={value} value={value}>{value.toUpperCase()}</option>)}
          </select>
          <Action aria-pressed={theme==='dark'} aria-label={t('theme')+' · '+t(theme)}
            onClick={()=>setTheme(theme==='light'?'dark':'light')}><Glyph n={theme==='light'?'moon':'sun'}/></Action>
        </div>
        {!privateRoute && <nav aria-label={t('navigation')} className="sc-nav">
          {nav.map(item=><a href={item.href} key={item.key}
            aria-current={item.active?'page':undefined}>{t(item.key)}</a>)}
        </nav>}
      </div>
    </header>
    <main id="sc-main" ref={main} tabIndex="-1">
      <Page route={route} locale={locale} t={t} callback={callback} />
    </main>
  </div>
}

import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import campusImage from '../assets/campus.webp'
import { locales, readPreference, translator, writePreference } from '../i18n/locale.js'
import { Glyph } from './Glyph.jsx'
import { Action, Card, ExampleAnswer, SourceDialog } from './components.jsx'
import { matchRoute } from './v2Routes.js'
import { Analytics } from '@vercel/analytics/react'
import { beforePublicPageview, mayMeasurePage } from './publicAnalytics.js'
import { AuthCallback, ProtectedPage, SignIn, authConfig } from '../features/auth/WorkspaceAuth.jsx'
import { DemoCourse, DemoHome } from '../features/demo/Demo.jsx'
import { readSyntheticCourse, sampleCourseSlug, replaySyntheticAnswer, researchBriefPrompt } from '../features/demo/syntheticReplay.js'
import '../styles/shell.css'

function Landing({ t, locale }) {
  const course = readSyntheticCourse(sampleCourseSlug)
  const example = replaySyntheticAnswer(course.slug, researchBriefPrompt, locale)
  return <div className="sc-landing">
    <section className="sc-intro">
      <h1>{t('headline')}</h1>
      <p>{t('intro')}</p>
      <p className="sc-adult-audience">{t('adultAudience')}</p>
      <Action primary href="/demo"><Glyph n="book"/>{t('tryGuest')}</Action>
    </section>
    <section className="sc-scene" aria-label={t('exampleQuestion')}>
      <img className="sc-panorama" src={campusImage} alt={t('panorama')} fetchpriority="high"/>
      <div className="sc-example">
        <small><Glyph n="chat"/>{t('exampleQuestion')}</small>
        <h2>{t('question')}</h2>
        <ExampleAnswer t={t} text={example.text}/>
        <SourceDialog modal source={example.source} t={t} label={t('citation')}/>
      </div>
    </section>
  </div>
}

function Page({ route, locale, t, callback }) {
  // Ephemeral owner binding for cleanup if this tab's new OAuth login is denied.
  const signingIn = useRef(null)
  if (route.access.startsWith('verified')) return <ProtectedPage signingIn={signingIn} locale={locale} route={route} t={t} />
  switch (route.id) {
    case 'landing': return <Landing locale={locale} t={t} />
    case 'signIn': return <SignIn t={t} />
    case 'callback': return <AuthCallback signingIn={signingIn} t={t} callback={callback} />
    case 'demo': return <DemoHome locale={locale} t={t} />
    case 'demoCourse': return <DemoCourse slug={route.params.slug} locale={locale} t={t} />
    case 'privacy': return <Card narrow className="sc-privacy">
      <h1>{t('privacy')}</h1><p>{t('privacyText')}</p>
      <p>{t('publicTraffic')}</p>
      <h2>{t('adultServiceTerms')}</h2><p>{t('adultAudience')}</p><p>{t('adultDataNotice')}</p>
      <h2>{t('documents')}</h2><p>{t('consentInfo')}</p>
      <h2>{t('accountData')}</h2><p>{t('dataControls')}</p>
      <h2>{t('demo')}</h2><p>{t('guestReadOnly')}</p>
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
  const [path, setPath] = useState(pathname)
  useEffect(() => {
    const navigate = () => setPath(location.pathname)
    window.addEventListener('popstate', navigate)
    return () => window.removeEventListener('popstate', navigate)
  }, [])
  const route = matchRoute(path)
  const main = useRef(null)

  useEffect(()=>{
    document.documentElement.lang = locale
    writePreference('sc-v2-locale',locale)
  },[locale])
  useLayoutEffect(()=>{
    document.documentElement.dataset.scTheme = theme
    writePreference('sc-v2-theme',theme)
  },[theme])
  useEffect(()=>{
    const title = route.access.startsWith('verified') ? null : document.querySelector('main h1')
    document.title = title ? title.textContent+' — SmartCampus' : 'SmartCampus'
  },[locale,route.id])
  const privateRoute = route.access.startsWith('verified-')
  const showSignIn = !privateRoute && !['signIn','callback'].includes(route.id)
  useEffect(() => {
    const root = document.documentElement
    const fit = () => {
      const viewport = window.visualViewport
      const height = viewport?.scale === 1 ? viewport.height : innerHeight
      root.style.setProperty('--viewport', height + 'px')
      root.toggleAttribute('data-short', height <= 480)
    }
    fit()
    window.visualViewport?.addEventListener('resize',fit)
    return () => {
      window.visualViewport?.removeEventListener('resize',fit)
      root.removeAttribute('data-short')
    }
  },[])
  return <div className="sc-shell" data-route={route.id} data-private={privateRoute}>
    {import.meta.env.PROD && import.meta.env.VITE_RELEASE_MODE === 'workspace' && mayMeasurePage() &&
      <Analytics mode="production" beforeSend={beforePublicPageview} />}
    <a href="#sc-main" className="sc-skip" onClick={event=>{
      event.preventDefault()
      main.current.focus()
    }}>{t('skip')}</a>
    <header className="sc-header">
      <div className="sc-bar">
        <a href={privateRoute ? "/app/courses" : "/"} aria-label="SmartCampus" className="sc-brand" aria-current={route.id==='landing'?'page':undefined}>
          <img src="/mark.svg" alt="" width="40" height="40" /><span>SmartCampus</span>
        </a>
        <div className="sc-actions sc-preferences">
          <select value={locale} aria-label={t('language')} onChange={event=>setLocale(event.target.value)}>
            {locales.map(value=><option key={value} value={value}>{value.toUpperCase()}</option>)}
          </select>
          <Action aria-pressed={theme==='dark'} aria-label={t('theme')+' · '+t(theme)}
            onClick={()=>setTheme(theme==='light'?'dark':'light')}><span className="sc-theme-icon" aria-hidden="true"><Glyph n="moon"/><Glyph n="sun"/></span></Action>
          {showSignIn && <Action href="/signin" className={authConfig?'sc-sign':'sc-sign sc-held'} title={authConfig?undefined:t('held')}>{t(authConfig?'signin':'signInInfo')}</Action>}
        </div>
      </div>
    </header>
    <main id="sc-main" ref={main} tabIndex="-1">
      <Page route={route} locale={locale} t={t} callback={callback} />
    </main>
    {!privateRoute && route.id!=='privacy' && <footer className="sc-footer">
      <a href="/privacy">{t('privacy')}</a>
    </footer>}
  </div>
}

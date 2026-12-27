import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Glyph } from './Glyph.jsx'

export function Action({ href, primary, children, className = '', ...props }) {
  const style = 'sc-action' + (primary ? ' sc-primary' : '') + (className ? ' ' + className : '')
  return href
    ? <a className={style} href={href} {...props}>{children}</a>
    : <button type="button" className={style} {...props}>{children}</button>
}

export function Card({ children, narrow, className = '', ...props }) {
  return <section className={`sc-card ${narrow ? 'sc-narrow' : ''} ${className}`} {...props}>{children}</section>
}

export function CourseTabs({ value, change, t, prefix, extraTab=null }) {
  const tabs = useRef(null)
  useLayoutEffect(() => {
    const row = tabs.current
    const active = row.querySelector('[aria-pressed=true]')
    const align = () => {
      row.style.setProperty('--tab-left', active.offsetLeft + 'px')
      row.style.setProperty('--tab-width', active.offsetWidth + 'px')
    }
    align()
    const observer = new ResizeObserver(align)
    observer.observe(row)
    for (const button of row.children) observer.observe(button)
    return () => observer.disconnect()
  }, [value, t, extraTab?.label])
  return <div className="sc-tabs" ref={tabs} role="group" aria-label={t('courseDetails')}>
    {['chat','documents','deadlines'].map(id=>
      <Action key={id} aria-pressed={value===id} aria-controls={prefix+id}
        onClick={()=>change(id)}><Glyph n={id==='documents'?'file':id}/>{t(id==='deadlines'?'courseDates':id)}</Action>)}
    {extraTab && <Action aria-pressed={value===extraTab.id} aria-controls={prefix+extraTab.id}
      onClick={()=>change(extraTab.id)}><Glyph n={extraTab.icon}/>{extraTab.label}</Action>}
  </div>
}

// Delay the visual placeholder only. Assistive technology gets immediate feedback.
export function Loading({ children }) {
  return <div className="sc-loading" role="status">
    {children}<span aria-hidden="true"/>
  </div>
}

export function MoreActions({ label, children }) {
  const root = useRef(null)
  const [open,setOpen] = useState(false)
  useEffect(() => {
    if (!open) return
    const outside = event => {
      if (!root.current?.contains(event.target)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('focusin', outside)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('focusin', outside)
    }
  },[open])
  return <div className="sc-more" ref={root} onKeyDown={e=>{
    if (open && e.key==='Escape') {
      setOpen(false)
      root.current.firstChild.focus()
    }
  }}>
    <Action aria-label={label} title={label} aria-expanded={open} onClick={()=>setOpen(!open)}><Glyph n="more"/></Action>
    {open && <div className="sc-options" onClick={()=>setOpen(false)}>{children}</div>}
  </div>
}

export function ExampleAnswer({ t, text }) {
  const phrase = t('citedDate')
  const start = text.indexOf(phrase)
  return <p>{start < 0 ? text : <>{text.slice(0,start)}<mark>{phrase}</mark>{text.slice(start+phrase.length)}</>}</p>
}

// Keep one passage open. On wide screens both the passage and the conversation
// remain operable. A narrow screen uses the native modal focus boundary.
export function Reader({ t, trigger, close, children, number, modal = false }) {
  const ref = useRef(null)
  const dismiss = useRef(close)
  dismiss.current = close
  useEffect(()=>{
    const node = ref.current
    const wide = matchMedia('(min-width: 1120px)')
    const place = () => {
      if (node.open) node.close()
      if (!modal && wide.matches) node.show()
      else node.showModal()
      node.querySelector('button').focus({preventScroll:true})
    }
    const escape = e => {
      if (e.key==='Escape' && !node.matches(':modal')) dismiss.current()
    }
    let restoreFocus = true
    const outside = e => {
      if (!node.matches(':modal') && !node.contains(e.target) &&
          e.target.closest('button,a,select,summary')) {
        restoreFocus = false
        dismiss.current()
      }
    }
    place()
    wide.addEventListener('change',place)
    document.addEventListener('keydown',escape)
    document.addEventListener('click',outside,true)
    return () => {
      document.removeEventListener('keydown',escape)
      document.removeEventListener('click',outside,true)
      wide.removeEventListener('change',place)
      node.close()
      if (restoreFocus) trigger?.focus({preventScroll:true})
    }
  },[trigger,modal])
  return <dialog ref={ref} className="sc-dialog sc-reader" aria-label={t('source')}
    onCancel={e=>{e.preventDefault();close()}}>
    <div className="sc-reader-title">
      <h2>{number && <span className="sc-index-mark">[{number}]</span>} {t('source')}</h2>
      <Action aria-label={t('close')} onClick={close}><Glyph n="close"/></Action>
    </div>
    <div className="sc-paper">{children}</div>
  </dialog>
}

export function SourceDialog({ source, label, t, deadline, modal }) {
  const [trigger,setTrigger] = useState(null)
  const close = () => setTrigger(null)
  const date = 'November 30'
  const start = source.excerpt.indexOf(date)
  return <>
    <Action className="sc-reference" aria-expanded={!!trigger} aria-haspopup="dialog"
      onClick={event=>setTrigger(event.currentTarget)}><Glyph n="file"/>{label}</Action>
    {trigger && <Reader {...{t,trigger,close,modal}} number={1}>
      <strong>{t('syllabus')}</strong>
      <p className="sc-muted">{t('sourceExample')}</p>
      <blockquote lang={source.originalLanguage}>{start < 0 ? source.excerpt : <>
        {source.excerpt.slice(0,start)}<mark>{date}</mark>{source.excerpt.slice(start+date.length)}
      </>}</blockquote>
      <small>{t('original')}</small>
      {deadline && <Action onClick={()=>{close();deadline()}}><Glyph n="deadlines"/>{t('showDeadline')}</Action>}
    </Reader>}
  </>
}

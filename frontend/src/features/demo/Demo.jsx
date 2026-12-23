import React, { useState } from 'react'
import campusImage from '../../assets/campus.webp'
import { Glyph } from '../../app/Glyph.jsx'
import { Action, Card, CourseTabs, ExampleAnswer, SourceDialog } from '../../app/components.jsx'
import {
  formatDemoDate, readSyntheticCourse, replaySyntheticAnswer, researchBriefPrompt, sampleCourseSlug,
} from './syntheticReplay.js'

function DeadlineCard({ course, locale, t, ...props }) {
  return <Card {...props}>
    <h2>{t('deadlineDashboard')}</h2>
    <ul className="sc-list">
      {course.deadlines.map(item=><li key={item.sourceSection+item.title.en}>
        <strong>{item.title[locale]}</strong>
        <time dateTime={item.date}>{formatDemoDate(item.date,locale)}</time>
        <span className="sc-muted">{t('extracted')}</span>
      </li>)}
    </ul>
  </Card>
}

export function DemoHome({ locale, t }) {
  const course = readSyntheticCourse(sampleCourseSlug)
  return <div className="sc-demo-home">
    <p className="sc-muted">{t('synthetic')}</p>
    <h1>{t('courses')}</h1>
    <p>{t('guestIntro')}</p>
    <img className="sc-echo" src={campusImage} width="2172" height="724" loading="lazy" decoding="async" alt=""/>
    <div className="sc-index">
      <section>
        <h2><Glyph n="book"/> {course.title[locale]}</h2>
        <p>{t('syllabus')}</p>
        <Action href={'/demo/course/'+course.slug} primary>{t('openCourse')}</Action>
      </section>
      <DeadlineCard course={course} locale={locale} t={t} />
    </div>
    <p className="sc-muted">{t('guestReadOnly')}</p>
  </div>
}

export function DemoCourse({ slug, locale, t }) {
  const [view,setView] = useState('chat')
  const [prompt,setPrompt] = useState(null)
  const course = readSyntheticCourse(slug)
  if (!course) return <Card narrow>
    <h1>{t('unknownCourse')}</h1>
    <Action href="/demo">{t('backCourses')}</Action>
  </Card>
  const reply = replaySyntheticAnswer(slug,prompt,locale)
  // Only the authored example has an explicit section-to-assignment link.
  const deadline = course.deadlines.some(row=>row.sourceSection===course.syllabus.section)
    ? () => {
      setView('deadlines')
      requestAnimationFrame(()=>document.querySelector('[aria-controls="pane-deadlines"]')?.focus())
    } : undefined
  return <div className="sc-study sc-demo">
    <div className="sc-between">
      <a href="/demo"><Glyph n="back"/> {t('backCourses')}</a>
      <small>{t('synthetic')}</small>
    </div>
    <h1>{course.title[locale]}</h1>
    <CourseTabs value={view} change={setView} prefix="pane-" t={t}/>
    <div className="sc-course-grid">
      <Card id="pane-documents" data-active={view==='documents'}>
        <h2>{t('syllabus')}</h2>
        <SourceDialog {...{deadline,t}} source={course.syllabus} label={t('source')}/>
      </Card>
      <Card id="pane-chat" data-active={view==='chat'}>
        <div className="sc-question">
          <small>{t('exampleQuestion')}</small>
          <h2>{t('question')}</h2>
          {!reply && <Action primary onClick={()=>{
            setPrompt(researchBriefPrompt)
            requestAnimationFrame(()=>document.querySelector('.sc-answer button')?.focus())
          }}><Glyph n="play"/>{t('samplePrompt')}</Action>}
        </div>
        <div role="status" className={reply ? 'sc-answer' : 'sc-muted'}>
          {reply ? <>
            <strong>{t('answerLabel')}</strong>
            <ExampleAnswer t={t} text={reply.text}/>
            <SourceDialog {...{deadline,t}} source={reply.source} label={t('citation')}/>
          </> : <p>{t('replayHint')}</p>}
        </div>
      </Card>
      <DeadlineCard id="pane-deadlines" data-active={view==='deadlines'} {...{course,locale,t}}/>
    </div>
  </div>
}

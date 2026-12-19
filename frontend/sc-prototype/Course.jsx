import React, { useState, useRef, useEffect } from "react";
import { use, I, B, Reader, Stamp, sources, guest, courses, deadlines, proposal, due } from "./ui";

export function Evidence({ action = "view", src = "brief", view, initial = false, available = true }) {
  const { t } = use(), [open, set] = useState(initial), origin = useRef(), line = t(src === "notes" ? "fileReply" : src === "brief" ? "answer" : "reply").split(t("dateText"));
  const citation = useRef(), [pinned, pin] = useState(initial);
  const close = () => {
    set(false);
    pin(false);
    requestAnimationFrame(() => (origin.current || citation.current)?.focus());
  };
  function reveal(e) {
    origin.current = e.currentTarget;
    pin(false);
    set(!open || pinned);
  }
  return <>
    <div className="author row"><img src="./mark.svg" alt="" width="28" />SmartCampus</div>
    <p className="answer">{line[0]}<span className="anchor">
    {src !== "notes" && <><mark>{t("dateText")}</mark>.</>}{available && <button ref={citation} className="cite" aria-label={"1: " + t("source") + " " + t(sources[src].file)} aria-expanded={open} onClick={reveal}>1</button>}</span>{line[1]?.replace(/^\./, "")}</p>
    {available ? <>
    <div className="actions row">
    <B c="link" icon="book" aria-expanded={open} onClick={reveal}>
    {src === "brief" ? t("ref") : src === "notes" ? t("notes") + " §1" : t("planRef")}</B>
    {view && <B c="link" icon="deadlines" onClick={view} k={action} />}</div>
    {open && <Reader src={src} inline={pinned} close={close} />}</> : <small>{t("sourceGone")}</small>}</>;
}

export function Conversation({ messages, view, files, initial, retry }) {
  const { t, tasks, student, candidate } = use();
  return messages.map(({ q, src, status, removed }, i) => <article key={q + ":" + i} className="turn">
    <div className="question">{t(q)}</div>
    {status ? <div role="status" className="feedback">{t(status)}{status === "provider" && <B k="retry" onClick={retry} />}</div> : <Evidence src={src} initial={initial && i === 0} available={!removed && files.includes(sources[src].file)} action={src === "plan" && candidate ? "review" : "view"} view={view && (!student || tasks.some((x) => x.src === src) || src === "plan" && candidate) && ((e) => src === "plan" && candidate ? location.hash = deadlines + "?review=plan" : view(src, e.currentTarget))} />}</article>);
}

export function Course({ current = { id: "research", name: "course", files: ["syllabus"] }, messages = [{ q: "question", src: "brief" }], tools, composer, older, retry }) {
  const { t, student, small, mid, state, tasks = [], fmt, path } = use(), [pane, select] = useState(state === "deadline" ? "deadlines" : ["documents", "interrupted", "pending", "uploading", "processing", "failed", "unsupported", "large", "ready"].includes(state) ? "documents" : "chat"), [doc, setDoc] = useState(null), [selected, focus] = useState(state === "deadline" ? "brief" : null), [play, setPlay] = useState(state === "start" ? "start" : "done"), origin = useRef(), pos = useRef(), row = useRef(), timer = useRef();
  const scroll = useRef({});
  useEffect(() => {
    if (mid && pane === "deadlines") {
      const escape = (e) => {
        if (e.key === "Escape") select("chat");
      };
      window.addEventListener("keydown", escape);
      return () => window.removeEventListener("keydown", escape);
    }
  }, [pane, mid]);
  function switchPane(k) {
    scroll.current[pane] = window.scrollY;
    select(k);
    requestAnimationFrame(() => window.scrollTo(0, scroll.current[k] || 0));
  }
  const list = student ? tasks.filter((x) => x.cid === current.id).sort((a, b) => a.date.localeCompare(b.date)) : [due];
  useEffect(() => () => clearTimeout(timer.current), []);
  function view(src, button) {
    pos.current = window.scrollY;
    origin.current = button;
    focus(src);
    select("deadlines");
    scroll.current.chat = pos.current;
    requestAnimationFrame(() => row.current?.focus());
  }
  function back() {
    select("chat");
    focus(null);
    requestAnimationFrame(() => {
      window.scrollTo(0, pos.current || 0);
      origin.current?.focus({ preventScroll: true });
    });
  }
  function replay() {
    setPlay("loading");
    timer.current = setTimeout(() => setPlay("done"), 650);
  }
  return <main className="wrap workspace" data-pane={pane}>
    <div className="courseTitle row">
    <B icon="back" to={student ? courses : "/demo"} k="courses" />
    <h1 className="grow">{t(current.name)}</h1>
    {mid && <B c="outline" icon="deadlines" k="deadlines" onClick={() => select(pane === "deadlines" ? "chat" : "deadlines")} />}</div>
    <small className="narrow row">
    <I n="read" />
    {t(student ? "sim" : "read")}</small>
    <nav className="tabs">{["documents", "chat", "deadlines"].map((k) => <B key={k} k={k} aria-pressed={pane === k} onClick={() => switchPane(k)} />)}</nav>
    <div className="split">
    <aside className="documents">
    <h2>{t("documents")} <span>{current.files.length}</span></h2>
    {current.files.map((f) => <button key={f} className="file row" onClick={() => setDoc(doc === f ? null : f)} aria-expanded={doc === f}>
    <span className={"cover " + f}>
    <I n="file" /></span>
    <span className="grow">{t(f)}
    <small>
    {f === "notes" ? "DOCX" : "PDF"}{student ? " / " + t("ready") : " / 2026"}</small></span>
    <I n="next" /></button>)}{!current.files.length && <small>{t("empty")}</small>}{doc && !doc.startsWith("due") && current.files.includes(doc) && <Reader src={doc === "notes" ? "notes" : "brief"} close={() => setDoc(null)} />}{tools || <>
    <h2 className="ruled">{t("history")}</h2>
    <B icon="chat" c="active" k="prompt" onClick={() => {
    select("chat");
    replay();
  }} /></>}</aside>
    <section className="chat">
    <div className="chatTop row">
    <h2 className="grow">{t("courseChat")}</h2>{older}{!student && play !== "start" && <B k="replay" icon="replay" disabled={play === "loading"} onClick={replay} />}</div>
    <div className="conversation" aria-live="polite">
    {play === "start" ? <>
    <h2>{t("question")}</h2><p>{t("replayHint")}</p>
    <B c="primary" k="samplePrompt" icon="play" onClick={replay} /></> : <Conversation messages={play === "loading" ? [{ q: "question", status: "loading" }] : messages} view={view} files={current.files} initial={!student && !small && state !== "closed" && state !== "start"} retry={retry} />}</div>{composer}</section>
    <aside className="due">
    <div className="row">
    <h2 className="grow">{t("deadlines")}</h2>
    {mid && <B c="square" k="" icon="close" aria-label={t("close")} onClick={() => select("chat")} />}</div>
    {list.map((x) => <div key={x.id} tabIndex={-1} ref={selected === x.src ? row : null} className={"event " + (selected === x.src ? "selected" : "")}>
    <div className="row">
    <Stamp date={x.date} />
    <div>
    <strong>{t(x.name)}</strong>
    <small>
    {x.done ? t("completed") : fmt(x.date, { weekday: "long" }) + " / " + x.date.slice(0, 4)}</small></div></div>
    {x.src && current.files.includes(sources[x.src].file) && <B c="link" icon="file" onClick={() => setDoc(doc === "due" + x.id ? null : "due" + x.id)}>
    {x.src === "brief" ? t("ref") : t("planRef")}</B>}{doc === "due" + x.id && current.files.includes(sources[x.src]?.file) && <Reader src={x.src} close={() => setDoc(null)} />}</div>)}{!list.length && <p>{t("noDate")}</p>}{selected && <B c="link" icon="back" k="back" onClick={back} />}{student && <B c="outline" k="all" to={deadlines} />}</aside></div></main>;
}

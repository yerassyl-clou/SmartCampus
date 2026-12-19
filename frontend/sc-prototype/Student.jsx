import React, { useEffect, useState, useRef } from "react";
import { B, I, Modal, Reader, Stamp, use, courses, course, deadlines, sources, proposal } from "./ui";
import { Rail } from "./Pages";
import { Course } from "./Course";

export function StudentCourse({ current, tid }) {
  const { t, threads, patch, drafts, uploads, show, state, path, serial, classes, tasks, candidate } = use(), cid = current.id, root = courses + "/" + cid, history = threads[cid] || {}, id = tid || Object.keys(history)[0] || "first", messages = history[id] || [], draft = drafts[cid + ":" + id] || "", phase = uploads[cid], list = useRef(null);
  const [old, more] = useState(false), [scroll, scrollTo] = useState(false);
  const write = (messages2, n = id) => patch((p) => ({ threads: { ...p.threads, [cid]: { ...p.threads[cid], [n]: messages2 } } }));
  const type = (text) => patch((p) => ({ drafts: { ...p.drafts, [cid + ":" + id]: text } }));
  const busy = messages.at(-1)?.status === "loading", locked = ["quota", "provider"].includes(messages.at(-1)?.status);
  useEffect(() => {
    if (!busy) return;
    const timer = setTimeout(() => {
      const q = messages.at(-1).q, text = t(q).toLowerCase(), src = text === t("fileQuestion").toLowerCase() || /what should i bring/.test(text) ? "notes" : /(interview plan|план интервью|сұхбат жоспары)/.test(text) ? "plan" : /(research brief|план исследования|зерттеу жоспары)/.test(text) ? "brief" : null;
      const supported = src && current.files.includes(sources[src].file) && (src === "notes" || /(when|due|deadline|include|когда|сдать|қашан|мерзім)/.test(text));
      write([...messages.slice(0, -1), supported ? { q, src } : { q, status: "insufficient" }]);
      scrollTo(true);
    }, 720);
    return () => clearTimeout(timer);
  }, [busy, id, current.files]);
  useEffect(() => {
    if (scroll) {
      list.current?.scrollIntoView({ block: "end" });
      scrollTo(false);
    }
  }, [scroll]);
  function send(e) {
    e.preventDefault();
    if (!draft.trim() || busy || locked) return;
    write([...messages, { q: draft.trim(), status: "loading" }]);
    type("");
    scrollTo(true);
    if (!tid) location.hash = root + "/chats/" + id;
  }
  function start() {
    const n = "t" + serial;
    write([], n);
    patch({ serial: serial + 1 });
    location.hash = root + "/chats/" + n;
  }
  const tools = <>
    <small>{t("uploadingInfo")}</small>
    {phase && <div className="progress" role="status">
    <strong>
    {phase === "failed" ? "Scan.pdf" : phase === "large" ? "Portfolio.pdf" : phase === "unsupported" ? "Notes.txt" : "Field notes.docx"}</strong><p>{t(phase)}</p>{["pending", "uploading", "processing"].includes(phase) ? <progress /> : <B icon="replay" k={phase === "interrupted" ? "resume" : "retry"} onClick={() => ["large", "unsupported", "failed"].includes(phase) ? show("choose", current) : patch({ uploads: { ...uploads, [cid]: "processing" } })} />}
    <B icon="close" c="square" aria-label={t("cancel")} onClick={() => patch({ uploads: { ...uploads, [cid]: null } })} /></div>}
    <B c="outline wide" icon="plus" k="upload" disabled={!!phase || current.files.includes("notes")} onClick={() => show("choose", current)} />
    {current.files.length > 0 && <B k="manage" icon="more" onClick={() => show("manage", current)} />}
    <h2 className="ruled">{t("history")}</h2>
    <B icon="plus" k="newChat" c="wide outline" onClick={start} />
    {Object.entries(history).reverse().map(([key, msg]) => <B icon="chat" c={"wide " + (key === id ? "active" : "")} key={key} to={root + "/chats/" + key}>
    {key === "brief" && msg[0]?.src === "brief" ? t("prompt") : t(msg[0]?.q || "newChat").slice(0, 44)}</B>)}</>;
  const composer = <div className="composer" ref={list}>{!messages.length && <p>{t("emptyChat")}</p>}{!messages.some((x) => x.src === "brief") && current.files.includes("syllabus") && <B c="link" k="question" onClick={() => type(t("question"))} />} {!messages.some((x) => x.src === "plan") && current.files.includes("syllabus") && <B c="link" k="plan" onClick={() => type(t("plan"))} />} {!messages.some((x) => x.src === "notes") && current.files.includes("notes") && <B c="link" k="fileQuestion" onClick={() => type(t("fileQuestion"))} />}
    <form className="row" onSubmit={send}>
    <textarea className="grow" maxLength="800" rows="2" value={draft} onChange={(e) => type(e.target.value)} placeholder={t("ask")} aria-label={t("ask")} onKeyDown={(e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) send(e);
  }} /><B c="primary square" icon="send" aria-label={t("send")} type="submit" disabled={!draft.trim() || busy || locked} /></form></div>;
  const older = id === "brief" && messages.length > 0 && !old && <B c="earlier" k="older" onClick={() => more(true)} />;
  return <Course current={current} tools={tools} messages={old ? [{ q: "askOlder", status: "insufficient" }, ...messages] : messages} composer={composer} older={older} retry={() => write([...messages.slice(0, -1), { ...messages.at(-1), status: "loading" }])} />;
}

export function Dates() {
  const { t, classes, tasks, patch, show, fmt, candidate, state } = use(), [filter, set] = useState(""), [reading, read] = useState(state === "candidate" || location.hash.includes("review=plan") ? "plan" : null);
  const groups = { overdue: [], today: [], upcoming: [], completed: [] }, today = "2026-11-26";
  tasks.filter((x) => !filter || x.cid === filter).sort((a, b) => a.date.localeCompare(b.date)).forEach((x) => groups[x.done ? "completed" : x.date < today ? "overdue" : x.date === today ? "today" : "upcoming"].push(x));
  const get = (id) => classes.find((x) => x.id === id), toggle = (src) => read(src === reading ? null : src);
  const source = (src, ok) => !ok ? <small>{t("sourceGone")}</small> : <>
    <B icon="book" c="link" onClick={() => toggle(src)} aria-expanded={reading === src}>{t(sources[src].file)} §{sources[src].section}</B>
    {reading === src && <Reader src={src} close={() => read(null)} />}</>;
  const decide = (accept) => {
    read(null);
    patch({ tasks: accept ? [...tasks, proposal] : tasks, candidate: false }, accept ? "successful" : "rejected");
  };
  return <Rail>
    <div className="row pageTitle">
    <h1 className="grow">{t("deadlines")}</h1>
    <B icon="plus" c="primary" k="addDeadline" disabled={!classes.length} onClick={() => show("add", { cid: filter || classes[0].id })} /></div>
    <div className="row filter">
    <select aria-label={t("courses")} value={filter} onChange={(e) => set(e.target.value)}>
    <option value="">{t("courses")}</option>
    {classes.map((x) => <option value={x.id} key={x.id}>{t(x.name)}</option>)}</select>
    <small>{fmt(today)} / Almaty</small></div>
    <div className="indexGrid dates">
    <div>{!Object.values(groups).flat().length && <p>{t("noDate")}</p>}{Object.entries(groups).map(([k, items]) => !!items.length && <section key={k} className={"group " + k}>
    <h2>{t(k)} <span>{items.length}</span></h2>
    {items.map((x) => <div className="task row" key={x.id}>
    <B c={"square check " + (x.done ? "checked" : "")} aria-label={t(x.done ? "reopen" : "complete") + ": " + t(x.name)} onClick={() => patch({ tasks: tasks.map((y) => y === x ? { ...x, done: !x.done } : y) }, x.done ? "reopen" : "completed")}>
    {x.done && <I n="check" />}</B>
    <div className="grow">
    <strong>{t(x.name)}</strong>
    <small>{t(get(x.cid)?.name)}{!x.src ? " / " + t("manual") : ""}</small>
    {x.src && source(x.src, get(x.cid)?.files.includes(sources[x.src].file))}</div>
    <time>{fmt(x.date)}</time>{!x.src ? <B icon="more" c="square" aria-label={t("more") + " " + t(x.name)} onClick={() => show("task", x)} /> : <span className="space" />}</div>)}</section>)}</div>
    {get("research") && (!filter || filter === "research") && <section className="candidates">
    <h2>{t("candidates")}</h2>
    <small>{t(get("research").name)}</small>
    {candidate && <>
    <h3>{t("candidateTitle")}</h3>
    <strong>{fmt(proposal.date)}</strong>
    <div>{source("plan", get("research").files.includes("syllabus"))}</div><p>{t("saveHint")}</p>
    <div className="row">
    <B k="confirm" c="primary" onClick={() => decide(true)} />
    <B k="reject" onClick={() => decide(false)} /></div></>}
    <h3>{t("undated")}</h3>{source("week", get("research").files.includes("syllabus"))}</section>}</div></Rail>;
}

export function Editor({ modal, close }) {
  const { t, classes, uploads, patch, tasks, serial, threads } = use(), { kind, item = {} } = modal, [name, setName] = useState(t(item.name) || ""), [date, setDate] = useState(item.date || ""), [cid, setCid] = useState(item.cid || classes[0]?.id), [step, setStep] = useState(kind), [file, setFile] = useState(null);
  const title = { options: "more", task: "more", create: "addCourse", delete: "remove", manage: "documents", add: "addDeadline" }[step] || step;
  function save(e) {
    e.preventDefault();
    if (!name.trim()) return;
    const x = { ...item, name: name.trim(), id: item.id || "local" + serial }, update = (arr, v) => item.id ? arr.map((a) => a.id === v.id ? v : a) : [...arr, v];
    patch({ ...["add", "edit"].includes(step) ? { tasks: update(tasks, { ...x, cid, date }) } : { classes: update(classes, { files: [], ...x }) }, serial: serial + 1 }, "successful");
    close();
  }
  function remove() {
    if (file) patch({ threads: { ...threads, [item.id]: Object.fromEntries(Object.entries(threads[item.id] || {}).map(([key, lines]) => [key, lines.map((m) => sources[m.src]?.file === file ? { ...m, removed: true } : m)])) }, classes: classes.map((x) => x.id === item.id ? { ...x, files: x.files.filter((f) => f !== file) } : x), ...file === "syllabus" && item.id === "research" ? { candidate: false } : {} }, "removedOk");
    else if (item.cid) patch({ tasks: tasks.filter((x) => x.id !== item.id) }, "removedOk");
    else patch({ classes: classes.filter((x) => x.id !== item.id), tasks: tasks.filter((x) => x.cid !== item.id) }, "removedOk");
    close();
  }
  return <Modal title={t(title)} close={close}>
    {step === "choose" ? <><p>{t("offline")} {t("uploadingInfo")}</p>{[["pending", "Field notes.docx / 1.2 MB"], ["unsupported", "Notes.txt"], ["large", "Portfolio.pdf / 12 MB"], ["failed", "Scan.pdf"]].map(([key, label]) => <B key={key} c="wide outline" icon="file" onClick={() => {
    patch({ uploads: { ...uploads, [item.id]: key } });
    close();
  }}>{label}</B>)}</> : step === "manage" ? item.files.map((f) => <B key={f} c="wide danger" icon="remove" onClick={() => {
    setFile(f);
    setStep("delete");
  }}>{t("remove")}: {t(f)}</B>) : step === "delete" ? <><p>{t(file || item.name)}</p><p>{t("removeInfo")}</p>
    <B c="destructive" k="remove" onClick={remove} />
    <B k="cancel" onClick={close} /></> : ["task", "options"].includes(step) ? <>
    <B c="wide" k={step === "task" ? "edit" : "rename"} icon="edit" onClick={() => setStep(step === "task" ? "edit" : "rename")} />
    <B c="wide danger" icon="remove" k="remove" onClick={() => setStep("delete")} /></> : <form onSubmit={save}>
    <label>{t("label")}
    <input maxLength="92" required value={name} onChange={(e) => setName(e.target.value)} /></label>{["add", "edit"].includes(step) && <>
    <label>{t("courseDetails")}<select value={cid} onChange={(e) => setCid(e.target.value)}>
    {classes.map((x) => <option key={x.id} value={x.id}>{t(x.name)}</option>)}</select></label>
    <label>{t("date")}
    <input type="date" required min="2020-01-01" max="2099-12-31" value={date} onChange={(e) => setDate(e.target.value)} /></label></>}
    <B c="primary" type="submit" k="save" disabled={!name.trim()} />
    <B k="cancel" onClick={close} /></form>}</Modal>;
}

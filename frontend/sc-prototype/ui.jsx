import React, { createContext, useContext, useEffect, useRef, useState } from "react";
import { copy } from "./words";
export const Context = createContext(null), use = () => useContext(Context);
export const guest = "/demo/course/design-research", courses = "/app/courses", course = courses + "/research", thread = course + "/chats/brief", deadlines = "/app/deadlines", settings = "/app/settings";
export const sources = { brief: { file: "syllabus", section: 3, start: "Research brief — ", end: ", 2026. Include your research question and two interview prompts." }, notes: { file: "notes", section: 1, text: "Bring a pencil and a notebook." }, plan: { file: "syllabus", section: 4, start: "Interview plan — ", end: ", 2026. Bring one participant profile and a draft consent script." }, week: { file: "syllabus", section: 5, text: "Peer critique — Week 8." } };
export const due = { id: "brief", name: "brief", date: "2026-11-30", cid: "research", src: "brief" };
export const proposal = { ...due, id: "plan", name: "candidateTitle", src: "plan" };
const paths = { back: "M10 6l-6 6 6 6M4 12h16", next: "M9 6l6 6-6 6", down: "M6 9l6 6 6-6", moon: "M21 13A9 9 0 1 1 11 3a8 8 0 0 0 10 10Z", sun: "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2", globe: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M2 12h20M12 2q-9 10 0 20 9-10 0-20", read: "M2 12Q12-3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0", chat: "M21 11a9 9 0 0 1-13 8l-5 2 1-6a9 9 0 1 1 17-4Z", file: "M5 2h9l5 5v15H5ZM14 2v6h5M9 12h6m-6 4h5", deadlines: "M5 5h14q2 0 2 2v13H3V7q0-2 2-2ZM7 3v4m10-4v4M3 10h18M7 14h2m3 0h2", replay: "M3 4v6h6M3 10a9 9 0 1 1 2 8", close: "M6 6l12 12M18 6 6 18", plus: "M5 12h14M12 5v14", send: "M12 20V4M5 11l7-7 7 7", courses: "M3 4h6l3 3h9v13H3ZM3 10h18", settings: "M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0", more: "M5 12h.3m6.5 0h.4m6.5 0h.3", check: "M4 12l5 5L20 6", play: "M6 3l14 9-14 9Z", edit: "M4 20l4-1L21 6l-4-4L4 15ZM14 5l4 4", remove: "M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7", book: "M2 5Q8 3 12 6q4-3 10-1v14q-6-2-10 1-4-3-10-1ZM12 6v14" };

export function I({ n }) {
  return <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth={n === "more" ? 3.5 : 1.75} strokeLinecap="round" strokeLinejoin="round"><path d={paths[n]} /></svg>;
}

export function B({ to, icon, k, children, c = "", ...rest }) {
  const { t } = use(), Tag = to ? "a" : "button";
  return <Tag className={"btn " + c} {...to ? { href: "#" + to } : { type: "button" }} {...rest}>{icon && <I n={icon} />}{k ? t(k) : children}</Tag>;
}

export function Prefs() {
  const { lang, setLang, dark, setDark, t } = use();
  return <div className="prefs row">
    <label className="row">
    <I n="globe" />{lang.toUpperCase()}<I n="down" />
    <select aria-label={t("language")} value={lang} onChange={(e) => setLang(e.target.value)}>{["en", "ru", "kk"].map((l) => <option value={l} key={l}>{l.toUpperCase()}</option>)}</select></label>
    <B c="square" aria-label={t(dark ? "light" : "dark")} onClick={() => setDark(!dark)}>
    <span className="row" key={String(dark)}>
    <I n={dark ? "sun" : "moon"} /></span></B></div>;
}

export function Header() {
  const { t, student, path, state } = use();
  const notice = path === "/app/admin" && state && state !== "denied" ? "sampleAdmin" : student ? "sim" : "read";
  return <header>
    <div className="wrap row">
    <a className="brand row" href={"#" + (student ? courses : "/")}><img src="./mark.svg" alt="" width="34" />SmartCampus</a>
    <div className="grow" />{(student || path.startsWith("/demo")) && <small className="notice row">
    <I n="read" />{t(notice)}</small>}<Prefs />
    {student ? <B to={settings} c="square" icon="settings" aria-label={t("settings")} /> : path != "/signin" && <B c="outline login" to="/signin" k="signin" />}</div>{(path === "/demo" || student && !path.startsWith(courses + "/") && path !== "/app/admin") && <small className="wrap row narrow">
    <I n="read" />{t(notice)}</small>}</header>;
}

export function Modal({ title, close, children, sheet }) {
  const ref = useRef();
  const { t } = use();
  useEffect(() => {
    const el = ref.current, prior = document.activeElement;
    el.showModal();
    return () => {
      el.close();
      if (prior?.isConnected) prior.focus({ preventScroll: true });
    };
  }, []);
  return <dialog ref={ref} aria-label={title} className={sheet ? "sheet" : ""} onCancel={(e) => {
    e.preventDefault();
    close();
  }}><div className="row"><h2 className="grow">{title}</h2><B icon="close" k="close" onClick={close} /></div>{children}</dialog>;
}

export function Reader({ src, close, inline = false }) {
  const { t, small } = use(), s = sources[src], ref = useRef(), origin = useRef(document.activeElement);
  useEffect(() => {
    if (ref.current && !inline) {
      ref.current.focus({ preventScroll: true });
      ref.current.scrollIntoView({ block: "nearest" });
    }
  }, [src, inline]);
  const body = <>
    <div className="row">
    <I n="file" />
    <strong>
    {src === "brief" ? t("ref") : t(s.file) + " §" + s.section}</strong></div><blockquote lang="en">{s.text || <>{s.start}<mark>November 30</mark>{s.end}</>}</blockquote>
    <small>{t("original")}</small></>;
  return small ? <Modal sheet title={t("source")} close={close}>
    <Prefs />{body}</Modal> : <section tabIndex={-1} ref={ref} className="reader" aria-label={t("source")} onKeyDown={(e) => {
    if (e.key === "Escape") {
      close();
      origin.current?.focus();
    }
  }}><B c="square" icon="close" aria-label={t("close")} onClick={() => {
    close();
    origin.current?.focus();
  }} />{body}</section>;
}

export function Stamp({ date }) {
  const { fmt } = use();
  return <time className="stamp" dateTime={date}><strong>{date.slice(-2)}</strong>{fmt(date, { month: "short" }).replace(".", "")}</time>;
}

export function provider(lang) {
  return { lang, t: (key) => copy[key]?.[["en", "ru", "kk"].indexOf(lang)] ?? key, fmt: (date, opts = { day: "numeric", month: "short", year: "numeric" }) => new Intl.DateTimeFormat(lang, { ...opts, timeZone: "Asia/Almaty" }).format(/* @__PURE__ */ new Date(date + "T06:00Z")) };
}

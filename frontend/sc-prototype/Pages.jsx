import React, { useState, useEffect } from "react";
import { B, I, Stamp, use, courses, course, deadlines, settings, guest, due } from "./ui";
import { Evidence } from "./Course";

export function Landing() {
  const { t } = use();
  return <main className="landing wrap">
    <section className="intro">
    <h1>{t("headline")}</h1>
    <div><p>{t("intro")}</p>
    <B k="demo" c="primary" to="/demo" /></div></section><img className="panorama" src="./SmartCampus_Cover.png" alt={t("alt")} />
    <div className="example">
    <div>
    <small className="row">
    <I n="book" />{t("course")}</small>
    <h2>{t("question")}</h2></div>
    <div>
    <Evidence view={() => location.hash = guest + "?state=deadline"} /></div></div><footer>
    <B k="privacy" to="/privacy" /></footer></main>;
}

export function Rail({ children }) {
  const { student, path, t } = use();
  return <main className="wrap rail">
    <nav aria-label={t("navigation")}>{(student ? [[courses, "courses"], [deadlines, "deadlines"], [settings, "settings"]] : [["/demo", "courses"], ["/signin", "signin"], ["/privacy", "privacy"]]).map(([to, k]) => <B key={k} c={path === to ? "active" : ""} icon={k === "privacy" ? "file" : k === "signin" ? "read" : k} k={k} to={to} />)}</nav>
    <div>{children}</div></main>;
}

export function CourseIndex() {
  const { classes, tasks, t, student, state, fmt, show } = use(), [status, set] = useState(state);
  useEffect(() => {
    if (status === "loading") {
      const id = setTimeout(() => set(null), 950);
      return () => clearTimeout(id);
    }
  }, [status]);
  const items = student ? classes : [{ id: "research", name: "course", files: ["syllabus"] }], list = (student ? tasks : [due]).filter((x) => !x.done && x.date >= "2026-11-26").sort((a, b) => a.date.localeCompare(b.date));
  return <Rail>
    <div className="pageTitle row">
    <h1 className="grow">{t("courses")}</h1>
    {student && <B k="addCourse" icon="plus" disabled={status === "quota" || items.length >= 10} c="primary" onClick={() => show("create")} />}</div>{!student && <><p>{t("guestIntro")}</p><img className="echo" src="./SmartCampus_Cover.png" alt="" /></>}{["quota", "success", "error", "loading"].includes(status) && <p role="status">
    {t(status === "success" ? "successful" : status)} {status === "error" && <B k="retry" onClick={() => set("loading")} />}</p>}{!["loading", "error"].includes(status) && <div className="indexGrid">
    <div>{!items.length && <p>{t("empty")}</p>}{items.map((x, i) => {
    const next = list.find((y) => y.cid === x.id);
    return <div className="courseRow row" key={x.id}>
      <a className="row grow" href={"#" + (student ? courses + "/" + x.id : guest + "?state=start")}>
      <span className={"book b" + i % 3}>
      <I n="book" /></span>
      <span className="grow">
      <h2>{t(x.name)}</h2>
      <small>{t("documents")}: {x.files.length} {next ? " / " + t("nearest") + ": " + fmt(next.date) : ""}</small></span>
      <I n="next" /></a>
      {student && <B icon="more" c="square" aria-label={t("more") + " " + t(x.name)} onClick={() => show("options", x)} />}</div>;
  })}</div>
    <section>
    <h2>{t("upcoming")}</h2>{!list.length && <p>{t("noDate")}</p>}{list.map((x) => <a key={x.id} href={"#" + (student ? deadlines : guest + "?state=deadline")} className="event row">
    <Stamp date={x.date} />
    <div>
    <strong>{t(x.name)}</strong>
    <small>{t(items.find((c) => c.id === x.cid)?.name)}</small></div></a>)}{student && <B k="all" c="link" to={deadlines} />}</section></div>}</Rail>;
}

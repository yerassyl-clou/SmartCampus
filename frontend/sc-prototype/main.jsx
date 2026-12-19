import React, { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import { Context, Header, provider, guest, courses, course, thread, settings, deadlines, use, I, B } from "./ui";
import { Course } from "./Course";
import { Landing, CourseIndex } from "./Pages";
import { Access, Settings, Admin, Panel, Legacy } from "./Access";
import { Dates, Editor, StudentCourse } from "./Student";
import { Review } from "./Review";
import { seed, states } from "./model";
import "./styles.css";
import "./pages.css";
function Page() {
  const { path, state, student, classes, threads, consent, signed, deleted: isDeleted, t } = use();
  if (path === "/") return <Landing />;
  if (path === "/review") return <Review />;
  if (path === "/legacy") return <Legacy />;
  if (path === guest) return <Course />;
  if (path === "/demo") return <CourseIndex />;
  if (path === "/app/admin") return <Admin />;
  if (["/privacy", "/signin", "/auth/callback"].includes(path) || student && (consent !== "current" || !signed && path !== settings)) return <Access />;
  if (path === settings) return signed || state === "deleted" || isDeleted ? <Settings /> : <Access />;
  if (path === deadlines) return <Dates />;
  if (path === courses) return <CourseIndex />;
  const match = path.match(/^\/app\/courses\/([\w-]+)(?:\/chats\/([\w-]+))?$/), current = classes.find((x) => x.id === match?.[1]), tid = match?.[2];
  if (current && (!tid || Object.hasOwn(threads[current.id] || {}, tid))) return <StudentCourse current={current} tid={tid} />;
  return <Panel title={student ? "denied" : path.startsWith("/demo/") ? "unknownCourse" : "routeMissing"}><B k="home" to="/" /></Panel>;
}
function route() {
  const [path, q] = (location.hash.slice(1) || "/").split("?");
  const requested = new URLSearchParams(q).get("state");
  return { path, state: states[path]?.includes(requested) ? requested : null, hash: location.hash };
}
function initialModal(state, data) {
  return ["create", "delete", "rename", "add", "edit", "choose"].includes(state) ? { kind: state, item: state === "edit" ? data.tasks[1] : ["create", "add"].includes(state) ? void 0 : data.classes[0] } : null;
}
function App() {
  const [url, navigate] = useState(route), { hash, path, state } = url, [data, set] = useState(() => seed(path, state)), [modal, dialog] = useState(() => initialModal(state, data)), [lang, setLang] = useState("en"), [dark, setDark] = useState(false), [width, resize] = useState(innerWidth), [toast, announce] = useState(""), timer = useRef(), student = path.startsWith("/app/");
  const patch = (update, msg) => {
    set((prev) => ({ ...prev, ...typeof update === "function" ? update(prev) : update }));
    if (msg) {
      announce(msg);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => announce(""), 2100);
    }
  };
  useEffect(() => {
    const change = () => {
      const r = route(), fresh = seed(r.path, r.state);
      if (path === "/review" || r.path === "/review") {
        set(fresh);
        announce("");
      }
      ;
      navigate(r);
      dialog(initialModal(r.state, fresh));
      window.scrollTo(0, 0);
    }, size = () => resize(innerWidth);
    addEventListener("hashchange", change);
    addEventListener("resize", size);
    return () => {
      removeEventListener("hashchange", change);
      removeEventListener("resize", size);
    };
  }, [path]);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  useEffect(() => {
    const h = document.querySelector("h1");
    if (h && !modal && !document.querySelector("dialog[open]")) {
      h.tabIndex = -1;
      h.focus({ preventScroll: true });
    }
  }, [hash]);
  useEffect(() => {
    const timers = Object.entries(data.uploads).map(([id, phase]) => {
      const next = { pending: "uploading", uploading: "interrupted", processing: "ready" }[phase];
      if (next) return setTimeout(() => patch((p) => ({ uploads: { ...p.uploads, [id]: next === "ready" ? null : next }, classes: p.classes.map((x) => x.id === id && next === "ready" ? { ...x, files: [...x.files, "notes"] } : x) }), next === "ready" ? "ready" : null), phase === "pending" ? 550 : 1200);
    });
    return () => timers.forEach(clearTimeout);
  }, [data.uploads]);
  const value = { ...provider(lang), ...data, dark, setDark, setLang, path, state, student, small: width <= 840, mid: width > 840 && width < 1150, patch, show: (kind, item) => dialog({ kind, item }) };
  return <Context.Provider value={value}><div className={"studio " + (dark ? "dark" : "")}><button className="skip" onClick={() => {
    const main = document.querySelector("main");
    main.tabIndex = -1;
    main.focus();
  }}>{value.t("skip")}</button>
    <Header />
    <Page key={hash} />
    {modal && <Editor modal={modal} close={() => dialog(null)} />}
    <div role="status" className="toast">
    {toast && <>
    <I n="check" />{value.t(toast)}</>}</div></div></Context.Provider>;
}
createRoot(document.getElementById("study")).render(<App />);

import React, { useState, useEffect } from "react";
import { B, Modal, Prefs, use, courses, settings, deadlines } from "./ui";
import { Rail } from "./Pages";
import { Conversation } from "./Course";

export function Panel({ title, children }) {
  const { t } = use();
  return <main className="wrap panel"><h1>{t(title)}</h1>{children}</main>;
}

export function Access() {
  const { path, t, state, patch, consent, student } = use(), [status, set] = useState(state || "checking"), params = new URLSearchParams(location.hash.split("?")[1]), target = [courses, settings, deadlines].includes(params.get("next")) ? params.get("next") : courses;
  useEffect(() => {
    if (status === "checking" && path === "/auth/callback") {
      const timer = setTimeout(() => set("success"), 1200);
      return () => clearTimeout(timer);
    }
  }, [status]);
  if (path === "/privacy" || student && consent !== "current") return <Panel title="privacy"><p>{t("privacyText")}</p><p>{t("guestReadOnly")}</p>{(student || ["current", "required", "outdated"].includes(state)) && <p>
    {t(consent === "required" ? "consent" : consent)}</p>}{consent !== "current" ? <B c="primary" k="agree" onClick={() => {
    patch({ consent: "current" });
    if (!student) location.hash = courses;
  }} /> : <B c="primary" k={state === "current" ? "settings" : "demo"} to={state === "current" ? settings : "/demo"} />}</Panel>;
  if (path === "/signin" || student) return <Panel title={state === "google" ? "signin" : "uiHold"}><p>
    {t(state === "google" ? "authSimulation" : "guestReadOnly")}</p>
    {state === "google" ? <B c="primary" k="google" to={"/auth/callback?state=checking&next=" + target} /> : <B c="primary" k="demo" to="/demo" />}
    <B k="privacy" to="/privacy" /></Panel>;
  const key = { checking: "authLoading", success: "connected", unavailable: "authUnavailable" }[status] || status;
  return <Panel title="callback">
    <p role="status">{t(key)}</p>
    <small>{t("authSimulation")}</small>
    {status === "checking" ? <B k="cancel" onClick={() => set("cancelled")} /> : status === "success" ? <B k="agree" c="primary" to={target} onClick={() => patch({ signed: true })} /> : <B k="retry" c="primary" onClick={() => set("checking")} />}
    <B k="demo" to="/demo" /></Panel>;
}

export function Settings() {
  const { t, state, patch, deleted } = use(), [mode, set] = useState(deleted ? "deleted" : state);
  useEffect(() => {
    if (mode === "deleting") {
      const id = setTimeout(() => {
        patch({ classes: [], tasks: [], threads: {}, drafts: {}, uploads: {}, signed: false, deleted: true });
        set("deleted");
      }, 1800);
      return () => clearTimeout(id);
    }
  }, [mode]);
  if (mode === "deleted" || mode === "deleting") return <Panel title={mode}>{mode === "deleted" ? <B k="home" to="/" /> : <progress />}</Panel>;
  return <Rail>
    <h1>{t("settings")}</h1>
    <section className="setting">
    <h2>{t("language")} / {t("theme")}</h2>
    <Prefs /></section>
    <section className="setting">
    <h2>{t("personal")}</h2><p>{t("connected")}</p>
    <small>{t("authSimulation")}</small>
    <B k="privacy" c="link" to="/privacy?state=current" /><br />
    <B c="outline" k="logout" onClick={() => {
    patch({ signed: false });
    location.hash = "/signin";
  }} /></section>
    {mode === "error" && <p role="alert">{t("error")} <B k="retry" onClick={() => set("confirm")} /></p>}
    <B c="danger" icon="remove" k="deleteAccount" onClick={() => set("confirm")} />
    {mode === "confirm" && <Modal title={t("deleteAccount")} close={() => set("settings")}><p>{t("deletion")}</p>
    <B c="destructive" k="deleteAccount" onClick={() => set("deleting")} />
    <B k="cancel" onClick={() => set("settings")} /></Modal>}</Rail>;
}

export function Admin() {
  const { t, state, fmt } = use(), [busy, set] = useState(state === "loading"), [csv, preview] = useState(false), [range, setRange] = useState(["2026-11-24", "2026-11-26"]);
  useEffect(() => {
    if (busy) {
      const id = setTimeout(() => set(false), 900);
      return () => clearTimeout(id);
    }
  }, [busy]);
  if (!["sample", "zero", "partial", "loading", "unavailable"].includes(state)) return <Panel title="denied"><B to={courses} k="courses" /></Panel>;
  if (state === "unavailable") return <Panel title="admin"><p>{t("unavailable")}</p><B to="/" k="home" /></Panel>;
  const zero = state === "zero", partial = state === "partial", rows = [[24, 16, 3, 8, 13], [25, 17, 0, 8, 14], [26, 18, 5, 11, 19]].map(([day, a, d, m, r]) => ["2026-11-" + day, zero ? 0 : a, zero ? 0 : d, partial ? null : zero ? 0 : m, zero ? 0 : r]).filter(([date]) => date >= range[0] && date <= range[1]), labels = ["date", "eligible", "DAU", "MAU (30d)", "readyDocs"], cut = rows.at(-1)?.[0] + " 18:00 Asia/Almaty";
  return <main className="wrap report">
    <h1>{t("admin")}</h1><p>{t("sampleAdmin")} / {t("sample")}</p>
    <div className="filter row">
    {range.map((value, i) => <label key={i}>
    {t(i ? "to" : "from")}
    <input type="date" value={value} onChange={(e) => {
    preview(false);
    setRange(range.map((d, j) => i === j ? e.target.value : d));
  }} /></label>)}
    <B k="refresh" icon="replay" disabled={busy} onClick={() => set(true)} /></div>
    {busy ? <p role="status">{t("loading")}</p> : !rows.length ? <p>{t("range")}</p> : <><p>{cut}</p>
    <h2>{t("accounts")}: {zero ? 0 : rows.at(-1)[1] + 2}</h2><p>{t("exclude")} {partial && t("partial") + ": MAU (3/30)"}</p><table><thead>
    <tr>
    {labels.map((x) => <th key={x}>{t(x)}</th>)}</tr></thead><tbody>
    {rows.map((row) => <tr key={row[0]}>
    {row.map((v, i) => <td key={i} data-label={t(labels[i])}>{i ? v ?? t("unavailable") : fmt(v)}</td>)}</tr>)}</tbody></table>
    <B c="outline" k="previewCsv" aria-expanded={csv} onClick={() => preview(!csv)} />
    {csv && <pre>{"as_of,date,verified,eligible,dau,mau,ready_documents,coverage\n" + rows.map((r) => [cut, r[0], zero ? 0 : r[1] + 2, ...r.slice(1), partial ? "partial" : "full"].join(",")).join("\n")}</pre>}</>}</main>;
}

export function Legacy() {
  const { t } = use(), [messages, set] = useState([]);
  return <Panel title="legacy"><p>{t("sample")}</p>
    <h2>{t("deadlineDashboard")}</h2><p>{t("brief")} / 30.11.2026</p>
    <B k="question" c="outline" onClick={() => set([{ q: "question", src: "brief" }])} />
    <Conversation messages={messages} files={["syllabus"]} /></Panel>;
}

import { due, proposal, course, thread, courses, deadlines, guest, settings } from "./ui";
export const states = {
  "/": ["landing"],
  "/demo": ["guest"],
  [guest]: ["answer", "start", "closed", "deadline"],
  "/demo/course/unknown": ["missing"],
  [courses]: ["student", "empty", "loading", "error", "quota", "create", "rename", "delete", "success", "required", "outdated"],
  [course]: ["workspace", "documents", "choose", "pending", "uploading", "interrupted", "processing", "ready", "unsupported", "large", "failed", "removed"],
  [thread]: ["cited", "new", "sending", "insufficient", "provider", "quota", "unavailable"],
  [deadlines]: ["list", "candidate", "confirmed", "rejected", "completed", "add", "edit", "empty"],
  "/privacy": ["privacy", "current", "required", "outdated"],
  "/signin": ["paused", "google"],
  "/auth/callback": ["checking", "success", "cancelled", "expired", "denied", "unavailable"],
  [settings]: ["settings", "confirm", "deleting", "deleted", "error"],
  "/app/admin": ["unavailable", "denied", "sample", "zero", "partial", "loading"],
  "/legacy": ["legacy"],
  "/missing": ["missing"],
  "/app/courses/unknown": ["unknown"]
};
export const starters = [{ q: "question", src: "brief" }];

export function seed(path, state) {
  const empty = state === "empty", removed = ["unavailable", "removed"].includes(state), ready = state === "ready", files = removed ? [] : ["syllabus", ...ready ? ["notes"] : []];
  const classes = empty && path === courses ? [] : [{ id: "research", name: "course", files }, { id: "visual", name: "studio", files: [] }, { id: "urban", name: "cities", files: [] }];
  const tasks = empty ? [] : [due, { name: "poster", cid: "visual", id: "poster", date: "2026-11-26" }, { name: "map", cid: "urban", id: "map", date: "2026-11-24" }, { name: "sketch", cid: "visual", date: "2026-11-19", id: "sketch", done: true }];
  if (["confirmed", "completed"].includes(state)) tasks.push({ ...proposal, done: state === "completed" });
  const history = state === "new" ? [] : state === "insufficient" ? [{ q: "askOlder", status: "insufficient" }] : ["quota", "provider", "sending"].includes(state) ? [{ q: "question", status: state === "sending" ? "loading" : state }] : starters;
  return { classes, tasks, threads: { research: { brief: history } }, drafts: {}, uploads: { research: ["pending", "uploading", "interrupted", "processing", "unsupported", "large", "failed"].includes(state) ? state : null }, candidate: !empty && !["confirmed", "rejected", "completed"].includes(state), consent: ["required", "outdated"].includes(state) ? state : "current", signed: true, serial: 1 };
}

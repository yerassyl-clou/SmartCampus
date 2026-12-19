import React from "react";
import { use, B, I, Stamp } from "./ui";
import { states } from "./model";

export function Review() {
  const { t } = use();
  return <main className="wrap report review" lang="en">
    <div className="pageTitle row">
    <h1 className="grow">SmartCampus V2 / Review</h1>
    <B c="outline" icon="replay" onClick={() => location.reload()}>Reset prototype</B></div><p>Local scenarios only. Each link opens a fresh sample. Use browser Back to return.</p>
    {Object.entries(states).map(([path, variants]) => <section key={path}>
    <h3>{path}</h3>
    <div>
    {variants.map((s) => <B c="link" key={s} to={path + "?state=" + s}>{s}</B>)}</div></section>)}
    <section>
    <h2>Components</h2>
    <div className="row">
    <B c="primary" icon="plus" k="addCourse" to="/app/courses?state=create" />
    <B c="outline" k="retry" to="/app/courses?state=error" />
    <B disabled k="quota" /><mark>November 30</mark>
    <Stamp date="2026-11-30" />
    <span className="danger">{t("failed")}</span></div></section></main>;
}

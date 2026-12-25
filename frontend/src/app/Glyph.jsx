import React from 'react'
const paths = {
  person: "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-2a8 6 0 0 1 16 0v2Z",
  exit: "M11 3H4v18h7M10 12h11m-5-5 5 5-5 5",
  shield: "M12 22s7-3 7-10V6l-7-3-7 3v6c0 7 7 10 7 10Z",
  history: "M3 4v6h6M3 10a9 9 0 1 1 2 8M12 7v5l3 2",
   back: "M10 6l-6 6 6 6M4 12h16", next: "M9 6l6 6-6 6", down: "M6 9l6 6 6-6", moon: "M21 13A9 9 0 1 1 11 3a8 8 0 0 0 10 10Z", sun: "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2", globe: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M2 12h20M12 2q-9 10 0 20 9-10 0-20", read: "M2 12Q12-3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0", chat: "M21 11a9 9 0 0 1-13 8l-5 2 1-6a9 9 0 1 1 17-4Z", file: "M5 2h9l5 5v15H5ZM14 2v6h5M9 12h6m-6 4h5", deadlines: "M5 5h14q2 0 2 2v13H3V7q0-2 2-2ZM7 3v4m10-4v4M3 10h18M7 14h2m3 0h2", replay: "M3 4v6h6M3 10a9 9 0 1 1 2 8", close: "M6 6l12 12M18 6 6 18", plus: "M5 12h14M12 5v14", send: "M12 20V4M5 11l7-7 7 7", courses: "M3 4h6l3 3h9v13H3ZM3 10h18", settings: "M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0", more: "M5 12h.3m6.5 0h.4m6.5 0h.3", check: "M4 12l5 5L20 6", play: "M6 3l14 9-14 9Z", edit: "M4 20l4-1L21 6l-4-4L4 15ZM14 5l4 4", remove: "M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7", book: "M2 5Q8 3 12 6q4-3 10-1v14q-6-2-10 1-4-3-10-1ZM12 6v14" };

export function Glyph({ n }) {
  return <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth={n === "more" ? 3.5 : 1.75} strokeLinecap="round" strokeLinejoin="round"><path d={paths[n]} /></svg>;
}

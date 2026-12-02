// Renders the small subset of markdown the AI writes (paragraphs, "- " / "1. " lists, "#" headings, **bold**) as plain
// React elements. No HTML is ever injected, so an answer can't carry a script or a link. (Ask answers showed raw
// "**" and "-" on screen; the workshop has everyone asking their first question on Day 1.)
import { Fragment } from "react";

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBER = /^\s*(\d{1,2})[.)]\s+(.*)$/;
const HEADING = /^\s*#{1,6}\s+(.*)$/;

// **bold** / __bold__ → <strong>; [text](url) → text; stray single * or ` are dropped.
export function inline(text, keyBase = "i") {
  const s = String(text || "").replace(/\[([^\]]+)\]\((?:[^)]+)\)/g, "$1").replace(/`/g, "");
  const parts = s.split(/(\*\*[^*]+\*\*|__[^_]+__)/g);
  return parts.map((p, i) => {
    const m = p.match(/^\*\*([^*]+)\*\*$/) || p.match(/^__([^_]+)__$/);
    if (m) return <strong key={`${keyBase}${i}`} className="font-semibold">{m[1]}</strong>;
    return <Fragment key={`${keyBase}${i}`}>{p.replace(/(^|\s)\*(\S[^*]*\S|\S)\*(?=\s|[.,!?]|$)/g, "$1$2")}</Fragment>;
  });
}

// Text → blocks: {type: "p"|"h"|"ul"|"ol", lines}
export function blocks(text) {
  const out = [];
  let cur = null;
  const push = (type) => { cur = { type, lines: [] }; out.push(cur); };
  for (const raw of String(text || "").replace(/\r/g, "").split("\n")) {
    const line = raw.replace(/\s+$/, "");
    if (!line.trim() || /^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) { cur = null; continue; }
    let m;
    if ((m = line.match(HEADING))) { push("h"); cur.lines.push(m[1]); cur = null; continue; }
    if ((m = line.match(BULLET))) { if (cur?.type !== "ul") push("ul"); cur.lines.push(m[1]); continue; }
    if ((m = line.match(NUMBER))) { if (cur?.type !== "ol") push("ol"); cur.lines.push(m[2]); continue; }
    if (cur && (cur.type === "ul" || cur.type === "ol") && /^\s{2,}\S/.test(raw)) {   // wrapped list item
      cur.lines[cur.lines.length - 1] += " " + line.trim();
      continue;
    }
    if (cur?.type !== "p") push("p");
    cur.lines.push(line.trim());
  }
  return out;
}

export default function RichText({ text, className = "" }) {
  return (
    <div className={`space-y-2.5 ${className}`}>
      {blocks(text).map((b, i) => {
        if (b.type === "h") return <p key={i} className="font-semibold">{inline(b.lines[0], `h${i}`)}</p>;
        if (b.type === "ul") return (
          <ul key={i} className="list-disc pl-5 space-y-1">{b.lines.map((l, j) => <li key={j}>{inline(l, `u${i}${j}`)}</li>)}</ul>
        );
        if (b.type === "ol") return (
          <ol key={i} className="list-decimal pl-5 space-y-1">{b.lines.map((l, j) => <li key={j}>{inline(l, `o${i}${j}`)}</li>)}</ol>
        );
        return <p key={i}>{b.lines.map((l, j) => <Fragment key={j}>{j > 0 && <br />}{inline(l, `p${i}${j}`)}</Fragment>)}</p>;
      })}
    </div>
  );
}

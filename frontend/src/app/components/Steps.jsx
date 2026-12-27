// Step checklist for an airdrop or a game. Closed, it shows only the next step; open, every step.
import { useState } from "react";
import { CheckSquare, ChevronDown, Square } from "lucide-react";
import { Label, Meter } from "./ui";

function Step({ s, n, on, tick, testid }) {
  return (
    <button type="button" onClick={() => tick(s.id, !on)} aria-pressed={on} data-testid={testid}
      className="w-full flex items-start gap-3 py-3 text-left min-h-[48px]">
      {on ? <CheckSquare className="w-5 h-5 text-bz-accent shrink-0 mt-0.5" aria-hidden /> : <Square className="w-5 h-5 text-bz-muted shrink-0 mt-0.5" aria-hidden />}
      <span className={`text-[15px] ${on ? "line-through text-bz-muted" : ""}`}><span className="text-bz-muted mr-1">{n}.</span>{s.text}</span>
    </button>
  );
}

export default function Steps({ title = "Steps", steps = [], doneIds = [], tick, testid }) {
  const [open, setOpen] = useState(false);
  if (!steps.length) return null;
  const done = new Set(doneIds);
  const count = steps.filter((s) => done.has(s.id)).length;
  const next = steps.findIndex((s) => !done.has(s.id));
  const shown = open ? steps : next >= 0 ? [steps[next]] : [];
  return (
    <div className="mt-4 pt-4 border-t border-bz-line">
      <div className="flex items-center justify-between mb-1.5">
        <Label className="mb-0">{open ? title : next < 0 ? "All steps done" : count ? "Your next step" : "First step"}</Label>
        <span className="text-[13px] text-bz-muted tabular">{count} of {steps.length} done</span>
      </div>
      {count > 0 && <Meter value={(count / steps.length) * 100} className="mb-1" label="Steps done" />}
      <ul className="divide-y divide-bz-line">
        {shown.map((s) => <li key={s.id}><Step s={s} n={steps.indexOf(s) + 1} on={done.has(s.id)} tick={tick} testid={`${testid}-${s.id}`} /></li>)}
      </ul>
      {(steps.length > 1 || next < 0) && (
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} data-testid={`${testid}-toggle`}
          className="inline-flex items-center gap-1 min-h-[40px] text-[14px] font-medium text-bz-muted hover:text-bz-ink">
          {open ? "Show less" : `See all ${steps.length} steps`}<ChevronDown className={`w-4 h-4 ${open ? "rotate-180" : ""}`} aria-hidden />
        </button>
      )}
    </div>
  );
}

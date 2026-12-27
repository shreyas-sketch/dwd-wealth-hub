// One coin's daily verdict: call + confidence, summary, bull / bear points and the chair (lite+), watch star.
import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown } from "lucide-react";
import { usd } from "@/lib/format";
import { Chip } from "./ui";
import { CoinBadge, Move, VERDICT_TEXT, WatchStar } from "./common";

export function Points({ bull = [], bear = [], chair }) {
  if (!bull?.length && !bear?.length && !chair) return null;
  const side = (title, tone, pts) => (pts?.length ? (
    <div className="rounded-bzbtn bg-bz-inset px-4 py-3">
      <div className={`text-[14px] font-medium ${tone}`}>{title}</div>
      <ul className="text-[14px] mt-1.5 space-y-1.5 list-disc pl-4">{pts.map((x, i) => <li key={i}>{typeof x === "string" ? x : x?.point}</li>)}</ul>
    </div>
  ) : null);
  return (
    <div className="mt-3 space-y-2">
      <div className="grid gap-2 sm:grid-cols-2">
        {side("The case for", "text-bz-accent", bull)}
        {side("The case against", "text-bz-miss", bear)}
      </div>
      {chair && <p className="text-[14px]"><span className="font-medium">The chair:</span> {chair}</p>}
    </div>
  );
}

// One coin's daily call as a row: the call and one line on why; the points for and against open below it.
export default function VerdictRow({ v, wl, details = true }) {
  const [open, setOpen] = useState(false);
  const id = `why-${v.symbol}`;
  return (
    <li className="py-4" data-testid={`verdict-${v.symbol}`}>
      <div className="grid gap-x-4 gap-y-2.5 items-center grid-cols-[auto_minmax(0,1fr)_auto] lg:grid-cols-[auto_minmax(0,190px)_150px_minmax(0,1fr)_auto]">
        <CoinBadge symbol={v.symbol} size={40} />
        <Link to={`/app/coin/${v.symbol}`} className="min-w-0 hover:underline decoration-bz-gold decoration-2 underline-offset-4">
          <span className="block text-[16px] font-medium truncate">{v.name || v.symbol} <span className="text-[13px] text-bz-muted font-normal">{v.symbol}</span></span>
          <span className="flex items-baseline gap-2 text-[14px] mt-0.5"><span className="tabular">{usd(v.price_usd)}</span><Move v={v.change_24h} className="text-[13px]" /></span>
        </Link>
        <div className="order-last lg:order-none col-span-3 lg:col-span-1 flex lg:block items-baseline gap-2.5">
          <span className={`text-[20px] font-medium leading-tight ${VERDICT_TEXT[v.verdict] || ""}`}>{v.verdict || "—"}</span>
          {v.confidence != null && <span className="block text-[13px] text-bz-muted">{v.confidence}% confidence</span>}
        </div>
        <div className="order-last lg:order-none col-span-3 lg:col-span-1 min-w-0">
          {v.changed_from && <Chip tone="gold" className="mb-1">Changed from {v.changed_from}</Chip>}
          {v.summary && <p className="text-[15px]">{v.summary}</p>}
          <div className="flex flex-wrap items-center gap-x-5 text-[14px]">
            {details && ((v.bull || []).length > 0 || (v.bear || []).length > 0) && (
              <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-controls={id} data-testid={`why-${v.symbol}`} className="inline-flex items-center gap-1 min-h-[40px] font-medium text-bz-muted hover:text-bz-ink">
                {open ? "Hide the reasons" : "See the reasons"}<ChevronDown className={`w-4 h-4 ${open ? "rotate-180" : ""}`} aria-hidden />
              </button>
            )}
            <Link to={`/app/coin/${v.symbol}`} className="inline-flex items-center min-h-[40px] font-medium underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Forecast and debate</Link>
          </div>
        </div>
        {wl && <WatchStar symbol={v.symbol} watched={v.watched} wl={wl} />}
      </div>
      {open && (
        <div id={id} className="lg:pl-14">
          <Points bull={v.bull} bear={v.bear} chair={v.chair} />
          {v.made_by === "rules" && <p className="text-[13px] text-bz-muted mt-2">Made by our backup rules, not the AI.</p>}
        </div>
      )}
    </li>
  );
}

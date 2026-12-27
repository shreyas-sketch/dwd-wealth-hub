// A crypto plan: the goal and where it could end up (labelled assumptions) on the indigo panel, then how the money is
// split, the practice money and the yearly table.
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CheckCircle2, ChevronDown, XCircle } from "lucide-react";
import { inr, inrShort, pct } from "@/lib/format";

import { Button, Card, Chip, Label, Meter } from "../ui";
import { AXIS_TICK, C, SERIES, TOOLTIP } from "../chart";
import WeightBar from "../WeightBar";

const SCEN = {
  bad: { title: "Bad years", tone: "text-[#ff9dae]" },
  average: { title: "Average", tone: "text-bz-gold" },
  good: { title: "Good years", tone: "text-[#7ee5c6]" },
};
const RISK_LABEL = { safe: "Safe", moderate: "Moderate", aggressive: "Aggressive" };
const TICK = { ...AXIS_TICK, fill: "var(--bz-hero-muted)" };
const KEY_LABEL = { range: "Bad to good", average: "Average", invested: "You put in" };

// Round axis steps (₹10 L, ₹20 L …) that cover the highest value with 3 to 5 lines.
function axisTicks(top) {
  const mag = 10 ** Math.floor(Math.log10(top / 4));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => top / s <= 5);
  return Array.from({ length: Math.ceil(top / step) + 1 }, (_, i) => i * step);
}

// Bad-to-good years as a band, the average as the line, what you put in as dashes, and the goal across the top.
function OutlookChart({ p }) {
  const start = p.lump_sum_inr || 0;
  const rows = [{ year: 0, range: [start, start], average: start, invested: start },
    ...p.yearly.map((y) => ({ year: y.year, range: [y.bad_inr, y.good_inr], average: y.average_inr, invested: y.invested_inr }))];
  const top = Math.max(p.target_inr, ...p.yearly.map((y) => y.good_inr));
  const ticks = axisTicks(top);
  return (
    <div>
      <div className="h-60 lg:h-72 -mx-1" role="img"
        aria-label={`Where the plan could end up after ${p.years} years: ${(p.scenarios || []).map((s) => `${s.label} ${inr(s.end_value_inr)}`).join(", ")}. The goal is ${inr(p.target_inr)}.`}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={rows} margin={{ top: 18, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--bz-hero-line)" vertical={false} />
            <XAxis dataKey="year" type="number" domain={[0, p.years]} allowDecimals={false} tickCount={Math.min(p.years, 10) + 1} tick={TICK} tickLine={false} axisLine={false} tickFormatter={(y) => (y === 0 ? "Now" : `${y}y`)} />
            <YAxis domain={[0, ticks[ticks.length - 1]]} ticks={ticks} tick={TICK} tickLine={false} axisLine={false} width={62} tickFormatter={(v) => inrShort(v)} />
            <Tooltip {...TOOLTIP} labelFormatter={(y) => (y === 0 ? "Now" : `After ${y} year${y === 1 ? "" : "s"}`)}
              formatter={(v, k) => [Array.isArray(v) ? `${inr(v[0])} to ${inr(v[1])}` : inr(v), KEY_LABEL[k] || k]} />
            <Area dataKey="range" type="monotone" stroke="none" fill="#aeb2d6" fillOpacity={0.28} isAnimationActive={false} activeDot={false} />
            <Line dataKey="invested" type="linear" stroke="var(--bz-hero-muted)" strokeWidth={1.5} strokeDasharray="4 4" dot={false} isAnimationActive={false} />
            <Line dataKey="average" type="monotone" stroke={C.gold} strokeWidth={3} dot={false} isAnimationActive={false} />
            <ReferenceLine y={p.target_inr} stroke="var(--bz-hero-ink)" strokeWidth={1.5}
              label={{ value: `Goal ${inrShort(p.target_inr)}`, position: "insideTopLeft", dy: -18, fill: "var(--bz-hero-ink)", fontSize: 12 }} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-bz-hero-muted" aria-hidden>
        <li className="inline-flex items-center gap-1.5"><span className="w-4 h-[3px] rounded-full bg-bz-gold" />Average</li>
        <li className="inline-flex items-center gap-1.5"><span className="w-4 h-2.5 rounded-[3px] bg-[#aeb2d6]/30" />Bad to good</li>
        <li className="inline-flex items-center gap-1.5"><span className="w-4 border-t-2 border-dashed border-bz-hero-muted" />You put in</li>
      </ul>
    </div>
  );
}

// Monthly amount that would reach the goal at the plan's average rate, rounded up to ₹100. Null when it already does.
export function monthlyForGoal(p) {
  const avg = (p.scenarios || []).find((s) => s.key === "average");
  if (!avg || avg.reaches_goal || !p.years) return null;
  const r = (1 + Number(avg.annual_pct) / 100) ** (1 / 12) - 1;
  const n = p.years * 12;
  const lump = (p.lump_sum_inr || 0) * (1 + r) ** n;
  const each = Math.abs(r) < 1e-9 ? n : ((1 + r) * ((1 + r) ** n - 1)) / r;      // paid in at the start of each month
  const need = Math.ceil((p.target_inr - lump) / each / 100) * 100;
  return Number.isFinite(need) && need > (p.monthly_inr || 0) ? need : null;
}

export default function PlanCard({ p, actions = null, onPractice }) {
  const gp = p.goal_progress || {};
  const gpPct = Math.max(0, Math.min(100, Number(gp.pct) || 0));
  const need = monthlyForGoal(p);
  return (
    <div className="space-y-4" data-testid="plan-card">
      <section className="rounded-bzhero bg-bz-hero text-bz-hero-ink p-5 lg:p-7" aria-label="Your goal and where it could end up">
        <div className="grid gap-7 lg:grid-cols-12 lg:gap-8">
          <div className="lg:col-span-5 min-w-0 flex flex-col">
            <h2 className="text-[18px] font-medium leading-snug">{p.goal_name || "My goal"}</h2>
            <div className="text-[36px] lg:text-[44px] font-medium leading-none tabular mt-2">{inr(p.target_inr)}</div>
            <p className="text-[15px] text-bz-hero-muted mt-2.5">in {p.years} year{p.years === 1 ? "" : "s"}, {(RISK_LABEL[p.risk] || p.risk || "").toLowerCase()} risk</p>
            <dl className="mt-5 pt-4 border-t border-bz-hero-line grid grid-cols-2 gap-x-4 gap-y-3">
              <div><dt className="text-[13px] text-bz-hero-muted">Every month</dt><dd className="text-[18px] font-medium tabular">{inr(p.monthly_inr)}</dd></div>
              {p.lump_sum_inr ? <div><dt className="text-[13px] text-bz-hero-muted">One time, now</dt><dd className="text-[18px] font-medium tabular">{inr(p.lump_sum_inr)}</dd></div> : null}
              {p.invested_total_inr != null && <div><dt className="text-[13px] text-bz-hero-muted">You put in, in total</dt><dd className="text-[18px] font-medium tabular">{inr(p.invested_total_inr)}</dd></div>}
            </dl>
            {need && <p className="text-[14px] leading-relaxed text-bz-hero-muted mt-4" data-testid="plan-need">At the average rate, reaching the goal would take about <b className="font-medium text-bz-hero-ink tabular">{inr(need)} a month</b>. That rate is an assumption.</p>}
            {actions && <div className="mt-5 lg:mt-auto lg:pt-5 flex flex-wrap gap-2">{actions}</div>}
          </div>
          {(p.yearly || []).length > 0 && <div className="lg:col-span-7 min-w-0"><OutlookChart p={p} /></div>}
        </div>
        {(p.scenarios || []).length > 0 && (
          <div className="mt-6 pt-5 border-t border-bz-hero-line">
            <h3 className="text-[15px] font-medium">Where it could end up</h3>
            <div className="mt-3 grid gap-4 sm:grid-cols-3">
              {p.scenarios.map((s) => {
                const m = SCEN[s.key] || SCEN.average;
                return (
                  <div key={s.key} data-testid={`scenario-${s.key}`} className="grid grid-cols-[1fr_auto] items-baseline gap-x-3 gap-y-0.5 sm:block">
                    <div className="text-[15px] sm:text-[14px] sm:text-bz-hero-muted">{s.label || m.title}</div>
                    <div className={`text-right sm:text-left text-[20px] sm:text-[24px] font-medium tabular sm:mt-0.5 ${m.tone}`}>{inr(s.end_value_inr)}</div>
                    <div className="text-[13px] text-bz-hero-muted">{Number(s.annual_pct) < 0 ? `if it falls ${pct(Math.abs(s.annual_pct), 1, false)} a year` : `if it grows ${pct(s.annual_pct, 1, false)} a year`}</div>
                    <div className="justify-self-end sm:justify-self-auto sm:mt-1.5 flex items-center gap-1.5 text-[13px]">
                      {s.reaches_goal ? <CheckCircle2 className="w-4 h-4" aria-hidden /> : <XCircle className="w-4 h-4" aria-hidden />}
                      {s.reaches_goal ? "Reaches the goal" : "Falls short"}
                    </div>
                  </div>
                );
              })}
            </div>
            <p className="text-[12px] text-bz-hero-muted mt-4">{p.parts ? "Each part grows at its own assumed rate (listed at the bottom), shown here as one yearly rate for the whole plan. Assumptions, not predictions. Crypto can also fall." : "These growth rates are assumptions to help you plan, not predictions. Crypto can also fall."}</p>
          </div>
        )}
      </section>

      <div className="grid gap-4 lg:grid-cols-12 items-start">
        <Card className="lg:col-span-7">
          <Label>How the money is split</Label>
          {(p.parts || []).length > 0 ? (
            <div data-testid="plan-parts">
              <div className="h-3.5 rounded-full overflow-hidden flex bg-bz-inset" role="img" aria-label={p.parts.map((x) => `${x.label} ${x.pct}%`).join(", ")}>
                {p.parts.map((x, i) => <div key={x.key} style={{ width: `${x.pct}%`, background: SERIES[i] }} className="h-full border-r-2 border-bz-card last:border-r-0" />)}
              </div>
              {p.risk_line && <p className="text-[13px] text-bz-muted mt-2.5" data-testid="plan-risk-line">{p.risk_line}</p>}
              <ul className="mt-2 divide-y divide-bz-line">
                {p.parts.map((x, i) => (
                  <li key={x.key} className="py-3 flex gap-3" data-testid={`plan-part-${x.key}`}>
                    <span className="w-3 h-3 rounded-[4px] mt-1.5 shrink-0" style={{ background: SERIES[i] }} aria-hidden />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline justify-between gap-3">
                        <span className="text-[15px] font-medium">{x.label} <span className="text-bz-muted font-normal tabular">{x.pct}%</span></span>
                        <span className="text-[15px] font-medium tabular whitespace-nowrap">{inr(x.monthly_inr)}<span className="text-bz-muted font-normal text-[13px]"> /month</span></span>
                      </div>
                      <p className="text-[13px] text-bz-muted mt-0.5">{x.engine}. {x.note}{x.lump_inr ? ` One-time: ${inr(x.lump_inr)}.` : ""}</p>
                      {(x.coins || []).length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {x.coins.map((c) => <Chip key={c.symbol}>{c.symbol} {c.pct}% · {inr(c.monthly_inr)}</Chip>)}
                        </div>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ) : <WeightBar items={p.allocation} />}
        </Card>
        <div className="lg:col-span-5 space-y-4 min-w-0">
          {gp.source === "portfolio" && (
            <Card>
              <Label>Progress to your goal</Label>
              <div className="flex items-baseline justify-between"><span className="text-[24px] font-medium tabular">{inr(gp.value_inr)}</span><span className="font-medium tabular">{gpPct.toFixed(0)}%</span></div>
              <Meter value={gpPct} tone="gold" className="mt-2" label="Goal progress" />
              <p className="text-[13px] text-bz-muted mt-2">From your linked exchange.</p>
            </Card>
          )}
          <Card>
            <Label>Practise this plan</Label>
            {p.practice ? (
              // Paper Money always starts at ₹1 lakh, so it is never counted as progress towards a real goal (5 Dec).
              <div data-testid="plan-practice-line">
                <div className="text-[24px] font-medium tabular">{inr(p.practice.value_inr)}</div>
                {p.practice.pnl_pct != null && <div className={`text-[14px] font-medium tabular ${p.practice.pnl_pct < 0 ? "text-bz-miss" : "text-bz-accent"}`}>{p.practice.pnl_pct > 0 ? "+" : p.practice.pnl_pct < 0 ? "−" : ""}{Math.abs(Number(p.practice.pnl_pct)).toFixed(1)}% since you started</div>}
                <p className="text-[14px] text-bz-muted mt-2">Practice money doesn't count towards your goal.</p>
              </div>
            ) : <p className="text-[15px] text-bz-muted">Try this split with ₹1,00,000 of pretend money at live prices before you use real money.</p>}
            {onPractice && <Button className="mt-4" onClick={onPractice} data-testid="plan-to-paper">{p.practice ? "Open Paper Money" : "Try it with Paper Money"}</Button>}
          </Card>
          {(p.yearly || []).length > 0 && (
            <Card>
              <details className="group">
                <summary className="flex items-center justify-between gap-3 cursor-pointer list-none [&::-webkit-details-marker]:hidden min-h-[28px] text-[15px] font-medium">Year by year<ChevronDown className="w-4 h-4 text-bz-muted transition-transform group-open:rotate-180" aria-hidden /></summary>
                <div className="overflow-x-auto -mx-5 px-5 mt-2">
                  <table className="w-full text-[13px] tabular">
                    <thead><tr className="text-left text-bz-muted text-[12px]">
                      <th className="py-2 pr-2 font-medium">Year</th><th className="py-2 px-1 font-medium text-right">Put in</th>
                      <th className="py-2 px-1 font-medium text-right">Bad</th><th className="py-2 px-1 font-medium text-right">Average</th><th className="py-2 pl-1 font-medium text-right">Good</th>
                    </tr></thead>
                    <tbody>
                      {p.yearly.map((y) => (
                        <tr key={y.year} className="border-t border-bz-line">
                          <td className="py-2 pr-2">{y.year}</td>
                          {[y.invested_inr, y.bad_inr, y.average_inr, y.good_inr].map((v, i) => <td key={i} className="py-2 px-1 last:pr-0 text-right whitespace-nowrap">{inrShort(v)}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            </Card>
          )}
        </div>
      </div>
      {p.note && <p className="text-[12px] text-bz-muted">{p.note}</p>}
    </div>
  );
}

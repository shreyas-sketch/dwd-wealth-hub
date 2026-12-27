// Bitcoin's 4-year halving cycle drawn as a dial: the ring starts at the last halving (top) and closes at the
// next one. The saffron arc is the time already passed; the hand is today. The four phase segments use the same
// month boundaries as the server (features/verdicts.py cycle()): build-up < 6 months, expansion < 18,
// late cycle < 30, then cool-off.
//
// This is the dashboard's one bold element. Its only motion is the hand sweeping from the halving to today on
// load (skipped when the person prefers reduced motion).
import { monthLabel, usd } from "@/lib/format";

export const PHASES = [
  { key: "build", name: "Build-up", from: 0, to: 6 },
  { key: "expansion", name: "Expansion", from: 6, to: 18 },
  { key: "late", name: "Late cycle", from: 18, to: 30 },
  { key: "cool", name: "Cool-off", from: 30, to: Infinity },
];
const MONTH = 30.44;

export function phaseIndex(daysSince) {
  const m = (Number(daysSince) || 0) / MONTH;
  return PHASES.findIndex((p) => m >= p.from && m < p.to);
}

const SIZE = 240;
const C = SIZE / 2;
const R = 96;
const STROKE = 16;
const CIRC = 2 * Math.PI * R;

// Arc from fraction a to b of the circle, starting at 12 o'clock, clockwise.
function arcPath(a, b) {
  const pt = (f) => {
    const t = f * 2 * Math.PI - Math.PI / 2;
    return [C + R * Math.cos(t), C + R * Math.sin(t)];
  };
  const [x1, y1] = pt(a);
  const [x2, y2] = pt(b);
  return `M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${R} ${R} 0 ${b - a > 0.5 ? 1 : 0} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

function Dial({ since, total, pos }) {
  const spanMonths = total / MONTH;
  const gap = 0.006;
  const segs = PHASES.map((p) => [p.from / spanMonths, Math.min(1, p.to / spanMonths)]);
  const done = Math.max(0, Math.min(1, pos));
  const turn = done * 360;
  return (
    <svg viewBox={`0 0 ${SIZE} ${SIZE}`} className="w-[168px] sm:w-[204px] lg:w-[224px] h-auto shrink-0" role="img"
      aria-label={`Day ${since.toLocaleString("en-IN")} of about ${total.toLocaleString("en-IN")} in the 4-year Bitcoin cycle`}>
      {/* phase segments (the road ahead) */}
      {segs.map(([a, b], i) => (
        <path key={PHASES[i].key} d={arcPath(a + gap, Math.max(a + gap, b - gap))} fill="none"
          stroke="var(--bz-hero-line)" strokeWidth={STROKE} strokeLinecap="butt" />
      ))}
      {/* time already passed since the halving */}
      <circle cx={C} cy={C} r={R} fill="none" stroke="var(--bz-gold)" strokeWidth={STROKE} strokeLinecap="round"
        transform={`rotate(-90 ${C} ${C})`} strokeDasharray={CIRC} className="cz-sweep"
        style={{ "--cz-arc-len": CIRC, "--cz-arc-off": CIRC * (1 - done), strokeDashoffset: CIRC * (1 - done) }} />
      {/* halving mark at 12 o'clock: where this cycle began and the next one starts */}
      <line x1={C} y1={C - R - STROKE / 2 - 8} x2={C} y2={C - R + STROKE / 2 + 2} stroke="var(--bz-hero-ink)" strokeWidth="3" strokeLinecap="round" />
      {/* today */}
      <g className="cz-hand" style={{ "--cz-turn": `${turn}deg`, transformBox: "view-box", transformOrigin: "center" }}>
        <circle cx={C} cy={C - R} r={STROKE / 2 + 5} fill="var(--bz-hero)" />
        <circle cx={C} cy={C - R} r={STROKE / 2 + 1} fill="var(--bz-hero-ink)" />
      </g>
      <text x={C} y={C - 6} textAnchor="middle" className="font-bzdisplay" fill="var(--bz-hero-ink)" fontSize="44" fontWeight="500">
        {since.toLocaleString("en-IN")}
      </text>
      <text x={C} y={C + 22} textAnchor="middle" className="font-bz" fill="var(--bz-hero-muted)" fontSize="15">
        days since the halving
      </text>
    </svg>
  );
}

// The cycle is a real sequence, so it is drawn as one: a track from the last halving to the next, each phase as
// wide as it is long in months, filled up to today, with today marked like the dial's hand. On a phone the phase
// names don't fit under the narrow segments, so one line names today's phase instead (the list stays readable by
// screen readers at every size).
function CycleTimeline({ since, total, pos, idx, cycle }) {
  const months = total / MONTH;
  const nowM = since / MONTH;
  const segs = PHASES.map((p) => ({ ...p, end: Math.min(p.to, months) }));
  const here = Math.max(0, Math.min(1, pos)) * 100;
  const cur = PHASES[idx];
  return (
    <div className="mt-7 pt-6 border-t border-bz-hero-line">
      <div className="relative">
        <ol className="flex gap-[3px]" aria-label="The four phases of the cycle">
          {segs.map((p, i) => {
            const fill = Math.max(0, Math.min(1, (nowM - p.from) / (p.end - p.from || 1)));
            const now = i === idx;
            return (
              <li key={p.key} style={{ flexGrow: p.end - p.from, flexBasis: 0 }} className="min-w-0" aria-current={now ? "step" : undefined}>
                <span className="block h-2.5 rounded-full bg-bz-hero-line overflow-hidden" aria-hidden>
                  <span className="block h-full bg-bz-gold" style={{ width: `${fill * 100}%` }} />
                </span>
                <span className="sr-only md:not-sr-only md:block md:mt-3 md:pr-2">
                  <span className={`block text-[14px] font-medium leading-tight ${now ? "text-bz-gold" : i < idx ? "" : "text-bz-hero-muted"}`}>{p.name}</span>
                  <span className="block text-[12px] leading-snug text-bz-hero-muted mt-0.5">
                    {p.to === Infinity ? `Month ${p.from} to the halving` : `Months ${p.from}–${p.to}`}
                  </span>
                </span>
              </li>
            );
          })}
        </ol>
        <span aria-hidden className="absolute top-[5px] -translate-x-1/2 -translate-y-1/2" style={{ left: `${here}%` }}>
          <span className="block w-[18px] h-[18px] rounded-full bg-bz-hero grid place-items-center"><span className="block w-3 h-3 rounded-full bg-bz-hero-ink" /></span>
        </span>
      </div>
      <p className="md:hidden mt-3 text-[14px] text-bz-hero-muted">
        <span className="font-medium text-bz-gold">{cur?.name}</span>, month {Math.floor(nowM)} of about {Math.round(months)}
      </p>
      <div className="mt-4 flex justify-between gap-4 text-[13px] text-bz-hero-muted">
        <span>{cycle.last_halving ? `Halving, ${monthLabel(cycle.last_halving)}` : "Last halving"}</span>
        <span className="text-right">{cycle.next_halving_est ? `Next halving, around ${monthLabel(cycle.next_halving_est)}` : "Next halving"}</span>
      </div>
    </div>
  );
}

export default function CycleDial({ cycle }) {
  if (!cycle || cycle.days_since == null) return null;
  const since = Number(cycle.days_since) || 0;
  const toNext = Number(cycle.days_to_next) || 0;
  const total = since + toNext || 1456;
  const pos = cycle.position_pct != null ? Number(cycle.position_pct) / 100 : since / total;
  const idx = phaseIndex(since);
  return (
    <section className="rounded-bzhero bg-bz-hero text-bz-hero-ink px-5 py-6 sm:p-8 h-full flex flex-col justify-between" data-testid="cycle-dial" aria-labelledby="cycle-title">
      <div className="flex flex-col sm:flex-row sm:items-center gap-6 sm:gap-8 lg:gap-10">
        <Dial since={since} total={total} pos={pos} />
        <div className="min-w-0 flex-1">
          <p className="text-[15px] text-bz-hero-muted">Where Bitcoin is in its 4-year cycle</p>
          <h2 id="cycle-title" className="font-bzdisplay text-[24px] sm:text-[28px] lg:text-[32px] font-medium leading-[1.05] mt-1 text-balance">{cycle.phase || PHASES[idx]?.name}</h2>
          {cycle.phase_note && <p className="text-[15px] sm:text-[16px] leading-relaxed text-bz-hero-muted mt-3 max-w-[58ch]">{cycle.phase_note}</p>}
          <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-3 max-w-[460px]">
            <div>
              <dt className="text-[14px] text-bz-hero-muted">Next halving</dt>
              <dd className="font-bzdisplay text-[18px] font-medium leading-tight tabular">
                {toNext.toLocaleString("en-IN")} days
                {cycle.next_halving_est && <span className="block font-bz text-[14px] font-normal text-bz-hero-muted">around {monthLabel(cycle.next_halving_est)}</span>}
              </dd>
            </div>
            {cycle.drawdown_from_ath_pct != null && (
              <div>
                <dt className="text-[14px] text-bz-hero-muted">From its all-time high</dt>
                <dd className="font-bzdisplay text-[18px] font-medium leading-tight tabular">
                  {Math.abs(Number(cycle.drawdown_from_ath_pct)).toFixed(1)}% below
                  {cycle.ath_usd != null && <span className="block font-bz text-[14px] font-normal text-bz-hero-muted">high was {usd(cycle.ath_usd)}</span>}
                </dd>
              </div>
            )}
          </dl>
        </div>
      </div>
      <CycleTimeline since={since} total={total} pos={pos} idx={idx} cycle={cycle} />
    </section>
  );
}

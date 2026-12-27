// The indigo panel that opens a page with the one thing worth knowing first, and the count bar used inside it.
export const HERO_COLORS = { good: "#7ee5c6", warn: "var(--bz-gold)", bad: "#ff9dae", quiet: "var(--bz-hero-muted)" };

// The same meanings on a white card.
export const CARD_COLORS = { good: "var(--bz-accent)", warn: "var(--bz-gold)", bad: "var(--bz-miss)" };

export function Hero({ children, className = "", ...rest }) {
  return <section className={`rounded-bzhero bg-bz-hero text-bz-hero-ink p-5 lg:p-7 ${className}`} {...rest}>{children}</section>;
}

export const heroLink = "font-medium text-bz-hero-ink underline decoration-bz-gold decoration-2 underline-offset-4";

// rows: [{ key, label, n, color }]. The numbers are written out below, so the bar itself is decoration.
export function SplitBar({ rows, light = false, className = "" }) {
  return (
    <div className={className}>
      <div className="h-2.5 flex gap-[3px]" aria-hidden>
        {rows.filter((r) => r.n).map((r) => <div key={r.key} className="h-full rounded-full" style={{ flexGrow: r.n, background: r.color }} />)}
      </div>
      <ul className={`mt-2.5 flex flex-wrap gap-x-5 gap-y-1 text-[13px] ${light ? "text-bz-muted" : "text-bz-hero-muted"}`}>
        {rows.map((r) => (
          <li key={r.key} className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-[3px]" style={{ background: r.color }} aria-hidden />{r.label} <b className={`font-medium tabular ${light ? "text-bz-ink" : "text-bz-hero-ink"}`}>{r.n}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

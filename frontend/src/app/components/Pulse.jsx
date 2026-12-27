// Market pieces: coin price tiles, mood / market size / ETF cards, and the halving-cycle meter.
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useFeature } from "@/context/AuthContext";
import { ago, inr, inrShort, monthLabel, sdate, usd, usdShort } from "@/lib/format";
import { PHASES } from "./CycleDial";
import { Card, ErrorCard, Skeleton } from "./ui";

// Logged-in users with `pulse` get /pulse (richer); everyone else /public/pulse.
export function usePulse() {
  const full = useFeature("pulse");
  return useQuery({
    queryKey: ["pulse", full ? "full" : "public"],
    queryFn: async () => (await api.get(full ? "/pulse" : "/public/pulse", { _silentGate: true })).data,
    staleTime: 5 * 60_000,
  });
}

const COIN_NAME = { BTC: "Bitcoin", ETH: "Ethereum", SOL: "Solana", XRP: "XRP", BNB: "BNB", DOGE: "Dogecoin" };

// 24-hour change: an arrow as well as a colour.
function Change({ v }) {
  if (v == null || Number.isNaN(Number(v))) return null;
  const n = Number(v);
  const cls = n > 0 ? "bg-bz-accent-tint text-bz-accent" : n < 0 ? "bg-bz-miss-tint text-bz-miss" : "bg-bz-inset text-bz-muted";
  return (
    <span className={`shrink-0 rounded-full px-2 py-0.5 text-[12px] font-medium tabular whitespace-nowrap ${cls}`}>
      <span aria-hidden>{n > 0 ? "↑ " : n < 0 ? "↓ " : ""}</span>{Math.abs(n).toFixed(1)}%<span className="sr-only"> {n < 0 ? "down" : "up"} in 24 hours</span>
    </span>
  );
}

export function PriceTiles({ coins = [] }) {
  const list = (coins || []).slice(0, 4);
  if (!list.length) return null;
  return (
    <ul className={`grid grid-cols-2 gap-3 md:gap-4 ${list.length === 3 ? "lg:grid-cols-3" : "lg:grid-cols-4"}`}>
      {list.map((c) => (
        <li key={c.symbol} className="rounded-bzcard bg-bz-card p-4 md:p-5 min-w-0" data-testid={`price-${c.symbol}`}>
          <div className="flex items-center justify-between gap-2">
            <span className="text-[14px] text-bz-muted truncate">{COIN_NAME[c.symbol] || c.symbol}</span>
            <Change v={c.change_24h} />
          </div>
          <p className="font-bzdisplay text-[24px] md:text-[28px] font-medium tabular leading-tight mt-3 truncate" title={c.price_inr != null ? inr(c.price_inr) : undefined}>
            {c.price_inr != null ? (Number(c.price_inr) >= 1e5 ? inrShort(c.price_inr) : inr(c.price_inr)) : usd(c.price_usd)}
          </p>
          {c.price_inr != null && c.price_usd != null && <p className="text-[13px] text-bz-muted tabular truncate">{usd(c.price_usd)}</p>}
        </li>
      ))}
    </ul>
  );
}

const cardCls = "rounded-bzcard bg-bz-card p-4 md:p-5 min-w-0 flex flex-col justify-center";

export function FearGreed({ fg }) {
  if (!fg || fg.value == null || !Number.isFinite(Number(fg.value))) return null;   // never show "NaN" (QA 10 Nov)
  const v = Math.round(Math.max(0, Math.min(100, Number(fg.value))));
  return (
    <div className={cardCls} data-testid="fear-greed">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-[14px] text-bz-muted">Market mood</span>
        <span className="text-[14px] font-medium">{fg.label}</span>
      </div>
      <p className="font-bzdisplay text-[28px] font-medium tabular leading-tight mt-1">{v}<span className="text-[14px] text-bz-muted font-normal"> of 100</span></p>
      <div className="h-2 rounded-full mt-2.5 cz-hatch overflow-hidden" aria-hidden><span className="block h-full rounded-full bg-bz-gold" style={{ width: `${v}%` }} /></div>
      <p className="flex justify-between text-[12px] text-bz-muted mt-1.5"><span>Fear</span><span>Greed</span></p>
    </div>
  );
}

// Mood, market size and ETF money: three cards. The caller sets the grid (a column beside the dial, or a row).
export function MarketCards({ p }) {
  const etf = p?.etf_flows;
  const dom = p?.btc_dominance_pct;
  return (
    <>
      <FearGreed fg={p?.fear_greed} />
      {(p?.total_mcap_usd != null || dom != null) && (
        <div className={cardCls}>
          <p className="text-[14px] text-bz-muted">Whole crypto market</p>
          <p className="font-bzdisplay text-[24px] font-medium tabular leading-tight mt-1">{usdShort(p.total_mcap_usd)}</p>
          {dom != null && Number.isFinite(Number(dom)) && <p className="text-[13px] text-bz-muted">Bitcoin is {Number(dom).toFixed(1)}% of it</p>}
        </div>
      )}
      {etf && etf.net_usd_m != null && (
        <div className={cardCls}>
          <p className="text-[14px] text-bz-muted">Money into Bitcoin ETFs{etf.date ? `, ${sdate(etf.date)}` : ""}</p>
          <p className={`font-bzdisplay text-[24px] font-medium tabular leading-tight mt-1 ${etf.net_usd_m >= 0 ? "text-bz-accent" : "text-bz-miss"}`}>
            {etf.net_usd_m >= 0 ? "+" : "−"}${Math.abs(etf.net_usd_m).toLocaleString("en-US")}M
          </p>
          <p className="text-[13px] text-bz-muted truncate">{etf.note || (etf.net_usd_m >= 0 ? "More money went in than came out" : "More money came out than went in")}</p>
        </div>
      )}
    </>
  );
}

export function MarketStrip({ pulse: p }) {
  if (!p) return null;
  return (
    <section className="space-y-3 md:space-y-4" aria-label="Market today" data-testid="market-pulse">
      <PriceTiles coins={p.coins} />
      <div className="grid gap-3 md:gap-4 sm:grid-cols-3"><MarketCards p={p} /></div>
      {p.as_of && <p className="text-[13px] text-bz-muted">Prices updated {ago(p.as_of)}</p>}
    </section>
  );
}

// The light version of the halving timeline (Verdicts, public page). Same four phases as the dial on Today.
export function CycleMeter({ cycle }) {
  if (!cycle) return null;
  const pos = Math.max(0, Math.min(100, Number(cycle.position_pct) || 0));
  const total = ((Number(cycle.days_since) || 0) + (Number(cycle.days_to_next) || 0) || 1456) / 30.44;
  return (
    <Card data-testid="cycle-meter">
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div>
          <p className="text-[14px] text-bz-muted">Bitcoin's 4-year cycle</p>
          <p className="font-bzdisplay text-[24px] font-medium leading-tight mt-1">{cycle.phase || "—"}</p>
        </div>
        <div className="sm:text-right text-[13px] text-bz-muted">
          {cycle.days_since != null && <div><b className="text-bz-ink tabular">{Number(cycle.days_since).toLocaleString("en-IN")}</b> days since the halving</div>}
          {cycle.days_to_next != null && <div><b className="text-bz-ink tabular">{Number(cycle.days_to_next).toLocaleString("en-IN")}</b> days to the next</div>}
        </div>
      </div>
      <div className="mt-5 flex gap-1" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pos} aria-label="Position in the 4-year Bitcoin cycle">
        {PHASES.map((ph) => {
          const end = Math.min(ph.to, total);
          const now = (pos / 100) * total;
          const fill = Math.max(0, Math.min(1, (now - ph.from) / (end - ph.from || 1)));
          const here = now >= ph.from && now < ph.to;
          return (
            <span key={ph.key} className="min-w-0" style={{ flexGrow: end - ph.from, flexBasis: 0 }}>
              <span className="block h-2.5 rounded-full cz-hatch overflow-hidden"><span className="block h-full bg-bz-gold" style={{ width: `${fill * 100}%` }} /></span>
              <span className={`hidden sm:block mt-1.5 text-[13px] ${here ? "font-medium text-bz-ink" : "text-bz-muted"}`}>{ph.name}</span>
            </span>
          );
        })}
      </div>
      <div className="flex justify-between text-[13px] text-bz-muted mt-2 sm:hidden">
        <span>Halving{cycle.last_halving ? `, ${monthLabel(cycle.last_halving)}` : ""}</span>
        <span>Next{cycle.next_halving_est ? `, ${monthLabel(cycle.next_halving_est)}` : ""}</span>
      </div>
      {cycle.phase_note && <p className="text-[15px] mt-4 max-w-[80ch]">{cycle.phase_note}</p>}
      {cycle.ath_usd != null && (
        <p className="text-[13px] text-bz-muted mt-1.5">
          All-time high {usd(cycle.ath_usd)}{cycle.drawdown_from_ath_pct != null && <>, now {Math.abs(Number(cycle.drawdown_from_ath_pct)).toFixed(1)}% below it</>}
        </p>
      )}
    </Card>
  );
}

export default function PulseStrip({ showCycle = true }) {
  const q = usePulse();
  if (q.isLoading) return <Card><Skeleton lines={3} /></Card>;
  if (q.isError) return <ErrorCard error={q.error} onRetry={() => q.refetch()} what="market prices" />;
  const p = q.data || {};
  return (
    <div className="space-y-3 md:space-y-4">
      <MarketStrip pulse={p} />
      {showCycle && <CycleMeter cycle={p.cycle} />}
    </div>
  );
}

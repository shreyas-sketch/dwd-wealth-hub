// Paper Money: value, P&L, positions, history chart, buy / sell (₹2,000 plan), reset.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Coins, Lock, Wallet } from "lucide-react";
import { api, apiError } from "@/lib/api";
import { dtime, inr, inrPrice, inrShort, sdate } from "@/lib/format";

const Rs = ({ v }) => <><span className="sm:hidden">{inrShort(v)}</span><span className="hidden sm:inline">{inr(v)}</span></>;
import { AXIS_TICK, C, TOOLTIP } from "../chart";
import { Button, Card, Chip, Empty, ErrorCard, Field, Label, MoneyInput, Segmented, Select, Skeleton } from "../ui";
import { SERIES } from "../chart";
import { RISK_SPLIT } from "./PlanForm";
import { Move } from "../common";
import { useConfirm } from "../Confirm";

const HERO_TICK = { ...AXIS_TICK, fill: "var(--bz-hero-muted)" };
const COINS = ["BTC", "ETH", "SOL", "XRP"];   // fallback; the server sends the full list as `tradable`

// Every practice fill, newest first, shaped like an exchange's trade history (time, pair, side, price, quantity, total,
// fee, realised P&L on sells). Feedback 30 Nov: the console had no record of the trades made.
function TradeHistory({ trades }) {
  const [all, setAll] = useState(false);
  const rows = trades || [];
  if (!rows.length) return null;
  const shown = all ? rows : rows.slice(0, 5);
  // Decimals by size, like an exchange: 7,07,334.78 PEPE, 77.3150 DOGE, 0.00017564 BTC.
  const qty = (v) => { const n = Number(v || 0); return n.toLocaleString("en-IN", { maximumFractionDigits: n >= 1000 ? 2 : n >= 1 ? 4 : 8 }); };
  // Exact rupees in a trade log, never "₹2K" for ₹1,500 (QA 1 Dec, phone width).
  const pnl = (v) => (v == null ? { text: "—", cls: "text-bz-muted" } : Math.abs(v) < 0.5 ? { text: "₹0", cls: "text-bz-muted" }
    : { text: `${v > 0 ? "+" : "−"}${inr(Math.abs(v))}`, cls: v > 0 ? "text-bz-accent" : "text-bz-miss" });
  return (
    <Card data-testid="paper-trades">
      <div className="flex items-baseline justify-between gap-3">
        <Label>Your trades</Label>
        <span className="text-[12px] text-bz-muted">{rows.length} {rows.length === 1 ? "trade" : "trades"} · practice money, 0.1% fee like KuCoin</span>
      </div>
      <div className="overflow-x-auto -mx-5 px-5">
        <table className="w-full text-[13px] sm:text-[14px] tabular sm:min-w-[640px]">
          <thead><tr className="text-left text-bz-muted text-[12px] sm:text-[13px]">
            <th className="py-2 pr-2 font-medium">Time</th>
            <th className="py-2 px-2 font-medium">Pair</th>
            <th className="py-2 px-2 font-medium">Side</th>
            <th className="py-2 px-2 font-medium text-right hidden sm:table-cell">Price</th>
            <th className="py-2 px-2 font-medium text-right hidden sm:table-cell">Quantity</th>
            <th className="py-2 px-2 font-medium text-right">Total</th>
            <th className="py-2 pl-2 font-medium text-right">P&amp;L</th>
          </tr></thead>
          <tbody>
            {shown.map((t) => (
              <tr key={t.id} className="border-t border-bz-line align-top" data-testid="paper-trade-row">
                <td className="py-2.5 pr-2">
                  <div className="whitespace-nowrap">{dtime(t.at)}</div>
                  <div className="text-[12px] text-bz-muted">{t.source}</div>
                  <div className="text-[12px] text-bz-muted hidden sm:block">{t.id}</div>
                </td>
                <td className="py-2.5 px-2 font-medium whitespace-nowrap">{t.symbol}/INR</td>
                <td className={`py-2.5 px-2 font-medium ${t.side === "buy" ? "text-bz-accent" : "text-bz-miss"}`}>{t.side === "buy" ? "Buy" : "Sell"}</td>
                <td className="py-2.5 px-2 text-right hidden sm:table-cell">{inrPrice(t.price_inr)}</td>
                <td className="py-2.5 px-2 text-right hidden sm:table-cell">{qty(t.qty)} {t.symbol}</td>
                <td className="py-2.5 px-2 text-right whitespace-nowrap">{inr(t.amount_inr)}<div className="text-[12px] text-bz-muted sm:hidden">{qty(t.qty)} {t.symbol}</div><div className="text-[12px] text-bz-muted sm:hidden">@ {inrPrice(t.price_inr)}</div>{Number(t.fee_inr) > 0 && <div className="text-[12px] text-bz-muted">fee {inr(t.fee_inr, 2)}</div>}</td>
                <td className={`py-2.5 pl-2 text-right whitespace-nowrap ${pnl(t.pnl_inr).cls}`}>{pnl(t.pnl_inr).text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 5 && (
        <Button variant="small" className="mt-3" onClick={() => setAll((v) => !v)} data-testid="paper-trades-toggle">
          {all ? "Show the latest 5" : `Show all ${rows.length}`}
        </Button>
      )}
    </Card>
  );
}

export function usePaper() {
  return useQuery({
    queryKey: ["paper"],
    queryFn: async () => {
      try { return (await api.get("/paper", { _silentGate: true })).data; }
      catch (e) { if (e?.response?.status === 404) return null; throw e; }
    },
    // Live prices, like an exchange: refresh every 20 s while the screen is open (not in a background tab).
    refetchInterval: (query) => (query.state.data?.started_at ? 20_000 : false),
  });
}

// Re-render every second (the Earn rewards counter and the "updated" clock).
function useNow(ms = 1000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), ms); return () => clearInterval(t); }, [ms]);
  return now;
}

const timeOf = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", second: "2-digit", timeZone: "Asia/Kolkata" });
const hm = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
const signed = (v, d = 0) => `${Number(v) >= 0 ? "+" : "−"}${inr(Math.abs(Number(v) || 0), d)}`;
const tone = (v) => (Number(v) >= 0 ? "text-bz-accent" : "text-bz-miss");
const PART_ORDER = ["base", "income", "trading", "meme"];

// Up and down on the indigo panel, where the usual green and red are too dark to read.
const heroTone = (v) => (Number(v) >= 0 ? "text-[#7ee5c6]" : "text-[#ff9dae]");

function LiveBadge({ asOf, fetching }) {
  useNow(1000);
  return (
    <span className="inline-flex items-center gap-1.5 text-[12px] text-bz-hero-muted" data-testid="paper-live">
      <span className="relative flex w-2 h-2" aria-hidden>
        <span className="absolute inline-flex w-full h-full rounded-full bg-[#7ee5c6] opacity-60 motion-safe:animate-ping" />
        <span className="relative inline-flex w-2 h-2 rounded-full bg-[#7ee5c6]" />
      </span>
      Live prices{asOf ? ` · ${fetching ? "updating…" : `updated ${timeOf(asOf)}`}` : ""}
    </span>
  );
}

// Each Earn product pays by the second at its practice rate: the counter keeps ticking between refreshes.
function EarnCard({ earn, asOf, onRedeem, busy }) {
  const now = useNow(1000);
  if (!(earn || []).length) return null;
  const secs = asOf ? Math.max(0, (now - new Date(asOf).getTime()) / 1000) : 0;
  return (
    <Card data-testid="paper-earn">
      <div className="flex items-baseline justify-between gap-3">
        <Label>Earn, your income engine</Label>
        <span className="text-[12px] text-bz-muted">Practice rates; real rates change daily</span>
      </div>
      <ul className="grid gap-x-8 md:grid-cols-2 divide-y md:divide-y-0 divide-bz-line">
        {earn.map((e) => {
          const perSec = (Number(e.per_day_inr) || 0) / 86400;
          const rewardInr = (Number(e.reward_inr) || 0) + perSec * secs;
          const qPerSec = e.apr ? (Number(e.principal_qty) * e.apr) / 100 / 365 / 86400 : 0;
          const rewardQty = (Number(e.reward_qty) || 0) + qPerSec * secs;
          return (
            <li key={e.key} className="py-3" data-testid={`earn-${e.key}`}>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="font-medium text-[15px]">{e.label}</div>
                  <div className="text-[13px] text-bz-muted">{Number(e.principal_qty).toLocaleString("en-IN", { maximumFractionDigits: e.asset === "USDT" ? 2 : 4 })} {e.asset} · since {hm(e.since)}</div>
                </div>
                {e.apr ? <Chip tone="bull">{e.apr}% a year</Chip> : null}
              </div>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <div className="rounded-bzbtn bg-bz-accent-tint px-3 py-2">
                  <div className="text-[12px] font-medium text-bz-accent">Earned so far</div>
                  <div className="text-[16px] font-medium tabular text-bz-accent" data-testid={`earn-reward-${e.key}`}>+₹{rewardInr.toFixed(rewardInr >= 10 ? 2 : 5)}</div>
                  <div className="text-[12px] text-bz-accent tabular truncate">+{rewardQty.toFixed(e.asset === "USDT" ? 6 : 8)} {e.asset}</div>
                </div>
                <div className="rounded-bzbtn bg-bz-inset px-3 py-2">
                  <div className="text-[12px] font-medium text-bz-muted">Value now</div>
                  <div className="text-[15px] font-medium tabular">{inr(e.value_inr)}</div>
                  <div className="text-[12px] text-bz-muted tabular">about {inr(e.per_day_inr, 2)} a day</div>
                </div>
              </div>
              <Button variant="small" className="mt-2" onClick={() => onRedeem(e)} loading={busy === e.key} data-testid={`earn-redeem-${e.key}`}>Take it out to the trading wallet</Button>
            </li>
          );
        })}
      </ul>
      <p className="text-[12px] text-bz-muted mt-1">Staking adds an income on top; the coin's own price still moves. USDT Earn here stands in for a principal-protected product like Shark Fin.</p>
    </Card>
  );
}

function PartsCard({ parts, value }) {
  const rows = PART_ORDER.map((k) => (parts || []).find((x) => x.key === k)).filter(Boolean);
  if (!rows.length) return null;
  return (
    <Card data-testid="paper-parts">
      <Label>Your four parts, live</Label>
      <div className="h-3 rounded-full overflow-hidden flex bg-bz-inset" aria-hidden>
        {rows.map((x, i) => <div key={x.key} style={{ width: `${x.pct}%`, background: SERIES[i] }} className="h-full border-r-2 border-bz-card last:border-r-0" />)}
      </div>
      <ul className="mt-2 divide-y divide-bz-line">
        {rows.map((x, i) => (
          <li key={x.key} className="py-2.5 flex items-center gap-2.5 text-[14px]">
            <span className="w-2.5 h-2.5 rounded-[3px] shrink-0" style={{ background: SERIES[i] }} aria-hidden />
            <span className="min-w-0 flex-1">{x.label}</span>
            <span className="text-bz-muted tabular">{x.pct}%</span>
            <span className="font-medium tabular w-[84px] text-right">{inr(x.value_inr)}</span>
          </li>
        ))}
      </ul>
      <p className="sr-only">Out of {inr(value)}</p>
    </Card>
  );
}

function HistoryChart({ history, ticks, start }) {
  // Days once there are a few; before that, today's points (one every 2 minutes) so the line moves on day one.
  const daily = (history || []).length >= 3;
  const rows = daily ? history.map((h) => ({ date: h.date, value: h.value_inr }))
    : [{ date: null, value: start }, ...(ticks || []).map((t) => ({ date: t.at, value: t.value_inr }))].filter((r) => r.date);
  if (rows.length < 2) return <p className="text-[14px] text-bz-hero-muted">The line starts moving within a few minutes, at live prices.</p>;
  const fmt = daily ? sdate : hm;
  // A fresh ₹1 lakh account moves by a few hundred rupees, so rounding to ₹1,000 made every label "₹100K"
  // (5 Dec). Small moves show full rupees; bigger ones lakhs / thousands with a decimal.
  const vals = rows.map((r) => r.value);
  const small = Math.max(...vals) - Math.min(...vals) < 5000;
  const yfmt = (v) => (small ? `₹${Math.round(v).toLocaleString("en-IN")}`
    : Math.abs(v) >= 1e5 ? `₹${Number((v / 1e5).toFixed(2))} L` : `₹${Number((v / 1000).toFixed(1))}K`);
  return (
    <div className="h-52 -mx-2" role="img" aria-label="Paper Money value over time">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
          <CartesianGrid stroke="var(--bz-hero-line)" vertical={false} />
          <XAxis dataKey="date" tick={HERO_TICK} tickLine={false} axisLine={false} minTickGap={36} tickFormatter={fmt} />
          <YAxis domain={["auto", "auto"]} tick={HERO_TICK} tickLine={false} axisLine={false} width={small ? 76 : 64} tickFormatter={yfmt} />
          <Tooltip {...TOOLTIP} labelFormatter={fmt} formatter={(v) => [inr(v, 2), "Value"]} />
          <Area type="monotone" dataKey="value" stroke={C.gold} strokeWidth={2.5} fill={C.gold} fillOpacity={0.14} dot={false} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

function TradeForm({ paper, onPaper }) {
  const held = (paper.positions || []).map((p) => p.symbol);
  const symbols = Array.from(new Set([...(paper.tradable?.length ? paper.tradable : COINS), ...held]));
  const [f, setF] = useState({ symbol: "BTC", side: "buy", amount_inr: 5000 });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  if (!paper.can_trade) {
    return (
      <Card inset className="flex items-start gap-3" data-testid="paper-locked">
        <Lock className="w-5 h-5 text-bz-gold-deep shrink-0 mt-0.5" aria-hidden />
        <div>
          <p className="font-medium">Buying and selling with Paper Money is in the ₹2,000 plan.</p>
          <p className="text-[14px] text-bz-muted mt-0.5">You can still watch how your plan's practice money does every day.</p>
          <Link to="/app/plans?plan=lite&from=paper_trade" className="inline-block mt-2 text-sm font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Upgrade to the ₹2,000 plan</Link>
        </div>
      </Card>
    );
  }
  const pos = (paper.positions || []).find((x) => x.symbol === f.symbol);
  const price = Number(pos?.price_inr) || 0;
  const heldVal = Number(pos?.value_inr) || 0;
  const feeRate = (Number(paper.fee_pct) || 0.1) / 100;
  const pctFee = Number(paper.fee_pct) || 0.1;
  const minTrade = Number(paper.min_trade_inr) || 100;
  const amt = Number(f.amount_inr) || 0;
  const max = f.side === "buy" ? Number(paper.cash_inr) || 0 : heldVal;
  const qtyFmt = (v) => Number(v || 0).toLocaleString("en-IN", { maximumFractionDigits: v >= 1000 ? 2 : v >= 1 ? 4 : 8 });
  const trade = async (e) => {
    e.preventDefault();
    setErr(""); setOk(""); setBusy(true);
    try {
      const { data } = await api.post("/paper/trade", { symbol: f.symbol, side: f.side, amount_inr: Number(f.amount_inr) });
      onPaper(data);
      if (f.side === "buy") {
        const t = (data?.trades || [])[0];
        setOk(t ? `Bought ${qtyFmt(t.qty)} ${f.symbol} at ${inrPrice(t.price_inr)} for ${inr(t.amount_inr + (t.fee_inr || 0))} (practice, fee ${inr(t.fee_inr, 2)}).` : `Bought ${inr(f.amount_inr)} of ${f.symbol} (practice).`);
      }
      else {
        // The server sells at most what you hold: report the real amount from the cash that came back.
        const got = Math.max(0, Number(data?.cash_inr || 0) - Number(paper.cash_inr || 0));
        const all = !(data?.positions || []).some((x) => x.symbol === f.symbol);
        setOk(`Sold ${inr(got)} of ${f.symbol}${all ? ", all you held" : ""} (practice).`);
      }
    } catch (e2) { setErr(apiError(e2)); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={trade} className="space-y-3" data-testid="paper-trade">
      <Label className="mb-0">Practice a trade</Label>
      <Segmented options={[{ value: "buy", label: "Buy" }, { value: "sell", label: "Sell" }]} value={f.side} onChange={(v) => { setF({ ...f, side: v }); setOk(""); setErr(""); }} label="Buy or sell" testid="paper-side" />
      <div className="grid grid-cols-2 gap-2">
        <Field label="Coin"><Select value={f.symbol} onChange={(e) => { setF({ ...f, symbol: e.target.value }); setOk(""); setErr(""); }} data-testid="paper-symbol">{symbols.map((s) => <option key={s}>{s}</option>)}</Select></Field>
        <Field label="Amount"><MoneyInput value={f.amount_inr} onChange={(v) => setF({ ...f, amount_inr: v })} data-testid="paper-amount" /></Field>
      </div>
      <div className="flex items-center justify-between gap-2 text-[13px]">
        <span className="text-bz-muted tabular" data-testid="paper-preview">
          {price ? <>≈ {qtyFmt(amt * (1 - feeRate) / price)} {f.symbol} at {inrPrice(price)} · fee {inr(amt * feeRate, 2)}</> : <>Live price at the moment you trade · fee {pctFee}%</>}
        </span>
        <button type="button" className="font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink px-2 py-1 shrink-0" onClick={() => setF({ ...f, amount_inr: Math.floor(max) })} disabled={max < minTrade} data-testid="paper-max">Max</button>
      </div>
      <Button type="submit" className="w-full" loading={busy} disabled={!amt || amt < minTrade} data-testid="paper-submit">{f.side === "buy" ? "Practice buy" : "Practice sell"}</Button>
      {err && <p className="text-sm text-bz-miss" role="alert">{err}</p>}
      {ok && <p className="text-sm text-bz-accent font-medium" role="status">{ok}</p>}
      <p className="text-[12px] text-bz-muted">Trading wallet: {inr(paper.cash_inr)}{f.side === "sell" && held.includes(f.symbol) ? ` · you hold ${inr(heldVal)} of ${f.symbol}` : ""}. Market orders at the live price, {pctFee}% fee like KuCoin; smallest trade {inr(minTrade)}. No real money moves.</p>
    </form>
  );
}

const PART_TAG = { base: "Base", income: "Income", trading: "Trading", meme: "Meme" };

function startLine(plan) {
  const sp = plan?.split || RISK_SPLIT[plan?.risk] || RISK_SPLIT.moderate;
  const r = (pct) => inr(1e5 * pct / 100);
  return `${r(sp.base)} into Bitcoin, Ethereum and Solana, ${r(sp.income)} into SOL staking, USDT Earn and KCS, `
    + `${r(sp.meme)} into BONK, PENGU and FLOKI, and ${r(sp.trading)} stays in your trading wallet for practice trades. `
    + "Live prices, a 0.1% fee like KuCoin, and staking that pays by the second. No real money moves.";
}

// One figure on the indigo panel.
const HeroStat = ({ label, value, sub }) => (
  <div className="min-w-0">
    <div className="text-[13px] text-bz-hero-muted">{label}</div>
    <div className="text-[18px] font-medium tabular mt-0.5">{value}</div>
    {sub && <div className="text-[12px] text-bz-hero-muted">{sub}</div>}
  </div>
);

export default function PaperSection({ selectedPlan, plansLoading, onMakePlan }) {
  const qc = useQueryClient();
  const q = usePaper();
  const confirm = useConfirm();
  const [busy, setBusy] = useState(null);
  const [err, setErr] = useState("");
  const setPaper = (d) => { qc.setQueryData(["paper"], d); qc.invalidateQueries({ queryKey: ["plans"] }); };
  const act = async (kind) => {
    setErr(""); setBusy(kind);
    try {
      const { data } = kind === "start" ? await api.post("/paper/start", { plan_id: selectedPlan?.id })
        : kind === "rebalance" ? await api.post("/paper/rebalance") : await api.post("/paper/reset");
      setPaper(data);
    } catch (e) { setErr(apiError(e)); } finally { setBusy(null); }
  };
  const redeem = async (e) => {
    if (!(await confirm({ title: `Take out ${e.label}?`, confirmLabel: "Take it out",
      body: `Your ${e.asset} and the rewards so far go back to the trading wallet as rupees, at the live price.` }))) return;
    setErr(""); setBusy(e.key);
    try { setPaper((await api.post(`/paper/earn/${e.key}/redeem`)).data); } catch (x) { setErr(apiError(x)); } finally { setBusy(null); }
  };
  const askReset = async () => {
    if (await confirm({ title: "Start Paper Money over?", danger: true, confirmLabel: "Reset paper money",
      body: "Your practice coins, trades and value history are cleared, and you get a fresh ₹1,00,000 of paper money." })) act("reset");
  };

  if (q.isLoading || plansLoading) return <Card><Skeleton lines={4} /></Card>;
  if (q.isError) return <ErrorCard error={q.error} onRetry={() => q.refetch()} what="Paper Money" />;
  const p = q.data;
  const started = p && (p.started_at || (p.positions || []).length);
  if (!started) {
    return (
      <div className="space-y-2">
        <Empty icon={Wallet} title="Practise your plan with ₹1,00,000 of paper money"
          sub={selectedPlan ? startLine(selectedPlan) : "Make a plan first. Paper Money puts ₹1,00,000 of practice money into its four parts at live prices."}
          action={selectedPlan ? <Button onClick={() => act("start")} loading={busy === "start"} data-testid="paper-start">Start Paper Money on this plan</Button> : <Button onClick={onMakePlan}>Make my plan</Button>} />
        {err && <p className="text-sm text-bz-miss text-center" role="alert">{err}</p>}
      </div>
    );
  }
  const up = Number(p.pnl_inr) >= 0;
  const drift = p.plan_drift;
  const b = p.bench;
  return (
    <div className="space-y-4" data-testid="paper-section">
      {drift && (
        <section className="rounded-bzcard border-2 border-bz-gold bg-bz-gold-tint px-5 py-4" data-testid="paper-drift" role="status">
          <p className="font-medium text-[16px]">Your practice money doesn't follow your plan's split yet.</p>
          <p className="text-[15px] mt-1">{drift.msg || `"${drift.goal_name}" has changed since you started.`}</p>
          <div className="flex flex-wrap items-center gap-3 mt-3">
            <Button onClick={() => act("rebalance")} loading={busy === "rebalance"} data-testid="paper-rebalance">Rebalance into the four parts</Button>
            <span className="text-[13px] text-bz-muted">Sells and re-buys at live prices (0.1% fee). Your history stays.</span>
          </div>
        </section>
      )}
      <section className="rounded-bzhero bg-bz-hero text-bz-hero-ink p-5 lg:p-7" aria-label="Paper Money value">
        <div className="grid gap-6 lg:grid-cols-12 lg:gap-8">
          <div className="lg:col-span-5 min-w-0">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <h2 className="text-[15px] text-bz-hero-muted">Paper Money value</h2>
              <span className="lg:hidden"><LiveBadge asOf={p.as_of} fetching={q.isFetching} /></span>
            </div>
            <div className="text-[40px] lg:text-[44px] font-medium leading-none tabular mt-2" data-testid="paper-value">{inr(p.value_inr)}</div>
            <div className={`text-[16px] font-medium mt-2.5 ${heroTone(p.pnl_inr)}`}>{up ? "+" : "−"}{inr(Math.abs(p.pnl_inr || 0))} ({up ? "+" : "−"}{Math.abs(Number(p.pnl_pct) || 0).toFixed(1)}%) since you started</div>
            {p.started_at && <div className="text-[13px] text-bz-hero-muted mt-1">Started {sdate(p.started_at)} with {inr(p.start_inr)}</div>}
            {b && (
              <p className="text-[14px] leading-relaxed mt-5 pt-4 border-t border-bz-hero-line text-bz-hero-muted" data-testid="paper-bench">
                {b.since && p.started_at && String(b.since).slice(0, 10) !== String(p.started_at).slice(0, 10)
                  ? <>If the {inr(b.base_inr)} you rebalanced on {sdate(b.since)} had gone into Bitcoin alone, it would be </>
                  : <>If all {inr(b.base_inr || p.start_inr)} had gone into Bitcoin alone, it would be </>}
                <b className="tabular font-medium text-bz-hero-ink">{inr(b.value_inr)}</b>.{" "}
                Your plan is <b className={`font-medium ${heroTone(b.ahead_inr)}`}>{Number(b.ahead_inr) >= 0 ? "ahead" : "behind"} by {inr(Math.abs(b.ahead_inr))}</b>.
              </p>
            )}
          </div>
          <div className="lg:col-span-7 min-w-0">
            <div className="hidden lg:flex justify-end mb-2"><LiveBadge asOf={p.as_of} fetching={q.isFetching} /></div>
            <HistoryChart history={p.history} ticks={p.ticks} start={p.start_inr} />
          </div>
        </div>
        <div className="mt-6 pt-5 border-t border-bz-hero-line grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-x-4 gap-y-4" data-testid="paper-pnl-split">
          <HeroStat label="Trading wallet" value={inr(p.cash_inr)} />
          <HeroStat label="In coins" value={inr(p.coins_inr)} />
          <HeroStat label="In Earn" value={inr(p.earn_inr)} />
          <HeroStat label="Coins you hold" value={<span className={heroTone(p.unrealised_inr)}>{signed(p.unrealised_inr)}</span>} sub="profit or loss" />
          <HeroStat label="Coins you sold" value={<span className={heroTone(p.realised_inr)}>{signed(p.realised_inr)}</span>} sub="profit or loss" />
          <HeroStat label="Fees paid" value={inr(p.fees_inr, 2)} sub={`${p.fee_pct || 0.1}% a trade`} />
        </div>
      </section>
      <div className="grid gap-4 lg:grid-cols-12 items-start">
        <div className="lg:col-span-5 lg:order-2 space-y-4 min-w-0">
          <Card><TradeForm paper={p} onPaper={setPaper} /></Card>
          <PartsCard parts={p.parts} value={p.value_inr} />
        </div>
        <div className="lg:col-span-7 space-y-4 min-w-0">
      {(p.positions || []).length > 0 && (
        <Card data-testid="paper-positions">
          <div className="flex items-baseline justify-between gap-3">
            <Label>Coins you hold</Label>
            <span className="text-[12px] text-bz-muted inline-flex items-center gap-1"><Coins className="w-3.5 h-3.5" aria-hidden />{p.positions.length} coins</span>
          </div>
          <div className="overflow-x-auto -mx-5 px-5">
            <table className="w-full text-[13px] sm:text-[14px] tabular sm:min-w-[520px]">
              <thead><tr className="text-left text-bz-muted text-[13px]">
                <th className="py-2 pr-2 font-medium">Coin</th><th className="py-2 px-2 font-medium text-right hidden sm:table-cell">Avg buy</th>
                <th className="py-2 px-2 font-medium text-right hidden sm:table-cell">Price now</th>
                <th className="py-2 px-2 font-medium text-right">Value</th><th className="py-2 pl-2 font-medium text-right">P&amp;L</th></tr></thead>
              <tbody>
                {p.positions.map((x) => (
                  <tr key={x.symbol} className="border-t border-bz-line align-top">
                    <td className="py-2.5 pr-2">
                      <div className="font-medium">{x.symbol} <span className="text-[12px] font-normal text-bz-muted">{PART_TAG[x.part] || ""}</span></div>
                      <div className="text-[12px] text-bz-muted">{Number(x.qty || 0).toLocaleString("en-IN", { maximumFractionDigits: x.qty >= 1000 ? 0 : 6 })}{x.change_24h != null && <> · 24h <Move v={x.change_24h} /></>}</div>
                    </td>
                    <td className="py-2.5 px-2 text-right hidden sm:table-cell">{inrPrice(x.avg_price_inr)}</td>
                    <td className="py-2.5 px-2 text-right hidden sm:table-cell">{inrPrice(x.price_inr)}</td>
                    <td className="py-2.5 px-2 text-right"><Rs v={x.value_inr} /></td>
                    <td className="py-2.5 pl-2 text-right whitespace-nowrap"><div className={tone(x.pnl_inr)}>{signed(x.pnl_inr, Math.abs(x.pnl_inr) < 100 ? 2 : 0)}</div><div className="text-[12px]"><Move v={x.pnl_pct} /></div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-[12px] text-bz-muted mt-2">P&amp;L includes the 0.1% buy fee, so a coin starts a little below zero, just like on an exchange.</p>
        </Card>
      )}
        </div>
      </div>
      <EarnCard earn={p.earn} asOf={p.as_of} onRedeem={redeem} busy={busy} />
      <TradeHistory trades={p.trades} />
      <div className="flex flex-wrap gap-2 items-center">
        {selectedPlan && p.plan_id !== selectedPlan.id && <Button variant="quiet" onClick={() => act("start")} loading={busy === "start"}>Restart on "{selectedPlan.goal_name}"</Button>}
        <Button variant="small" onClick={askReset} loading={busy === "reset"} data-testid="paper-reset">Reset paper money</Button>
      </div>
      {err && <p className="text-sm text-bz-miss" role="alert">{err}</p>}
    </div>
  );
}

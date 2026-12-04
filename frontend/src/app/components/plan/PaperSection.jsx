// Paper Money: value, P&L, positions, history chart, buy / sell (₹2,000 plan), reset.
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Lock, Wallet } from "lucide-react";
import { api, apiError } from "@/lib/api";
import { dtime, inr, inrPrice, inrShort, sdate } from "@/lib/format";

const Rs = ({ v }) => <><span className="sm:hidden">{inrShort(v)}</span><span className="hidden sm:inline">{inr(v)}</span></>;
import { AXIS_TICK, C, TOOLTIP } from "../chart";
import { Button, Card, Empty, ErrorCard, Field, Label, MoneyInput, Segmented, Select, Skeleton, Stat } from "../ui";
import { Move } from "../common";
import { useConfirm } from "../Confirm";

const COINS = ["BTC", "ETH", "SOL", "XRP"];   // fallback; the server sends the full list as `tradable`
const lakhAxis = (v) => (Math.abs(v) >= 1e5 ? `₹${(v / 1e5).toFixed(2)} L` : `₹${Math.round(v / 1000)}K`);

// Every practice fill, newest first, shaped like an exchange's trade history (time, pair, side, price, quantity, total,
// fee, realised P&L on sells). Feedback 30 Nov: the console had no record of the trades made.
function TradeHistory({ trades }) {
  const [all, setAll] = useState(false);
  const rows = trades || [];
  if (!rows.length) return null;
  const shown = all ? rows : rows.slice(0, 10);
  // Decimals by size, like an exchange: 7,07,334.78 PEPE, 77.3150 DOGE, 0.00017564 BTC.
  const qty = (v) => { const n = Number(v || 0); return n.toLocaleString("en-IN", { maximumFractionDigits: n >= 1000 ? 2 : n >= 1 ? 4 : 8 }); };
  // Exact rupees in a trade log, never "₹2K" for ₹1,500 (QA 1 Dec, phone width).
  const pnl = (v) => (v == null ? { text: "—", cls: "text-bz-muted" } : Math.abs(v) < 0.5 ? { text: "₹0", cls: "text-bz-muted" }
    : { text: `${v > 0 ? "+" : "−"}${inr(Math.abs(v))}`, cls: v > 0 ? "text-bz-accent" : "text-bz-miss" });
  return (
    <Card data-testid="paper-trades">
      <div className="flex items-baseline justify-between gap-3">
        <Label>Transaction history</Label>
        <span className="text-[12px] text-bz-muted">{rows.length} {rows.length === 1 ? "trade" : "trades"} · practice, no fees</span>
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
                  <div className="text-[11px] text-bz-muted">{t.source}</div>
                  <div className="text-[11px] text-bz-muted font-bzmono hidden sm:block">{t.id}</div>
                </td>
                <td className="py-2.5 px-2 font-semibold whitespace-nowrap">{t.symbol}/INR</td>
                <td className={`py-2.5 px-2 font-semibold ${t.side === "buy" ? "text-bz-accent" : "text-bz-miss"}`}>{t.side === "buy" ? "Buy" : "Sell"}</td>
                <td className="py-2.5 px-2 text-right hidden sm:table-cell">{inrPrice(t.price_inr)}</td>
                <td className="py-2.5 px-2 text-right hidden sm:table-cell">{qty(t.qty)} {t.symbol}</td>
                <td className="py-2.5 px-2 text-right whitespace-nowrap">{inr(t.amount_inr)}<div className="text-[11px] text-bz-muted sm:hidden">{qty(t.qty)} {t.symbol}</div><div className="text-[11px] text-bz-muted sm:hidden">@ {inrPrice(t.price_inr)}</div></td>
                <td className={`py-2.5 pl-2 text-right whitespace-nowrap ${pnl(t.pnl_inr).cls}`}>{pnl(t.pnl_inr).text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 10 && (
        <Button variant="small" className="mt-3" onClick={() => setAll((v) => !v)} data-testid="paper-trades-toggle">
          {all ? "Show the latest 10" : `Show all ${rows.length}`}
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
  });
}

function HistoryChart({ history, start }) {
  const rows = (history || []).map((h) => ({ date: h.date, value: h.value_inr }));
  if (rows.length < 2) return <p className="text-[13px] text-bz-muted">The chart fills in day by day.</p>;
  const up = rows[rows.length - 1].value >= (start || rows[0].value);
  return (
    <div className="h-48 -mx-2" role="img" aria-label="Paper Money value over time">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
          <CartesianGrid stroke={C.line} vertical={false} />
          <XAxis dataKey="date" tick={AXIS_TICK} tickLine={false} axisLine={false} minTickGap={36} tickFormatter={sdate} />
          <YAxis domain={["auto", "auto"]} tick={AXIS_TICK} tickLine={false} axisLine={false} width={64} tickFormatter={lakhAxis} />
          <Tooltip {...TOOLTIP} labelFormatter={sdate} formatter={(v) => [inr(v), "Value"]} />
          <Line type="monotone" dataKey="value" stroke={up ? C.accent : C.miss} strokeWidth={2.5} dot={false} isAnimationActive={false} />
        </LineChart>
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
          <p className="font-semibold">Buying and selling with Paper Money is in the ₹2,000 plan.</p>
          <p className="text-[14px] text-bz-muted mt-0.5">You can still watch how your plan's practice money does every day.</p>
          <Link to="/app/plans?plan=lite&from=paper_trade" className="inline-block mt-2 text-sm font-semibold text-bz-accent">Upgrade to the ₹2,000 plan</Link>
        </div>
      </Card>
    );
  }
  const trade = async (e) => {
    e.preventDefault();
    setErr(""); setOk(""); setBusy(true);
    try {
      const { data } = await api.post("/paper/trade", { symbol: f.symbol, side: f.side, amount_inr: Number(f.amount_inr) });
      onPaper(data);
      if (f.side === "buy") setOk(`Bought ${inr(f.amount_inr)} of ${f.symbol} (practice).`);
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
      <Button type="submit" className="w-full" loading={busy} disabled={!Number(f.amount_inr)} data-testid="paper-submit">{f.side === "buy" ? "Practice buy" : "Practice sell"}</Button>
      {err && <p className="text-sm text-bz-miss" role="alert">{err}</p>}
      {ok && <p className="text-sm text-bz-accent font-semibold" role="status">{ok}</p>}
      <p className="text-[12px] text-bz-muted">Cash available: {inr(paper.cash_inr)}. Trades use the live price; no real money moves.</p>
    </form>
  );
}

export default function PaperSection({ selectedPlan }) {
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
  const askReset = async () => {
    if (await confirm({ title: "Start Paper Money over?", danger: true, confirmLabel: "Reset paper money",
      body: "Your practice coins, trades and value history are cleared, and you get a fresh ₹1,00,000 of paper money." })) act("reset");
  };

  if (q.isLoading) return <Card><Skeleton lines={4} /></Card>;
  if (q.isError) return <ErrorCard error={q.error} onRetry={() => q.refetch()} what="Paper Money" />;
  const p = q.data;
  const started = p && (p.started_at || (p.positions || []).length);
  if (!started) {
    return (
      <Empty icon={Wallet} title="Practise your plan with ₹1,00,000 of paper money"
        sub="₹45,000 of pretend money goes into the Bitcoin, Ethereum and Solana part of your plan. The rest stays as cash: the DeFi, trading and meme parts, plus ₹10,000 for practice trades. We track it at live prices, so you see how it feels before using real money."
        action={selectedPlan ? <Button onClick={() => act("start")} loading={busy === "start"} data-testid="paper-start">Start Paper Money on this plan</Button> : <span className="text-sm text-bz-muted">Make a plan first.</span>} />
    );
  }
  const up = Number(p.pnl_inr) >= 0;
  const drift = p.plan_drift;
  return (
    <div className="space-y-4" data-testid="paper-section">
      {drift && (
        <section className="rounded-bzcard border-2 border-bz-gold bg-bz-gold-tint px-5 py-4" data-testid="paper-drift" role="status">
          <p className="font-semibold text-[16px]">Your practice money still follows your old split.</p>
          <p className="text-[15px] mt-1">
            "{drift.goal_name}" is now {drift.plan_split.map((a) => `${a.pct}% ${a.symbol}`).join(", ")}
            {drift.not_in_plan.length > 0 && <>, but Paper Money still holds {drift.not_in_plan.join(" and ")}</>}
            {drift.missing.length > 0 && <>{drift.not_in_plan.length ? " and has no " : ", but Paper Money has no "}{drift.missing.join(" or ")}</>}.
          </p>
          <div className="flex flex-wrap items-center gap-3 mt-3">
            <Button onClick={() => act("rebalance")} loading={busy === "rebalance"} data-testid="paper-rebalance">Rebalance to the new split</Button>
            <span className="text-[13px] text-bz-muted">Sells and re-buys at today's prices. Your value history stays.</span>
          </div>
        </section>
      )}
      <Card>
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div>
            <Label className="mb-1">Paper Money value</Label>
            <div className="font-bzserif text-[38px] font-semibold leading-none tabular">{inr(p.value_inr)}</div>
            <div className={`text-[15px] font-semibold mt-1.5 ${up ? "text-bz-accent" : "text-bz-miss"}`}>{up ? "+" : "−"}{inr(Math.abs(p.pnl_inr || 0))} (<Move v={p.pnl_pct} className="!font-semibold" />)</div>
          </div>
          {p.started_at && <span className="text-[12px] text-bz-muted">Started {sdate(p.started_at)} with {inr(p.start_inr)}</span>}
        </div>
        <div className="grid grid-cols-2 gap-2 mt-4">
          <Stat label="Cash" value={inr(p.cash_inr)} />
          <Stat label="In coins" value={inr((Number(p.value_inr) || 0) - (Number(p.cash_inr) || 0))} />
        </div>
        <div className="mt-4"><HistoryChart history={p.history} start={p.start_inr} /></div>
      </Card>
      {(p.positions || []).length > 0 && (
        <Card>
          <Label>Positions</Label>
          <div className="overflow-x-auto -mx-5 px-5">
            <table className="w-full text-[13px] sm:text-[14px] tabular sm:min-w-[420px]">
              <thead><tr className="text-left text-bz-muted text-[13px]">
                <th className="py-2 pr-2 font-medium">Coin</th><th className="py-2 px-2 font-medium text-right hidden sm:table-cell">Qty</th><th className="py-2 px-2 font-medium text-right">Avg price</th>
                <th className="py-2 px-2 font-medium text-right">Value</th><th className="py-2 pl-2 font-medium text-right">P&amp;L</th></tr></thead>
              <tbody>
                {p.positions.map((x) => (
                  <tr key={x.symbol} className="border-t border-bz-line">
                    <td className="py-2.5 pr-2 font-semibold">{x.symbol}</td>
                    <td className="py-2.5 px-2 text-right hidden sm:table-cell">{Number(x.qty || 0).toLocaleString("en-IN", { maximumFractionDigits: 6 })}</td>
                    <td className="py-2.5 px-2 text-right">{inrPrice(x.avg_price_inr)}</td>
                    <td className="py-2.5 px-2 text-right"><Rs v={x.value_inr} /></td>
                    <td className="py-2.5 pl-2 text-right"><Move v={x.pnl_pct} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      <Card><TradeForm paper={p} onPaper={setPaper} /></Card>
      <TradeHistory trades={p.trades} />
      <div className="flex flex-wrap gap-2 items-center">
        {selectedPlan && p.plan_id !== selectedPlan.id && <Button variant="quiet" onClick={() => act("start")} loading={busy === "start"}>Restart on "{selectedPlan.goal_name}"</Button>}
        <Button variant="small" onClick={askReset} loading={busy === "reset"} data-testid="paper-reset">Reset paper money</Button>
      </div>
      {err && <p className="text-sm text-bz-miss" role="alert">{err}</p>}
    </div>
  );
}

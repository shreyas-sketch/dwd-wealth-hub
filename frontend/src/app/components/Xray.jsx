// Coin X-Ray: one input → a plain safe / risky / likely-scam answer. Used on the public page and /app/xray.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, ScanSearch, XCircle } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { api, apiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { track } from "@/lib/attribution";
import { usd, usdShort } from "@/lib/format";
import { Button, Card, Chip, Disclaimer, Label, LinkButton } from "./ui";
import { Hero, HERO_COLORS } from "./Hero";
import { LockCard, Move, UsageLine, VerdictChip, XRAY } from "./common";
import { newAccountLine, signupLabel, useTrialDays } from "@/lib/trial";

const SEV = { high: "bear", medium: "gold", low: "muted" };
// What people get sent. A tap fills the box; nothing is checked until they press the button.
const EXAMPLES = ["Pepe", "Double your USDT in 7 days, join our group", "https://claim-free-usdt.example"];
const KIND = { coin: "Coin", link: "Link", message: "Message" };

function Fact({ k, v }) {
  if (v === null || v === undefined || v === "") return null;
  return (
    <div className="flex justify-between gap-3 py-2 border-b border-bz-line last:border-0 text-[14px]">
      <span className="text-bz-muted">{k}</span>
      <span className="font-medium text-right break-all">{v}</span>
    </div>
  );
}

// The four checks from the workshop (Day 1 slide 54), in the same order and words.
function FourChecks({ checks, verdict, user }) {
  const rows = [
    ["What does it do?", checks.what_it_does],
    ["How much of it is there?", checks.supply?.line],
    ["Who is buying it?", checks.holders?.line],
    ["What is the chart saying?", checks.chart?.line],
  ];
  return (
    <Card data-testid="xray-checks">
      <Label>The four checks</Label>
      <ol className="space-y-3.5">
        {rows.map(([q, a], i) => (
          <li key={q} className="flex gap-3">
            <span className="w-6 h-6 rounded-full bg-bz-gold-tint text-bz-gold text-[13px] font-semibold grid place-items-center shrink-0 tabular">{i + 1}</span>
            <div className="min-w-0">
              <p className="font-medium text-[15px]">{q}</p>
              <p className="text-[14px] text-bz-muted mt-0.5 leading-relaxed">{a || "Not enough data for this one."}</p>
              {i === 3 && verdict && (
                <div className="mt-2 flex items-center gap-2 flex-wrap">
                  <span className="text-[13px] font-medium">Today's AI verdict:</span>
                  <VerdictChip v={verdict.verdict} conf={verdict.confidence} />
                  {user && verdict.symbol && <Link to={`/app/coin/${verdict.symbol}`} className="text-sm font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Open coin page</Link>}
                </div>
              )}
              {i === 3 && verdict?.summary && <p className="text-[14px] text-bz-muted mt-1">{verdict.summary}</p>}
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}

const joinAnd = (xs) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : xs[0]);

// Day 2 scam check: who made it, who holds it, whether you can sell it, then what the owner can do and the trading
// pool. A row we have no answer for says so or is left out; it is never shown as good news.
function SafetyScan({ s }) {
  const venues = s.traded_on || [];
  const where = joinAnd(venues);
  const sell = s.can_sell === true ? (where ? `Yes, it trades on ${where}` : s.sell_test === "passed" ? "Yes, our test sell went through" : "Yes, no sell block found")
    : s.can_sell === false ? "No, selling can be blocked" : "Couldn't check";
  const missing = s.scan_failed ? "Couldn't check right now" : "Not shown by the scan";
  const tax = s.buy_tax_pct != null && s.sell_tax_pct != null ? `${+s.buy_tax_pct.toFixed(1)}% to buy, ${+s.sell_tax_pct.toFixed(1)}% to sell` : null;
  const powers = s.owner_powers || [];
  const owner = s.owner === "none" ? "No owner control found"
    : powers.length ? `Can ${joinAnd(powers)}` : s.owner === "hidden" ? "The real owner is hidden"
      : s.owner === "active" ? "Has an owner, no risky powers found" : "Couldn't check";
  const trades = s.buys_24h != null && s.sells_24h != null ? `${s.buys_24h.toLocaleString("en-IN")} buys, ${s.sells_24h.toLocaleString("en-IN")} sells` : null;
  const age = s.pool_age_days == null ? null : s.pool_age_days < 1 ? "Less than a day" : `${s.pool_age_days.toLocaleString("en-IN")} day${s.pool_age_days === 1 ? "" : "s"}`;
  const holds = [s.holders != null && `${Number(s.holders).toLocaleString("en-IN")} wallets`,
                 s.top10_pct != null && `top 10 hold ${Math.round(s.top10_pct)}%`].filter(Boolean).join(", ");
  const made = [s.creator && `Wallet ${s.creator}`, s.creator_pct != null && `still holds ${s.creator_pct}%`].filter(Boolean).join(", ");
  return (
    <Card data-testid="xray-safety">
      <Label>Token safety scan</Label>
      <Fact k="Who made it" v={made || missing} />
      <Fact k="Who holds it" v={holds || missing} />
      <Fact k="Can you sell it?" v={<span className={s.can_sell === false ? "text-bz-miss" : s.can_sell ? "text-bz-accent" : ""}>{sell}</span>} />
      <Fact k="Trading tax" v={tax} />
      <Fact k="What can the owner do?" v={owner} />
      <Fact k="Money in its trading pools" v={s.liquidity_usd != null ? usdShort(s.liquidity_usd) : s.pool_failed ? "Couldn't check right now" : null} />
      <Fact k="Pool locked" v={s.pool_locked_pct != null ? `${s.pool_locked_pct}%` : null} />
      <Fact k="Pool trades in 24h" v={trades} />
      <Fact k="Trading for" v={age} />
      {s.pool_failed && (
        <p className="text-[14px] mt-3 rounded-bzbtn bg-bz-gold-tint px-4 py-3" data-testid="xray-pool-failed">
          We couldn't check its trading pool this time, so a warning may be missing. Check again in a minute.
        </p>
      )}
      <p className="text-[13px] text-bz-muted mt-3">A clean scan means we found no warning signs. It doesn't prove a coin is genuine.</p>
    </Card>
  );
}

export function XrayResult({ r }) {
  const { user } = useAuth();
  const x = XRAY[r.label] || { label: r.label || "Unknown", tone: "muted" };
  const tone = { safe: HERO_COLORS.good, likely_scam: HERO_COLORS.bad }[r.label] || HERO_COLORS.warn;
  const c = r.coin;
  const score = Math.max(0, Math.min(100, Number(r.score) || 0));
  return (
    <div className="space-y-3 rise-in" data-testid="xray-result">
      <Hero>
        <p className="text-[15px] font-medium" style={{ color: tone }}>{x.label}{r.kind ? <span className="text-bz-hero-muted font-normal">, {(KIND[r.kind] || r.kind).toLowerCase()} check</span> : null}</p>
        <p className="text-[24px] sm:text-[28px] font-medium leading-snug mt-1.5 max-w-[34ch] break-words" data-testid="xray-headline">{r.headline || "Here is what we found."}</p>
        <div className="mt-6">
          <div className="flex justify-between items-baseline text-[14px]"><span>Risk score</span><span className="tabular"><b className="text-[20px] font-medium">{score}</b> of 100</span></div>
          <div className="mt-2 h-2.5 rounded-full bg-bz-hero-line overflow-hidden" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={score} aria-label="Risk score"><div className="h-full rounded-full" style={{ width: `${Math.max(score, 2)}%`, background: tone }} /></div>
          <div className="flex justify-between text-[13px] text-bz-hero-muted mt-1.5"><span>Lower risk</span><span>Higher risk</span></div>
        </div>
        {r.query && <p className="text-[13px] text-bz-hero-muted mt-3 break-all line-clamp-2">You checked: {r.query}</p>}
      </Hero>

      <div className={r.red_flags?.length > 0 && r.green_flags?.length > 0 ? "grid gap-3 md:grid-cols-2" : ""}>
        {r.red_flags?.length > 0 && (
          <Card>
            <Label tone="bear">Red flags ({r.red_flags.length})</Label>
            <ul className="space-y-3">
              {r.red_flags.map((f, i) => (
                <li key={i} className="flex gap-2.5">
                  <XCircle className="w-5 h-5 text-bz-miss shrink-0 mt-0.5" aria-hidden />
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap"><span className="font-medium text-[15px]">{f.title}</span>{f.severity && <Chip tone={SEV[f.severity] || "muted"}>{f.severity}</Chip>}</div>
                    {f.detail && <p className="text-[14px] text-bz-muted mt-0.5">{f.detail}</p>}
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        )}
        {r.green_flags?.length > 0 && (
          <Card>
            <Label tone="bull">Good signs ({r.green_flags.length})</Label>
            <ul className="space-y-2">
              {r.green_flags.map((g, i) => (
                <li key={i} className="flex gap-2.5 text-[15px]"><CheckCircle2 className="w-5 h-5 text-bz-accent shrink-0 mt-0.5" aria-hidden />{g}</li>
              ))}
            </ul>
          </Card>
        )}
      </div>

      {r.checks && <FourChecks checks={r.checks} verdict={r.verdict} user={user} />}
      {c?.security && <SafetyScan s={c.security} />}

      {(c || r.what_it_does) && (
        <div className={`grid gap-3 ${c && r.what_it_does && !r.checks ? "sm:grid-cols-2" : ""}`}>
          {c && (
            <Card>
              <Label>Coin facts</Label>
              <Fact k="Coin" v={[c.name, c.symbol && `(${c.symbol})`].filter(Boolean).join(" ")} />
              <Fact k="Rank by size" v={c.rank != null ? `#${c.rank}` : null} />
              <Fact k="Price" v={c.price_usd != null ? usd(c.price_usd) : null} />
              <Fact k="24h change" v={c.change_24h != null ? <Move v={c.change_24h} /> : null} />
              <Fact k="Market value" v={c.market_cap_usd != null ? usdShort(c.market_cap_usd) : null} />
              <Fact k="Traded in 24h" v={c.volume_24h_usd != null ? usdShort(c.volume_24h_usd) : null} />
              <Fact k="Age" v={c.age_days != null ? `${Number(c.age_days).toLocaleString("en-IN")} days` : null} />
              <Fact k="Chain" v={c.chain} />
              <Fact k="Contract" v={c.contract} />
            </Card>
          )}
          {r.what_it_does && !r.checks && (
            <Card>
              <Label>What it does</Label>
              <p className="text-[15px] leading-relaxed">{r.what_it_does}</p>
              {r.verdict && (
                <div className="mt-4 pt-3 border-t border-bz-line">
                  <Label className="mb-1.5">Today's verdict</Label>
                  <div className="flex items-center gap-2 flex-wrap">
                    <VerdictChip v={r.verdict.verdict} conf={r.verdict.confidence} />
                    {user && r.verdict.symbol && <Link to={`/app/coin/${r.verdict.symbol}`} className="text-sm font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Open coin page</Link>}
                  </div>
                  {r.verdict.summary && <p className="text-[14px] text-bz-muted mt-1.5">{r.verdict.summary}</p>}
                </div>
              )}
            </Card>
          )}
        </div>
      )}
      <UsageLine usage={r.usage} what="checks" />
      <Disclaimer text={r.disclaimer} />
    </div>
  );
}

// initialQuery: text sent from the top bar's quick check; it is checked once on arrival.
// `panel`: the box gives itself a card and the result cards sit below it (X-Ray page). Without it, the caller's card holds both.
export default function XrayBox({ panel = false, onDone, autoFocus = false, initialQuery = "" }) {
  const { user } = useAuth();
  const trialDays = useTrialDays();
  const qc = useQueryClient();
  const [query, setQuery] = useState(initialQuery);
  const [state, setState] = useState({ status: "idle" });
  const ran = useRef(false);

  const run = async (e, text) => {
    e?.preventDefault();
    const q = (text ?? query).trim();
    if (!q) return;
    setState({ status: "loading" });
    track("tool_opened", { tool: "xray", anon: !user });
    try {
      const { data } = await api.post("/xray", { query: q }, { _silentGate: true });
      setState({ status: "done", data: data || {} });
      if (user) qc.invalidateQueries({ queryKey: ["xray-history"] });
      onDone?.(data);
    } catch (err) {
      const st = err?.response?.status;
      const d = err?.response?.data?.detail;
      if (st === 402 || d?.code === "limit") setState({ status: "limit", detail: d || {} });
      else setState({ status: "error", msg: apiError(err) });
    }
  };

  useEffect(() => {
    if (initialQuery.trim() && !ran.current) { ran.current = true; run(null, initialQuery); }
  }, [initialQuery]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-3">
      <form onSubmit={run} className={panel ? "rounded-bzcard bg-bz-card p-5" : ""}>
        <label htmlFor="xray-input" className="block text-[15px] font-medium mb-2">Paste a coin name, contract address, link or WhatsApp tip</label>
        <textarea id="xray-input" data-testid="xray-input" value={query} onChange={(e) => setQuery(e.target.value)} rows={3} autoFocus={autoFocus}
          placeholder={"e.g. Pepe · 0x6982… · https://… · \"Double your USDT in 7 days, join our group\""}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && query.length < 80) { e.preventDefault(); run(); } }}
          className="w-full rounded-bzbtn border border-bz-line-strong bg-bz-card text-bz-ink px-3.5 py-3 text-[16px] placeholder:text-bz-muted outline-none focus:border-bz-ink resize-y min-h-[88px]" />
        <Button type="submit" className="w-full sm:w-auto mt-3" data-testid="xray-submit" loading={state.status === "loading"} disabled={!query.trim()}>
          <ScanSearch className="w-4 h-4" aria-hidden /> {state.status === "loading" ? "Checking" : "X-Ray it"}
        </Button>
        {panel && !query && state.status === "idle" && (
          <div className="mt-4 flex flex-wrap items-center gap-2" data-testid="xray-examples">
            <span className="text-[13px] text-bz-muted">Try one:</span>
            {EXAMPLES.map((x) => <button key={x} type="button" onClick={() => setQuery(x)} className="min-h-[36px] text-left rounded-full border border-bz-line px-3.5 py-1.5 text-[14px] hover:border-bz-line-strong break-all">{x}</button>)}
          </div>
        )}
      </form>
      {state.status === "error" && <p className="text-sm text-bz-miss" role="alert">{state.msg}</p>}
      {state.status === "limit" && (user ? (
        <LockCard feature="xray" kind="limit" planNeeded={state.detail.plan_needed} used={state.detail.used} limit={state.detail.limit} period={state.detail.period} msg={state.detail.msg} />
      ) : (
        <Card className="border-bz-gold" data-testid="xray-anon-limit">
          <p className="font-bzdisplay text-[18px] font-medium leading-tight">You've used today's free check.</p>
          <p className="text-[15px] text-bz-muted mt-1.5">{newAccountLine(trialDays)} It takes 30 seconds with your mobile number.</p>
          <LinkButton to="/login?next=/app/xray" className="w-full mt-4" data-testid="xray-signup">{signupLabel(trialDays)}</LinkButton>
        </Card>
      ))}
      {state.status === "done" && <XrayResult r={state.data} />}
    </div>
  );
}

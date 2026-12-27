// /app/coin/:symbol — verdict + history, Forecast (7 / 30 days, low–high band), Bull vs Bear Debate, watch star.
// Adapted from Bullzeye AssetScreen + tools.jsx.
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, apiError } from "@/lib/api";
import { useFeature } from "@/context/AuthContext";
import { track } from "@/lib/attribution";
import { ago, hdate, sdate, usd } from "@/lib/format";
import { AXIS_TICK, C, TOOLTIP } from "../components/chart";
import { Points } from "../components/VerdictCard";
import { Hero, HERO_COLORS } from "../components/Hero";
import { Button, Card, Chip, Disclaimer, ErrorCard, Label, Segmented, SkeletonCard, Spinner } from "../components/ui";
import { BackLink, CoinBadge, LockCard, Move, UsageLine, VERDICT_TEXT, WatchStar, useWatchlist } from "../components/common";

// Shared runner for metered tools: handles 402/403 inline.
function useTool() {
  const [s, setS] = useState({ status: "idle" });
  const run = async (fn) => {
    setS({ status: "loading" });
    try { setS({ status: "done", data: (await fn()) || {} }); }
    catch (e) {
      const st = e?.response?.status;
      const d = e?.response?.data?.detail;
      if ((st === 402 || st === 403) && d) setS({ status: "gate", detail: d });
      else setS({ status: "error", msg: apiError(e) });
    }
  };
  return [s, run];
}

function GateInline({ detail, feature }) {
  return <LockCard feature={detail.feature || feature} planNeeded={detail.plan_needed} kind={detail.code === "limit" ? "limit" : "locked"} used={detail.used} limit={detail.limit} msg={detail.msg} />;
}

function ForecastChart({ f }) {
  const rows = useMemo(() => {
    const out = [{ day: 0, price: f.last_price_usd, band: [f.last_price_usd, f.last_price_usd] }];
    (f.path || []).forEach((p) => out.push({ day: p.day, price: p.price_usd, band: [p.low_usd ?? p.price_usd, p.high_usd ?? p.price_usd] }));
    return out;
  }, [f]);
  if (rows.length < 2) return null;
  const up = Number(f.expected_price_usd ?? rows[rows.length - 1].price) >= Number(f.last_price_usd);
  const col = up ? C.accent : C.miss;
  return (
    <div className="h-56 -mx-2" role="img" aria-label="Forecast path with a low to high range">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
          <CartesianGrid stroke={C.line} vertical={false} />
          <XAxis dataKey="day" tick={AXIS_TICK} tickLine={false} axisLine={false} tickFormatter={(d) => (d === 0 ? "Today" : `Day ${d}`)} interval="preserveStartEnd" minTickGap={28} />
          <YAxis domain={["auto", "auto"]} tick={AXIS_TICK} tickLine={false} axisLine={false} width={64} tickFormatter={(v) => usd(v)} />
          <Tooltip {...TOOLTIP} labelFormatter={(d) => (d === 0 ? "Today" : `Day ${d}`)}
            formatter={(v, n) => (Array.isArray(v) ? [`${usd(v[0])} – ${usd(v[1])}`, "Range"] : [usd(v), "Expected"])} />
          {f.last_price_usd != null && <ReferenceLine y={f.last_price_usd} stroke={C.muted} strokeDasharray="4 4" />}
          <Area dataKey="band" stroke="none" fill={col} fillOpacity={0.14} isAnimationActive={false} />
          <Line dataKey="price" stroke={col} strokeWidth={2.5} dot={false} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

function Forecast({ symbol, verdict }) {
  const can = useFeature("forecast");
  const [h, setH] = useState(7);
  const [s, run] = useTool();
  const go = () => { track("tool_opened", { tool: "forecast", symbol, horizon: h }); run(async () => (await api.post("/verdicts/forecast", { symbol, horizon_days: h }, { _silentGate: true })).data); };
  const f = s.data;
  return (
    <Card>
      <Label>Price Forecast</Label>
      <p className="text-[15px] text-bz-muted">Where the price could go, with a low–high range. Prices in US dollars; crypto trades 24/7.</p>
      {!can ? <div className="mt-3"><LockCard feature="forecast" /></div> : (
        <>
          <Segmented className="mt-3" options={[{ value: 7, label: "7 days" }, { value: 30, label: "30 days" }]} value={h} onChange={setH} label="Horizon" testid="forecast-horizon" />
          <Button className="w-full mt-2.5" onClick={go} loading={s.status === "loading"} data-testid="forecast-run">Run forecast</Button>
        </>
      )}
      {s.status === "loading" && <Spinner label="Running the forecast model" />}
      {s.status === "error" && <p className="text-sm text-bz-miss mt-2" role="alert">{s.msg}</p>}
      {s.status === "gate" && <div className="mt-3"><GateInline detail={s.detail} feature="forecast" /></div>}
      {s.status === "done" && f && (
        <div className="mt-4 space-y-3 rise-in" data-testid="forecast-result">
          <div>
            <div className="text-[12px] text-bz-muted">Expected in {f.horizon_days || h} days</div>
            <div className="flex items-baseline gap-2 flex-wrap">
              <span className="text-[28px] font-medium tabular">{usd(f.expected_price_usd)}</span>
              <Move v={f.expected_move_pct} />
            </div>
            <div className="text-[14px] text-bz-muted">Range {usd(f.low_usd)} – {usd(f.high_usd)} · from {usd(f.last_price_usd)} now</div>
          </div>
          <ForecastChart f={f} />
          {(() => {
            // QA 10 Nov: "Bearish 58%" next to "+2.5% in 30 days" with no explanation confused beginners.
            const up = Number(f.expected_move_pct) > 0, down = Number(f.expected_move_pct) < 0;
            if (!verdict || !((verdict === "Bearish" && up) || (verdict === "Bullish" && down))) return null;
            return (
              <p className="text-[14px] rounded-bzbtn bg-bz-inset px-3 py-2.5" data-testid="forecast-vs-verdict">
                Why this differs from today's {verdict.toLowerCase()} verdict: the verdict reads the recent trend and momentum,
                while the forecast projects the coin's long-run drift and jumpiness. A small expected move inside a wide range
                like this one means neither points clearly either way.
              </p>
            );
          })()}
          <div className="flex flex-wrap items-center gap-2 text-[12px] text-bz-muted">
            {f.model && <Chip>{f.model === "kronos" ? "AI model" : "Statistical model"}</Chip>}
            {f.as_of && <span>As of {ago(f.as_of)}</span>}
          </div>
          <UsageLine usage={f.usage} what="forecasts" />
          <Disclaimer text={f.disclaimer} />
        </div>
      )}
    </Card>
  );
}

function Debate({ symbol }) {
  const can = useFeature("debate");
  const [s, run] = useTool();
  const go = () => { track("tool_opened", { tool: "debate", symbol }); run(async () => (await api.post("/verdicts/debate", { symbol }, { _silentGate: true })).data); };
  const d = s.data;
  const side = (title, tone, pts) => (
    <div className="rounded-bzbtn bg-bz-inset px-4 py-3">
      <div className={`text-[14px] font-medium ${tone}`}>{title}</div>
      {(pts || []).length ? (
        <ul className="mt-2 space-y-2.5">
          {pts.map((p, i) => (
            <li key={i}><p className="text-[15px] font-medium">{p.point || p}</p>{p.evidence && <p className="text-[13px] text-bz-muted mt-0.5">{p.evidence}</p>}</li>
          ))}
        </ul>
      ) : <p className="text-[14px] text-bz-muted mt-2">No points.</p>}
    </div>
  );
  return (
    <Card>
      <Label>Bull vs Bear Debate</Label>
      <p className="text-[15px] text-bz-muted">Two AI analysts argue for and against {symbol}. Then a chair weighs both and makes the call.</p>
      {!can ? <div className="mt-3"><LockCard feature="debate" /></div>
        : <Button className="w-full mt-3" variant={d ? "secondary" : "primary"} onClick={go} loading={s.status === "loading"} data-testid="debate-run">{d ? "Run a fresh debate" : "Start the debate"}</Button>}
      {s.status === "loading" && <Spinner label="The analysts are debating. This can take a minute" />}
      {s.status === "error" && <p className="text-sm text-bz-miss mt-2" role="alert">{s.msg}</p>}
      {s.status === "gate" && <div className="mt-3"><GateInline detail={s.detail} feature="debate" /></div>}
      {s.status === "done" && d && (
        <div className="mt-4 space-y-3 rise-in" data-testid="debate-result">
          {d.made_by === "rules" && <p className="text-[14px] text-bz-muted">The AI analysts weren't available, so this debate comes from our backup rules.</p>}
          <div className="grid gap-2 sm:grid-cols-2">
            {side("The bull case", "text-bz-accent", d.bull)}
            {side("The bear case", "text-bz-miss", d.bear)}
          </div>
          {d.chair && (
            <Card inset>
              <Label className="mb-1.5">The chair's call</Label>
              <div className="flex items-center gap-2 flex-wrap">
                <span className={`font-bzdisplay text-[24px] font-medium leading-none ${VERDICT_TEXT[d.chair.verdict] || ""}`}>{d.chair.verdict}</span>
                {d.chair.confidence != null && <span className="text-[14px] text-bz-muted">{d.chair.confidence}% confidence</span>}
              </div>
              {d.chair.call && <p className="text-[15px] mt-2">{d.chair.call}</p>}
            </Card>
          )}
          <UsageLine usage={d.usage} what="debates" />
          <Disclaimer text={d.disclaimer} />
        </div>
      )}
    </Card>
  );
}

const CALL = { Bullish: HERO_COLORS.good, Neutral: HERO_COLORS.warn, Bearish: HERO_COLORS.bad };

// The last 30 daily calls as bars, oldest first: colour is the call, height is how sure it was.
function History({ rows = [] }) {
  const all = (rows || []).slice(0, 30);
  if (all.length < 2) return null;
  const now = all[0].verdict;
  const other = all.findIndex((h) => h.verdict !== now);
  const run = other < 0 ? all.length : other;
  return (
    <div data-testid="verdict-history" className="lg:border-l lg:border-bz-hero-line lg:pl-10">
      <p className="text-[16px]">{now} for {run} {run === 1 ? "day" : "days"} in a row</p>
      <div className="mt-4 h-16 flex items-end gap-[3px]" aria-hidden>
        {all.slice().reverse().map((h) => <span key={h.date} title={`${sdate(h.date)}: ${h.verdict}`} className="flex-1 max-w-[14px] rounded-t-[3px]" style={{ height: `${Math.max(15, Math.min(100, Number(h.confidence) || 50))}%`, background: CALL[h.verdict] }} />)}
      </div>
      <p className="mt-2 text-[13px] text-bz-hero-muted">Last {all.length} calls. Taller means more sure.</p>
      <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-bz-hero-muted">
        {Object.keys(CALL).map((k) => <li key={k} className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-[3px]" style={{ background: CALL[k] }} aria-hidden />{k} <b className="font-medium text-bz-hero-ink tabular">{all.filter((h) => h.verdict === k).length}</b></li>)}
      </ul>
      <details className="mt-3">
        <summary className="cursor-pointer text-[14px] font-medium py-1.5">See every day</summary>
        <ul className="mt-1 divide-y divide-bz-hero-line max-h-[260px] overflow-y-auto pr-2" tabIndex={0} aria-label="Verdict history">
          {all.map((h) => <li key={h.date} className="flex items-center justify-between gap-3 py-2 text-[14px]"><span className="text-bz-hero-muted">{sdate(h.date)}</span><span><span style={{ color: CALL[h.verdict] }}>{h.verdict}</span>{h.confidence != null && <span className="text-bz-hero-muted">, {h.confidence}%</span>}</span></li>)}
        </ul>
      </details>
    </div>
  );
}

export default function CoinPage() {
  const { symbol: raw } = useParams();
  const symbol = String(raw || "").toUpperCase();
  const wl = useWatchlist();
  const details = useFeature("verdict_details");
  const q = useQuery({ queryKey: ["coin", symbol], queryFn: async () => (await api.get(`/verdicts/coin/${encodeURIComponent(symbol)}`)).data });
  const d = q.data || {};
  const v = d.verdict;
  const coin = d.coin || {};
  const name = coin.name || v?.name || symbol;
  const price = coin.price_usd ?? v?.price_usd;
  const change = coin.change_24h ?? v?.change_24h;
  return (
    <div className="space-y-5">
      <BackLink to="/app/verdicts">Verdicts</BackLink>
      <header className="flex items-start gap-3">
        <CoinBadge symbol={symbol} size={48} />
        <div className="min-w-0 flex-1">
          <h1 className="font-bzdisplay text-[28px] sm:text-[32px] font-medium leading-[1.05]">{name}</h1>
          {name !== symbol && <p className="text-[15px] font-medium text-bz-muted">{symbol}</p>}
          {(price != null || change != null) && <p className="text-[15px] mt-1"><span className="tabular font-medium">{usd(price)}</span> <Move v={change} className="text-[14px]" /></p>}
        </div>
        <WatchStar symbol={symbol} watched={v?.watched} wl={wl} />
      </header>

      {q.isLoading ? <SkeletonCard lines={4} /> : q.isError ? (
        q.error?.response?.status === 404
          ? <Card inset><p className="text-[15px]">We don't have a verdict for {symbol}. Verdicts cover the top coins by size. Try <Link to="/app/xray" className="font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Coin X-Ray</Link> to check any coin.</p></Card>
          : <ErrorCard error={q.error} onRetry={() => q.refetch()} what="this coin" />
      ) : (
        <>
          <Hero className="grid gap-x-12 gap-y-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" data-testid="coin-verdict">
            <div>
              <p className="text-[14px] text-bz-hero-muted">Today's verdict{v?.date ? `, ${hdate(v.date)}` : ""}</p>
              {v ? (
                <>
                  <p className="mt-1 flex items-baseline gap-3 flex-wrap">
                    <span className="text-[36px] lg:text-[44px] leading-tight font-medium" style={{ color: CALL[v.verdict] }}>{v.verdict}</span>
                    {v.confidence != null && <span className="text-[15px] text-bz-hero-muted">{v.confidence}% confidence</span>}
                  </p>
                  {v.changed_from && <p className="mt-1 text-[14px] text-bz-gold">Changed from {v.changed_from}</p>}
                  {v.summary && <p className="text-[16px] leading-relaxed mt-3 max-w-[52ch]">{v.summary}</p>}
                </>
              ) : <p className="text-[16px] mt-2">The first verdict for {symbol} arrives after the next morning run.</p>}
            </div>
            <History rows={d.history} />
          </Hero>
          {v && (details ? ((v.bull || []).length > 0 || (v.bear || []).length > 0) && <Card><Label className="mb-0">Why this call</Label><Points bull={v.bull} bear={v.bear} chair={v.chair} /></Card>
            : <Card inset><p className="text-[14px]">The reasons behind the call come with the <Link to="/app/plans?plan=lite&from=verdict_details" className="font-medium underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">₹2,000 plan</Link>.</p></Card>)}
          <div className="grid gap-4 lg:grid-cols-2 items-start">
            <Forecast symbol={symbol} verdict={v?.verdict} />
            <Debate symbol={symbol} />
          </div>
        </>
      )}
      <Disclaimer text={d.disclaimer} className="pt-4 border-t border-bz-line" />
    </div>
  );
}

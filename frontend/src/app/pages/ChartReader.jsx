// /app/chart — Chart Reader: upload a screenshot (multipart `file`) → trend, summary, levels, RSI, patterns, what to watch.
// Adapted from Bullzeye BullBear.jsx chart upload.
import { useEffect, useRef, useState } from "react";
import { Check, ImagePlus, TrendingDown, TrendingUp, MoveRight } from "lucide-react";
import { api, apiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { track } from "@/lib/attribution";
import { Button, Card, Disclaimer, Field, Input, Label, PageHeader, Spinner } from "../components/ui";
import { Gate, LockCard, UsageLine } from "../components/common";
import { Hero, HERO_COLORS } from "../components/Hero";

const TREND = {
  up: { label: "Uptrend", icon: TrendingUp, color: HERO_COLORS.good },
  down: { label: "Downtrend", icon: TrendingDown, color: HERO_COLORS.bad },
  sideways: { label: "Sideways", icon: MoveRight, color: HERO_COLORS.warn },
};
const MAX_MB = 5;          // same as the server (features/chart_vision.py MAX_BYTES)
const AUTO_RETRIES = 2;   // 503 "busy": the use was refunded, so retrying costs the member nothing
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const SHRINK_OVER = 1.5 * 1024 * 1024;   // phone photos of a screen run 3-12 MB: shrink before upload
const MAX_SIDE = 2000;                   // plenty for the reader to see candles and price labels

// A big photo becomes a JPEG at most 2000 px wide/tall, so it uploads fast on mobile data and stays under the
// server's 5 MB. Small screenshots go as they are. Any failure → the original file (the server still checks it).
async function shrink(f) {
  if (!f || f.size <= SHRINK_OVER || !/^image\/(png|jpeg|webp)$/.test(f.type)) return f;
  try {
    const bmp = await createImageBitmap(f);
    const k = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.88));
    return blob && blob.size < f.size ? new File([blob], f.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }) : f;
  } catch { return f; }
}

// Highest price first. Levels are text ("$95,000", "95k to 97k"), so they keep the reader's order unless all are numbers.
function highFirst(xs) {
  const n = (x) => (/^[$₹]?\s?[\d,]+(\.\d+)?$/.test(String(x).trim()) ? Number(String(x).replace(/[^\d.]/g, "")) : NaN);
  const list = xs || [];
  return list.every((x) => !Number.isNaN(n(x))) ? list.slice().sort((a, b) => n(b) - n(a)) : list;
}

// Ceilings above, floors below, the way they sit on the chart.
function Levels({ up = [], down = [] }) {
  const row = (x, i, label, cls) => (
    <li key={`${label}${i}`} className="flex items-center gap-4 py-2.5"><span className={`w-[74px] shrink-0 text-[13px] font-medium ${cls}`}>{label}</span><span className="text-[15px] tabular min-w-0 break-words">{x}</span></li>
  );
  if (!up?.length && !down?.length) return <p className="text-[14px] text-bz-muted">We couldn't read any clear price levels.</p>;
  return (
    <ul className="divide-y divide-bz-line">
      {highFirst(up).map((x, i) => row(x, i, "Ceiling", "text-bz-miss"))}
      {highFirst(down).map((x, i) => row(x, i, "Floor", "text-bz-accent"))}
    </ul>
  );
}

function ChartResult({ r }) {
  const t = TREND[r.trend] || TREND.sideways;
  const Icon = t.icon;
  return (
    <div className="space-y-4 rise-in" data-testid="chart-result">
      <Hero>
        <p className="flex items-center gap-2 text-[16px] font-medium" style={{ color: t.color }}><Icon className="w-5 h-5" strokeWidth={2} aria-hidden />{t.label}<span className="text-[14px] font-normal text-bz-hero-muted">{[r.symbol, r.timeframe].filter(Boolean).join(", ")}</span></p>
        <p className="text-[20px] sm:text-[24px] font-medium leading-snug mt-2 max-w-[48ch]">{r.summary || "Here's the read."}</p>
      </Hero>
      {(r.what_to_watch || []).length > 0 && (
        <Card><Label>What to watch next</Label><ul className="space-y-1.5 text-[15px] list-disc pl-5">{r.what_to_watch.map((w, i) => <li key={i}>{w}</li>)}</ul></Card>
      )}
      <div className="grid gap-4 md:grid-cols-2 items-start">
        <Card>
          <Label className="mb-1">Price levels</Label>
          <p className="text-[13px] text-bz-muted mb-2">A ceiling is where rises often stop (resistance). A floor is where falls often stop (support).</p>
          <Levels up={r.resistance} down={r.support} />
        </Card>
        {(r.rsi_read || (r.patterns || []).length > 0) && (
          <Card>
            {r.rsi_read && <><Label className="mb-1.5">RSI, how stretched the move is</Label><p className="text-[15px]">{r.rsi_read}</p></>}
            {(r.patterns || []).length > 0 && <div className={r.rsi_read ? "mt-5" : ""}><Label className="mb-1.5">Patterns</Label><ul className="space-y-1.5 text-[15px]">{r.patterns.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
          </Card>
        )}
      </div>
      <UsageLine usage={r.usage} what="chart reads" />
      <Disclaimer text={`Read from your image by AI; levels are approximate. ${r.disclaimer || ""}`} />
    </div>
  );
}

function Guide() {
  return (
    <Card data-testid="chart-guide">
      <Label>What you get back</Label>
      <ul className="space-y-2 text-[15px]">
        {["The trend: up, down or sideways", "The price levels where it often stops rising or falling", "Whether the move looks stretched", "What to watch next, in plain words"].map((x) => <li key={x} className="flex gap-2.5"><Check className="w-4 h-4 text-bz-accent shrink-0 mt-1" aria-hidden />{x}</li>)}
      </ul>
      <Label className="mt-6">For a clear read</Label>
      <ul className="space-y-1.5 text-[15px] list-disc pl-5">
        <li>Keep the price scale on the side of the chart in the picture.</li>
        <li>Show at least two or three months, not one day.</li>
        <li>Hide extra lines and drawings if you can.</li>
      </ul>
    </Card>
  );
}

export default function ChartReader() {
  const { refreshMe } = useAuth();
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [symbol, setSymbol] = useState("");
  const [state, setState] = useState({ status: "idle" });
  const [over, setOver] = useState(false);
  const busy = useRef(false);
  busy.current = state.status === "loading" || state.status === "waiting";

  useEffect(() => {
    if (!file) { setPreview(null); return undefined; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const pick = (f) => {
    if (busy.current) return;                    // a read is running on the picture already chosen
    setState({ status: "idle" });
    if (f && !/^image\/(png|jpeg|webp)$/.test(f.type)) { setFile(null); setState({ status: "error", msg: "That file isn't a PNG or JPG picture. Try a screenshot of the chart." }); return; }
    if (f && f.size > 25 * 1024 * 1024) { setFile(null); setState({ status: "error", msg: "That image is too big. Try a screenshot instead." }); return; }
    setFile(f || null);
  };

  // A screenshot can be pasted (Ctrl/Cmd + V) or dropped as well as chosen.
  const pickRef = useRef(pick);
  pickRef.current = pick;
  useEffect(() => {
    const paste = (e) => { const f = [...(e.clipboardData?.files || [])].find((x) => x.type.startsWith("image/")); if (f) { e.preventDefault(); pickRef.current(f); } };
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  }, []);
  const drop = (e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer?.files?.[0]; if (f) pick(f); };

  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);

  // Wait `secs` with a visible countdown; resolves false if the member left the page.
  const countdown = async (secs, attempt) => {
    for (let left = secs; left > 0; left -= 1) {
      if (!alive.current) return false;
      setState({ status: "waiting", left, attempt });
      await sleep(1000);
    }
    return alive.current;
  };

  const read = async () => {
    if (!file) return;
    track("tool_opened", { tool: "chart" });
    const fd = new FormData();
    const up = await shrink(file);
    if (up.size > MAX_MB * 1024 * 1024) { setState({ status: "error", msg: `That image is over ${MAX_MB} MB. Try a smaller screenshot.` }); return; }
    fd.append("file", up);
    if (symbol.trim()) fd.append("symbol", symbol.trim().toUpperCase());
    for (let attempt = 0; ; attempt += 1) {
      setState({ status: "loading" });
      try {
        const { data } = await api.post("/chart", fd, { headers: { "Content-Type": "multipart/form-data" }, _silentGate: true, timeout: 120000 });
        if (!alive.current) return;
        setState({ status: "done", data: data || {} });
        refreshMe();
        return;
      } catch (e) {
        if (!alive.current) return;
        const st = e?.response?.status;
        const d = e?.response?.data?.detail;
        // No answer at all (a Wi-Fi or mobile-data blip): try once more after a short pause.
        if (!e?.response && attempt === 0) { await sleep(2000); if (alive.current) continue; return; }
        if (st === 503 && d?.code === "unavailable" && attempt < AUTO_RETRIES) {
          const wait = Math.min(60, Math.max(5, Number(e?.response?.headers?.["retry-after"]) || d.retry_after || 15));
          if (await countdown(wait, attempt + 1)) continue;
          return;
        }
        if (d?.code === "not_chart") setState({ status: "error", msg: d.msg || "That doesn't look like a price chart. Upload a screenshot with candles or a price line." });
        else if ((st === 402 || st === 403) && d) setState({ status: "gate", detail: d });
        else setState({ status: "error", msg: apiError(e) });
        return;
      }
    }
  };

  const header = <PageHeader title="Chart Reader" sub="Take a screenshot of any crypto price chart from your exchange or app. We tell you the trend, the floors and ceilings, and what to watch." />;
  return (
    <Gate feature="chart" header={header}>
      <div className="space-y-5">
        {header}
        <div className="grid gap-4 lg:grid-cols-[360px_minmax(0,1fr)] items-start">
        <Card className="space-y-3">
          <label className={`block border-2 border-dashed rounded-bzcard p-6 text-center cursor-pointer hover:bg-bz-inset focus-within:border-bz-ink ${over ? "border-bz-gold bg-bz-gold-tint" : "border-bz-line-strong"}`} data-testid="chart-drop"
            onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
            <ImagePlus className="w-8 h-8 mx-auto text-bz-gold" strokeWidth={1.6} aria-hidden />
            <span className="block text-[15px] font-medium mt-2 break-words">{file ? file.name : "Choose a chart screenshot"}</span>
            <span className="block text-[13px] text-bz-muted mt-1">{file ? "Tap to choose a different one" : "Tap to choose, drop a picture here, or paste it. PNG or JPG."}</span>
            <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" data-testid="chart-file" onChange={(e) => pick(e.target.files?.[0])} />
          </label>
          {preview && <img src={preview} alt="Your chart" className="max-h-72 mx-auto rounded-bzbtn border border-bz-line" />}
          <Field label="Which coin? (optional)"><Input value={symbol} onChange={(e) => setSymbol(e.target.value)} placeholder="e.g. BTC" maxLength={15} data-testid="chart-symbol" /></Field>
          <Button className="w-full" disabled={!file || state.status === "waiting"} loading={state.status === "loading"} onClick={read} data-testid="chart-submit">Read my chart</Button>
          <p className="text-[12px] text-bz-muted">The image is read and not kept.</p>
        </Card>
        <div className="min-w-0 space-y-4">
        {state.status === "idle" && <Guide />}
        {state.status === "loading" && <Card><Spinner label="Reading your chart. This takes up to 30 seconds" /></Card>}
        {state.status === "waiting" && (
          <Card inset data-testid="chart-waiting">
            <p className="text-[15px]" role="status">Lots of people are reading charts right now. Trying again in {state.left}s…</p>
            <p className="text-[12px] text-bz-muted mt-1">This doesn't use up a chart read. Attempt {state.attempt + 1} of {AUTO_RETRIES + 1}.</p>
          </Card>
        )}
        {state.status === "error" && <Card inset><p className="text-[15px] text-bz-miss" role="alert">{state.msg}</p></Card>}
        {state.status === "gate" && <LockCard feature="chart" planNeeded={state.detail.plan_needed} kind={state.detail.code === "limit" ? "limit" : "locked"} used={state.detail.used} limit={state.detail.limit} msg={state.detail.msg} />}
        {state.status === "done" && <ChartResult r={state.data} />}
        </div>
        </div>
      </div>
    </Gate>
  );
}

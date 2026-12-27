// /app/news: News Decoder. The top story on the indigo panel with the last day's good / bad count, the "Real or hype?"
// checker beside it, then every story by day with what happened on the left and what it means for you on the right.
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, ExternalLink, Minus, Newspaper, Star } from "lucide-react";
import { useFeature } from "@/context/AuthContext";
import { api, apiError } from "@/lib/api";
import { ago, istToday } from "@/lib/format";
import { Button, Card, Chip, Empty, Label, Loadable, PageHeader, Segmented } from "../components/ui";
import { Gate } from "../components/common";

const SENT = {
  positive: { label: "Good news", icon: ArrowUpRight, cls: "bg-bz-accent-tint text-bz-accent", bar: "#7ee5c6" },
  neutral: { label: "Neutral", icon: Minus, cls: "bg-bz-inset text-bz-muted", bar: "var(--bz-hero-muted)" },
  negative: { label: "Bad news", icon: ArrowDownRight, cls: "bg-bz-miss-tint text-bz-miss", bar: "#ff9dae" },
};
const CHECK = {
  real: { label: "Looks real", tone: "bull", cls: "border-bz-accent" },
  hype: { label: "Looks like hype", tone: "bear", cls: "border-bz-miss" },
  unclear: { label: "Unclear", tone: "gold", cls: "border-bz-gold" },
};
const EXAMPLES = ["Government to ban Bitcoin from next month", "This coin will do 100x, last chance to buy the presale"];
const PAGE = 12;
const linkCls = "font-medium underline decoration-bz-gold decoration-2 underline-offset-4";

const istDate = (iso) => new Date(iso).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
function dayName(date) {
  const diff = Math.round((new Date(`${istToday()}T00:00:00Z`) - new Date(`${date}T00:00:00Z`)) / 86400000);
  if (diff <= 0) return "Today";
  if (diff === 1) return "Yesterday";
  return new Date(`${date}T00:00:00Z`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
}

function Checker() {
  const [text, setText] = useState("");
  const [s, setS] = useState({ status: "idle" });
  const go = async (e) => {
    e.preventDefault();
    if (!text.trim()) return;
    setS({ status: "loading" });
    try { setS({ status: "done", data: (await api.post("/news/check", { text: text.trim() })).data || {} }); }
    catch (e2) { setS({ status: "error", msg: apiError(e2) }); }
  };
  const again = () => { setText(""); setS({ status: "idle" }); };
  const r = s.data;
  const c = r && (CHECK[r.verdict] || CHECK.unclear);
  return (
    <Card className="lg:h-full">
      <Label className="mb-1">Real or hype?</Label>
      <p className="text-[14px] text-bz-muted mb-3">Got a forward on WhatsApp? Check it before you believe it.</p>
      {s.status === "done" ? (
        <div data-testid="news-check-result" role="status">
          <p className="text-[14px] text-bz-muted line-clamp-2 break-words">You checked: {text}</p>
          <div className={`mt-3 rounded-bzbtn border ${c.cls} p-4`}>
            <Chip tone={c.tone}>{c.label}</Chip>
            {r.summary && <p className="text-[15px] mt-2">{r.summary}</p>}
            {(r.reasons || []).length > 0 && <ul className="mt-2 space-y-1 text-[14px] list-disc pl-5">{r.reasons.map((x, i) => <li key={i}>{x}</li>)}</ul>}
          </div>
          <Button variant="secondary" className="w-full mt-3" onClick={again}>Check another</Button>
        </div>
      ) : (
        <form onSubmit={go}>
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} maxLength={4000} data-testid="news-check-input" aria-label="News link or message to check"
            placeholder="Paste a news link or a forwarded message"
            className="w-full rounded-bzbtn border border-bz-line-strong bg-bz-card px-3.5 py-3 text-[16px] placeholder:text-bz-muted outline-none focus:border-bz-ink resize-y min-h-[96px]" />
          <Button type="submit" className="w-full mt-2.5" loading={s.status === "loading"} disabled={!text.trim()} data-testid="news-check-submit">Check it</Button>
          {!text && (
            <div className="mt-4">
              <p className="text-[13px] text-bz-muted">Or try one of these</p>
              {EXAMPLES.map((x) => (
                <button key={x} type="button" onClick={() => setText(x)} className="block w-full text-left text-[14px] py-2 border-b border-bz-line last:border-0 hover:text-bz-muted">{x}</button>
              ))}
            </div>
          )}
          {s.status === "error" && <p className="text-sm text-bz-miss mt-2" role="alert">{s.msg}</p>}
        </form>
      )}
    </Card>
  );
}

// How the last 24 hours lean. A count of stories, not a forecast.
function DayCount({ items }) {
  const recent = items.filter((n) => n.sentiment && Date.now() - new Date(n.published_at) < 86400000);
  if (recent.length < 3) return null;
  const rows = ["positive", "neutral", "negative"].map((k) => ({ k, ...SENT[k], n: recent.filter((x) => x.sentiment === k).length }));
  return (
    <div className="mt-auto pt-6" data-testid="news-day-count">
      <div className="flex items-baseline justify-between gap-3 text-[14px]">
        <span>The last 24 hours</span><span className="text-bz-hero-muted tabular">{recent.length} stories</span>
      </div>
      <div className="mt-2.5 h-2.5 flex gap-[3px]" aria-hidden>
        {rows.filter((r) => r.n).map((r) => <div key={r.k} className="h-full rounded-full" style={{ flexGrow: r.n, background: r.bar }} />)}
      </div>
      <ul className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-bz-hero-muted">
        {rows.map((r) => <li key={r.k} className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-[3px]" style={{ background: r.bar }} aria-hidden />{r.label} <b className="font-medium text-bz-hero-ink tabular">{r.n}</b></li>)}
      </ul>
    </div>
  );
}

function TopStory({ n, items }) {
  const s = SENT[n.sentiment] || SENT.neutral;
  return (
    <section className="h-full rounded-bzhero bg-bz-hero text-bz-hero-ink p-5 lg:p-7 flex flex-col" aria-label="Top story" data-testid="news-top">
      <p className="text-[14px] text-bz-hero-muted">
        {n.yours ? `Top story on your coins, ${n.coins.join(", ")}` : "Top story"}
      </p>
      <h2 className="text-[22px] lg:text-[28px] font-medium leading-[1.2] mt-2 max-w-[30ch] break-words">{n.title}</h2>
      <p className="mt-3 text-[13px] text-bz-hero-muted"><span style={{ color: s.bar }}>{s.label}</span>, {n.source}, {ago(n.published_at)}</p>
      <div className="mt-5 grid gap-5 sm:grid-cols-2 sm:gap-7">
        <div><h3 className="text-[14px] text-bz-hero-muted">What happened</h3><p className="text-[15px] leading-relaxed mt-1">{n.summary}</p></div>
        {n.what_it_means && <div><h3 className="text-[14px] text-bz-gold">What it means for you</h3><p className="text-[15px] leading-relaxed mt-1">{n.what_it_means}</p></div>}
      </div>
      {n.url && <a href={n.url} target="_blank" rel="noopener noreferrer" className={`mt-4 self-start inline-flex items-center gap-1.5 min-h-[40px] text-[14px] ${linkCls}`}>Read the full story <ExternalLink className="w-3.5 h-3.5" aria-hidden /></a>}
      <DayCount items={items} />
    </section>
  );
}

function Story({ n }) {
  const s = SENT[n.sentiment];            // none yet when the story is still waiting for its summary
  const Icon = s ? s.icon : Newspaper;
  const words = String(n.title || "").trim().split(/\s+/);
  const last = words.pop();                // kept on one line with the link icon
  const head = words.join(" ");
  return (
    <li className="py-5 first:pt-1 last:pb-1 flex gap-3.5" data-testid={`news-${n.id}`}>
      <span className={`w-9 h-9 rounded-full grid place-items-center shrink-0 ${s ? s.cls : "bg-bz-inset text-bz-muted"}`} title={s?.label}>
        <Icon className="w-[18px] h-[18px]" strokeWidth={1.9} aria-hidden /><span className="sr-only">{s ? s.label : "Not decoded yet"}</span>
      </span>
      <div className="min-w-0 flex-1 grid gap-x-8 gap-y-3 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <div className="min-w-0">
          <h3 className="text-[16px] font-medium leading-snug break-words">
            {n.url ? <a href={n.url} target="_blank" rel="noopener noreferrer" className="hover:underline decoration-bz-gold decoration-2 underline-offset-4">{head} <span className="whitespace-nowrap">{last}<ExternalLink className="inline w-3.5 h-3.5 ml-1.5 -mt-0.5 text-bz-muted" aria-label="Opens the full story" /></span></a> : n.title}
          </h3>
          <div className="mt-1.5 flex items-center gap-x-2 gap-y-1 flex-wrap text-[13px] text-bz-muted">
            <span>{[n.source, n.published_at && ago(n.published_at)].filter(Boolean).join(", ")}</span>
            {(n.coins || []).map((c) => <Chip key={c} tone={n.yours ? "gold" : "muted"}>{c}</Chip>)}
          </div>
          <p className={`mt-2 leading-relaxed ${n.summary ? "text-[15px]" : "text-[14px] text-bz-muted"}`}>{n.summary || "Our plain-words summary isn't ready yet."}</p>
        </div>
        {n.what_it_means && (
          <div className="min-w-0 rounded-bzbtn bg-bz-inset px-4 py-3 self-start">
            <h4 className="text-[13px] font-medium text-bz-gold-deep">What it means for you</h4>
            <p className="text-[14px] leading-relaxed mt-1">{n.what_it_means}</p>
          </div>
        )}
      </div>
    </li>
  );
}

function Feed({ items, coins }) {
  const [tab, setTab] = useState(null);           // null = the default below, until the member picks one
  const [count, setCount] = useState(PAGE);
  const mine = items.filter((n) => n.yours);
  const cur = tab || (mine.length >= 3 ? "mine" : "all");
  const lists = { mine, all: items, good: items.filter((n) => n.sentiment === "positive"), bad: items.filter((n) => n.sentiment === "negative") };
  const shown = lists[cur].slice(0, count);
  const days = [];
  shown.forEach((n) => {
    const d = istDate(n.published_at);
    if (days[days.length - 1]?.d !== d) days.push({ d, rows: [] });
    days[days.length - 1].rows.push(n);
  });
  return (
    <section className="space-y-4" aria-label="All stories">
      <div className="flex items-center justify-between gap-x-5 gap-y-3 flex-wrap">
        <Segmented value={cur} onChange={(v) => { setTab(v); setCount(PAGE); }} label="Show" testid="news-filter" className="w-full sm:w-auto sm:min-w-[440px]"
          options={[{ value: "mine", label: "Your coins" }, { value: "all", label: "All" }, { value: "good", label: "Good" }, { value: "bad", label: "Bad" }]} />
        <p className="text-[13px] text-bz-muted">{lists[cur].length} {lists[cur].length === 1 ? "story" : "stories"}{cur === "mine" && coins.length ? ` about ${coins.length <= 5 ? coins.join(", ") : `${coins.slice(0, 4).join(", ")} and ${coins.length - 4} more`}` : ""}</p>
      </div>
      {!shown.length ? (
        cur === "mine" ? (
          <Empty icon={Star} title={coins.length ? "No news on your coins right now" : "You don't follow any coins yet"}
            sub={coins.length ? "New stories come in every two hours." : "Star a coin in Crypto Verdicts, or make a plan, and its news shows up here."}
            action={coins.length ? <Button variant="secondary" onClick={() => setTab("all")}>Show all news</Button> : <Link to="/app/verdicts" className={linkCls}>Open Crypto Verdicts</Link>} />
        ) : <Empty icon={Newspaper} title={cur === "good" ? "No good news right now" : cur === "bad" ? "No bad news right now" : "No more stories yet"} sub="New stories come in every two hours." />
      ) : days.map((g) => (
        <Card key={g.d}>
          <h2 className="text-[15px] font-medium pb-3 border-b border-bz-line mb-4">{dayName(g.d)}</h2>
          <ul className="divide-y divide-bz-line">{g.rows.map((n) => <Story key={n.id || n.title} n={n} />)}</ul>
        </Card>
      ))}
      {lists[cur].length > count && <Button variant="secondary" className="w-full sm:w-auto" onClick={() => setCount((c) => c + PAGE)} data-testid="news-more">Show more stories</Button>}
    </section>
  );
}

// The newest decoded story on a coin they follow from the last two days, else the newest decoded story.
function pickTop(items) {
  const ready = items.filter((n) => n.summary);
  return ready.find((n) => n.yours && Date.now() - new Date(n.published_at) < 2 * 86400000) || ready[0] || null;
}

export default function News() {
  const can = useFeature("news");
  const q = useQuery({ queryKey: ["news"], queryFn: async () => (await api.get("/news")).data, enabled: can });
  const header = <PageHeader title="News Decoder" sub="Crypto news in plain words, and what it means for you." />;
  const items = (q.data?.items || []).slice().sort((a, b) => String(b.published_at || "").localeCompare(String(a.published_at || "")));
  const top = pickTop(items);
  return (
    <Gate feature="news" header={header}>
      <div className="space-y-5">
        {header}
        <div className={`grid gap-4 items-stretch ${top || q.isLoading ? "lg:grid-cols-[minmax(0,1fr)_340px]" : "sm:max-w-[520px]"}`}>
          {q.isLoading ? <div className="skeleton rounded-bzhero min-h-[300px]" aria-hidden /> : top && <TopStory n={top} items={items} />}
          <Checker />
        </div>
        <Loadable q={q} what="the news" lines={6}>
          {() => (items.length ? <Feed items={items.filter((n) => n !== top)} coins={q.data?.your_coins || []} />
            : <Empty icon={Newspaper} title="No news yet" sub="We read the main crypto news sites every two hours." />)}
        </Loadable>
      </div>
    </Gate>
  );
}

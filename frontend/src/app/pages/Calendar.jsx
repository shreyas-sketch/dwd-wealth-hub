// /app/calendar: Events Calendar. The next event that matters to the member leads, with a 60-day line under it;
// then every event by month, each with why it can move prices.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bitcoin, CalendarDays, Landmark, ListPlus, LockOpen, TrendingUp, Wrench } from "lucide-react";
import { useFeature } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { daysUntil, istToday } from "@/lib/format";
import { Button, Card, Chip, Empty, Loadable, PageHeader, Segmented } from "../components/ui";
import { Gate } from "../components/common";
import { Hero } from "../components/Hero";

const KIND = {
  unlock: { label: "Token unlock", icon: LockOpen, why: "Coins that were locked can now be sold. More sellers can push the price down." },
  listing: { label: "Listing", icon: ListPlus, why: "A coin starts trading on an exchange. The first days often swing hard both ways." },
  upgrade: { label: "Upgrade", icon: Wrench, why: "The network's software changes. You don't need to do anything with your coins." },
  halving: { label: "Halving", icon: Bitcoin, why: "Fewer new coins are made after this day." },
  macro: { label: "Economy", icon: Landmark, why: "Big economy news moves shares and crypto together." },
  etf: { label: "ETF", icon: TrendingUp, why: "A yes or no changes how easily large investors can buy the coin." },
};
const IMPACT = { high: { label: "High impact", tone: "bear" }, medium: { label: "Medium impact", tone: "gold" }, low: { label: "Low impact", tone: "muted" } };
const WINDOW_DAYS = 60;

const day = (e) => String(e.date).slice(0, 10);
const fmt = (iso, o) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-IN", { timeZone: "UTC", ...o });
const left = (iso) => Math.round((new Date(`${iso}T00:00:00Z`) - new Date(`${istToday()}T00:00:00Z`)) / 86400000);
const away = (iso) => { const n = left(iso); return n <= 0 ? "Today" : n === 1 ? "Tomorrow" : `In ${n} days`; };
const longDay = (iso) => fmt(iso, { weekday: "long", day: "numeric", month: "long", ...(iso.slice(0, 4) !== istToday().slice(0, 4) ? { year: "numeric" } : {}) });

// Every event in the window on one line, placed by its date. The list below carries the same facts as text.
function Line({ items }) {
  const marks = [0, 15, 30, 45, 60].map((n) => { const d = new Date(`${istToday()}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return { n, iso: d.toISOString().slice(0, 10) }; });
  return (
    <div className="mt-7" aria-hidden data-testid="cal-line">
      <div className="relative h-7 mx-2 border-b border-bz-hero-line">
        {items.map((e) => (
          <span key={e.id || e.title} className="absolute bottom-0 -translate-x-1/2 w-2 rounded-t-full"
            style={{ left: `${(left(day(e)) / WINDOW_DAYS) * 100}%`, height: e.impact === "high" ? 26 : e.impact === "low" ? 9 : 17, background: e.yours ? "var(--bz-gold)" : "var(--bz-hero-muted)" }} />
        ))}
      </div>
      <div className="relative h-5 mt-1.5 mx-2 text-[12px] text-bz-hero-muted">
        {marks.map((m, i) => <span key={m.n} className={`absolute whitespace-nowrap ${i === 0 ? "" : i === marks.length - 1 ? "-translate-x-full" : "-translate-x-1/2"}`} style={{ left: `${(m.n / WINDOW_DAYS) * 100}%` }}>{i === 0 ? "Today" : fmt(m.iso, { day: "numeric", month: "short" })}</span>)}
      </div>
      <p className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-bz-hero-muted">
        <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-[3px] bg-bz-gold" />Your coins</span>
        <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-[3px]" style={{ background: "var(--bz-hero-muted)" }} />Others</span>
        <span>Taller means a bigger impact</span>
      </p>
    </div>
  );
}

function Next({ soon }) {
  const e = soon.find((x) => x.yours) || soon.find((x) => x.impact === "high") || soon[0];
  const k = KIND[e.kind] || {};
  return (
    <Hero data-testid="cal-next">
      <p className="text-[14px] text-bz-hero-muted">{e.yours ? "Next for your coins" : "Coming up"}</p>
      <div className="mt-1 grid gap-x-10 gap-y-3 md:grid-cols-[auto_minmax(0,1fr)] md:items-start">
        <p className="text-[36px] lg:text-[44px] font-medium leading-tight tabular whitespace-nowrap">{away(day(e))}</p>
        <div className="md:pt-2">
          <h2 className="text-[20px] font-medium leading-snug">{e.title}</h2>
          <p className="mt-1 text-[14px] text-bz-hero-muted">{[longDay(day(e)), IMPACT[e.impact]?.label.toLowerCase(), (e.coins || []).join(", ")].filter(Boolean).join(", ")}</p>
          <p className="mt-3 text-[15px] max-w-[62ch]">{e.note || k.why}</p>
        </div>
      </div>
      <Line items={soon} />
    </Hero>
  );
}

function Event({ e }) {
  const k = KIND[e.kind] || { label: e.kind, icon: CalendarDays };
  const Icon = k.icon;
  const im = IMPACT[e.impact];
  return (
    <li className="py-4 first:pt-1 last:pb-1 flex gap-4" data-testid={`cal-${day(e)}`}>
      <div className={`w-[60px] shrink-0 self-start rounded-bzbtn py-2 text-center ${e.yours ? "bg-bz-gold-tint" : "bg-bz-inset"}`}>
        <span className="block text-[20px] font-medium leading-none tabular">{fmt(day(e), { day: "numeric" })}</span>
        <span className="block text-[12px] text-bz-muted mt-1">{fmt(day(e), { weekday: "short" })}</span>
      </div>
      <div className="min-w-0 flex-1 grid gap-x-8 gap-y-2 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="min-w-0">
          <h3 className="text-[16px] font-medium leading-snug">{e.title}</h3>
          <p className="mt-1 flex items-center gap-1.5 text-[13px] text-bz-muted"><Icon className="w-4 h-4 shrink-0" strokeWidth={1.75} aria-hidden />{k.label}, {away(day(e)).toLowerCase()}</p>
          <div className="flex flex-wrap gap-1.5 mt-2">
            {e.yours && <Chip tone="solid">Your coin</Chip>}
            {im && <Chip tone={im.tone}>{im.label}</Chip>}
            {(e.coins || []).map((c) => <Chip key={c}>{c}</Chip>)}
          </div>
        </div>
        <div className="min-w-0 text-[14px] leading-relaxed">
          {e.note && <p>{e.note}</p>}
          {k.why && <p className="text-bz-muted">{k.why}</p>}
        </div>
      </div>
    </li>
  );
}

function List({ items, testid }) {
  const months = [];
  items.forEach((e) => {
    const m = day(e).slice(0, 7);
    if (months[months.length - 1]?.m !== m) months.push({ m, evs: [] });
    months[months.length - 1].evs.push(e);
  });
  return (
    <div className="space-y-4" data-testid={testid}>
      {months.map((g) => (
        <Card key={g.m}>
          <h2 className="text-[15px] font-medium pb-3 border-b border-bz-line mb-4">{fmt(`${g.m}-01`, { month: "long", year: "numeric" })}</h2>
          <ul className="divide-y divide-bz-line">{g.evs.map((e) => <Event key={e.id || e.title} e={e} />)}</ul>
        </Card>
      ))}
    </div>
  );
}

function Body({ d }) {
  const [show, setShow] = useState("all");
  const items = (d.items || []).slice().sort((a, b) => day(a).localeCompare(day(b)));
  const soon = items.filter((e) => daysUntil(day(e)) <= WINDOW_DAYS);
  const later = items.filter((e) => daysUntil(day(e)) > WINDOW_DAYS);   // e.g. the next halving
  const keep = (e) => show === "all" || (show === "mine" ? e.yours : e.impact === "high");
  const rows = soon.filter(keep);
  const far = later.filter(keep);
  return (
    <>
      {soon.length > 0 && <Next soon={soon} />}
      {items.length > 0 && (
        <Segmented value={show} onChange={setShow} label="Which events" testid="cal-filter" className="sm:max-w-[420px]"
          options={[{ value: "all", label: "All" }, { value: "mine", label: "Your coins" }, { value: "high", label: "High impact" }]} />
      )}
      {!rows.length && (
        <Empty icon={CalendarDays} title={!soon.length ? `No events in the next ${WINDOW_DAYS} days` : show === "mine" ? "Nothing on your coins in the next 60 days" : "No high-impact events in the next 60 days"}
          sub={show === "mine" ? "Star coins in Crypto Verdicts and their events are marked here." : "New events are added as they're announced."}
          action={show !== "all" && soon.length ? <Button variant="secondary" onClick={() => setShow("all")}>Show all events</Button> : null} />
      )}
      {rows.length > 0 && <List items={rows} />}
      {far.length > 0 && <div className="space-y-3"><h2 className="text-[18px] font-medium pt-2">Further ahead</h2><List items={far} testid="cal-later" /></div>}
    </>
  );
}

export default function Calendar() {
  const can = useFeature("calendar");
  const q = useQuery({ queryKey: ["calendar"], queryFn: async () => (await api.get("/calendar", { params: { days: WINDOW_DAYS } })).data, enabled: can });
  const header = <PageHeader title="Events Calendar" sub="Dates in the next 60 days that can move crypto prices, and why each one matters." />;
  return (
    <Gate feature="calendar" header={header}>
      <div className="space-y-5">
        {header}
        <Loadable q={q} what="the calendar" lines={6}>{(d) => <Body d={d} />}</Loadable>
      </div>
    </Gate>
  );
}

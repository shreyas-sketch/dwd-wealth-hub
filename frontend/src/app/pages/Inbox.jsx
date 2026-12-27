// /app/inbox: alerts by day, newest first. Opening one marks it read; "Unread" and "Mark all read" clear the rest.
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bell, CalendarDays, ChevronRight, Gift, Layers, Radar, Repeat, Scale } from "lucide-react";
import { api, apiError } from "@/lib/api";
import { ago, istToday } from "@/lib/format";
import { Button, Card, Empty, Loadable, PageHeader, Segmented } from "../components/ui";

// Keys are the `kind` the server writes with each alert.
const KIND = {
  verdict_changed: { icon: Scale, label: "Verdict" }, crash: { icon: AlertTriangle, label: "Market drop", cls: "bg-bz-miss-tint text-bz-miss" },
  autopilot: { icon: Repeat, label: "Autopilot" }, basket_change: { icon: Layers, label: "Basket" }, radar: { icon: Radar, label: "Coin Radar" },
  event: { icon: CalendarDays, label: "Event" }, airdrop: { icon: Gift, label: "Airdrop" },
};
const isInternal = (link) => link && link.startsWith("/") && !link.startsWith("//");
const istDate = (iso) => new Date(iso).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });

function dayName(d) {
  const diff = Math.round((new Date(`${istToday()}T00:00:00Z`) - new Date(`${d}T00:00:00Z`)) / 86400000);
  if (diff <= 0) return "Today";
  if (diff === 1) return "Yesterday";
  return new Date(`${d}T00:00:00Z`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
}

function Alert({ i, onRead }) {
  const k = KIND[i.kind] || { icon: Bell, label: "Alert" };
  const Icon = k.icon;
  const cls = "w-full text-left flex gap-3.5 py-4 -mx-3 px-3 !w-[calc(100%+1.5rem)] rounded-bzbtn hover:bg-bz-inset";
  const inner = (
    <>
      <span className={`w-10 h-10 rounded-full grid place-items-center shrink-0 ${k.cls || (i.read ? "bg-bz-inset text-bz-muted" : "bg-bz-gold-tint text-bz-gold-deep")}`}><Icon className="w-[18px] h-[18px]" strokeWidth={1.75} aria-hidden /></span>
      <span className="min-w-0 flex-1">
        <span className={`block text-[16px] font-medium ${i.read ? "text-bz-muted" : ""}`}>{i.title}{!i.read && <><span className="inline-block w-2 h-2 rounded-full bg-bz-gold ml-2 align-middle" aria-hidden /><span className="sr-only"> (unread)</span></>}</span>
        {i.body && <span className="block text-[14px] text-bz-muted mt-0.5 leading-relaxed">{i.body}</span>}
        <span className="block text-[13px] text-bz-muted mt-1">{k.label}, {ago(i.at)}</span>
      </span>
      {i.link && <ChevronRight className="w-5 h-5 text-bz-muted shrink-0 self-center" aria-hidden />}
    </>
  );
  const read = () => { if (!i.read) onRead(i.id); };
  if (isInternal(i.link)) return <Link to={i.link} className={cls} onClick={read}>{inner}</Link>;
  if (i.link) return <a href={i.link} target="_blank" rel="noopener noreferrer" className={cls} onClick={read}>{inner}</a>;
  return <button type="button" className={cls} onClick={read}>{inner}</button>;
}

export default function Inbox() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["inbox"], queryFn: async () => (await api.get("/inbox")).data });
  const [show, setShow] = useState("all");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const patch = (hit, unread) => qc.setQueryData(["inbox"], (d) => d && ({ ...d, unread: unread(d), items: (d.items || []).map((i) => (hit(i) ? { ...i, read: true } : i)) }));
  const readAll = async () => {
    setErr(""); setBusy(true);
    try { await api.post("/inbox/read-all"); patch(() => true, () => 0); }
    catch (e) { setErr(apiError(e)); } finally { setBusy(false); }
  };
  const readOne = (id) => {
    patch((i) => i.id === id, (d) => Math.max(0, (d.unread || 0) - 1));
    api.post("/inbox/read", { id }, { _silentGate: true }).catch(() => qc.invalidateQueries({ queryKey: ["inbox"] }));
  };
  const unread = q.data?.unread || 0;
  return (
    <div className="space-y-5">
      <PageHeader title="Inbox" sub="Verdict changes, autopilot buys, market drops, basket changes and more."
        right={unread > 0 ? <Button variant="small" onClick={readAll} loading={busy} data-testid="inbox-read-all">Mark all read</Button> : null} />
      {err && <p className="text-sm text-bz-miss" role="alert">{err}</p>}
      <Loadable q={q} what="your inbox" lines={5}>
        {(d) => {
          const all = d.items || [];
          if (!all.length) return <Empty icon={Bell} title="No alerts yet" sub="Star a coin in Crypto Verdicts and you'll hear here when its call changes. Autopilot buys and market drops show up too." action={<Link to="/app/verdicts" className="font-medium underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Open Crypto Verdicts</Link>} />;
          const items = show === "all" ? all : all.filter((i) => !i.read);
          const days = [];
          items.forEach((i) => { const x = istDate(i.at); if (days[days.length - 1]?.x !== x) days.push({ x, rows: [] }); days[days.length - 1].rows.push(i); });
          return (
            <div className="space-y-4" data-testid="inbox-list">
              <Segmented value={show} onChange={setShow} label="Which alerts" testid="inbox-filter" className="max-w-[300px]"
                options={[{ value: "all", label: "All" }, { value: "unread", label: unread ? `Unread (${unread})` : "Unread" }]} />
              {!items.length && <Empty icon={Bell} title="You're all caught up" sub="New alerts show up here." />}
              {days.map((g) => (
                <Card key={g.x} className="!pb-2">
                  <h2 className="text-[15px] font-medium pb-3 border-b border-bz-line">{dayName(g.x)}</h2>
                  <ul className="divide-y divide-bz-line">{g.rows.map((i) => <li key={i.id}><Alert i={i} onRead={readOne} /></li>)}</ul>
                </Card>
              ))}
            </div>
          );
        }}
      </Loadable>
    </div>
  );
}

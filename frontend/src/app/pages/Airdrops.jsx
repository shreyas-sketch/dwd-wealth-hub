// /app/airdrops — live airdrops with a step checklist (tick → POST), X-Ray chip, deadline, reward, link.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { CheckSquare, Clock, ExternalLink, Gift, ShieldCheck, Square } from "lucide-react";
import { useFeature } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { daysUntil, hdate, istToday } from "@/lib/format";
import { Card, Chip, Empty, Label, Loadable, Meter, PageHeader, Section } from "../components/ui";

// What each risk level means for taking part (same rules as the server's risk_of).
export const AIRDROP_RISK = {
  low: { label: "Low risk", tone: "bull", what: "Free, no wallet needed" },
  medium: { label: "Medium risk", tone: "gold", what: "Needs a wallet or small network fees" },
  high: { label: "Higher risk", tone: "bear", what: "You put money in: buy, stake or deposit" },
};
const LEVELS_TEXT = {
  safe: "free airdrops that need no wallet and no money, then free testnets that need a wallet but never your money",
  moderate: "free airdrops, plus ones that need a wallet or small network fees",
  aggressive: "every kind, bigger opportunities first, including ones where you stake or deposit",
};
import { Gate, XrayChip } from "../components/common";

// "today, 7:00 am" / "tomorrow, 7:00 am" / "3 Dec, 7:00 am", in India time.
function whenIst(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  const day = (x) => x.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  const today = new Date();
  const tomorrow = new Date(today.getTime() + 864e5);
  const yesterday = new Date(today.getTime() - 864e5);
  const label = day(d) === day(today) ? "today" : day(d) === day(tomorrow) ? "tomorrow" : day(d) === day(yesterday) ? "yesterday"
    : d.toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short" });
  return `${label}, ${d.toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" }).toLowerCase()}`;
}

function ScanLine({ scan }) {
  if (!scan?.next_at) return null;
  return (
    <p className="flex items-start gap-2 text-[14px] text-bz-muted" data-testid="airdrops-next-scan">
      <Clock className="w-4 h-4 shrink-0 mt-0.5" aria-hidden />
      <span>
        We look for new airdrops every day{scan.daily_at ? ` at ${whenIst(scan.next_at).split(", ")[1]}` : ""}. <b className="text-bz-ink">Next scan: {whenIst(scan.next_at)}</b>
        {scan.last_at ? <> · Last scan: {whenIst(scan.last_at)}</> : null}
      </span>
    </p>
  );
}

function AirdropCard({ a }) {
  const qc = useQueryClient();
  const done = new Set(a.done_steps || []);
  const steps = a.steps || [];
  const left = daysUntil(a.deadline);
  const ended = a.status === "ended" || (a.deadline && String(a.deadline).slice(0, 10) < istToday());
  const tick = async (stepId, on) => {
    // optimistic tick, then take the server's item
    qc.setQueryData(["airdrops"], (d) => d && ({ ...d, items: (d.items || []).map((x) => x.id === a.id
      ? { ...x, done_steps: on ? [...(x.done_steps || []), stepId] : (x.done_steps || []).filter((s) => s !== stepId) } : x) }));
    try {
      const { data } = await api.post(`/airdrops/${a.id}/steps/${stepId}`, { done: on });
      // Take the server's ticks but keep the card where it is (its plan match), whatever else the answer carries.
      if (data?.id) qc.setQueryData(["airdrops"], (d) => d && ({ ...d, items: (d.items || []).map((x) => (x.id === a.id ? { ...x, ...data, fits: data.fits ?? x.fits } : x)) }));
    } catch { qc.invalidateQueries({ queryKey: ["airdrops"] }); }
  };
  const progress = steps.length ? (done.size / steps.length) * 100 : 0;
  return (
    <Card data-testid={`airdrop-${a.id}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[18px] font-medium">{a.name}</h3>
          <p className="text-[13px] text-bz-muted">{[a.coin, a.chain].filter(Boolean).join(" · ")}</p>
        </div>
        <Chip tone={a.status === "live" ? "bull" : "muted"}>{a.status === "live" ? "Live" : "Ended"}</Chip>
      </div>
      <div className="flex flex-wrap gap-2 mt-3">
        {a.risk && AIRDROP_RISK[a.risk] && <Chip tone={AIRDROP_RISK[a.risk].tone}>{AIRDROP_RISK[a.risk].label} · {AIRDROP_RISK[a.risk].what}</Chip>}
        {a.link_verified && <Chip tone="bull">Verified official link</Chip>}
        {a.xray && <XrayChip label={a.xray.label} score={a.xray.score} />}
        {a.deadline && (ended
          ? <Chip tone="bear">Ended {hdate(a.deadline)}</Chip>
          : <Chip tone={left != null && left <= 3 ? "bear" : "gold"}>Ends {hdate(a.deadline)}{left != null ? (left === 0 ? " · last day" : ` · ${left} day${left === 1 ? "" : "s"} left`) : ""}</Chip>)}
      </div>
      {a.reward && <p className="text-[15px] mt-3"><b>Reward:</b> {a.reward}</p>}
      <p className={`text-[15px] ${a.reward ? "mt-1" : "mt-3"}`} data-testid="airdrop-cost"><b>Cost:</b> {a.cost || "See the steps below."} <span className="text-bz-muted">Never pay to receive an airdrop.</span></p>
      {a.description && <p className="text-[14px] text-bz-muted mt-1.5">{a.description}</p>}
      {steps.length > 0 && (
        <div className="mt-4">
          <div className="flex items-center justify-between mb-1.5"><Label className="mb-0">Steps</Label><span className="text-[12px] text-bz-muted tabular">{done.size} of {steps.length} done</span></div>
          <Meter value={progress} className="mb-2" label="Steps done" />
          <ul className="divide-y divide-bz-line">
            {steps.map((s, i) => {
              const on = done.has(s.id);
              return (
                <li key={s.id}>
                  <button type="button" onClick={() => tick(s.id, !on)} aria-pressed={on} data-testid={`step-${a.id}-${s.id}`}
                    className="w-full flex items-start gap-3 py-3 text-left min-h-[48px]">
                    {on ? <CheckSquare className="w-5 h-5 text-bz-accent shrink-0 mt-0.5" aria-hidden /> : <Square className="w-5 h-5 text-bz-muted shrink-0 mt-0.5" aria-hidden />}
                    <span className={`text-[15px] ${on ? "line-through text-bz-muted" : ""}`}><span className="text-bz-muted mr-1">{i + 1}.</span>{s.text}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {a.link && (
        <a href={a.link} target="_blank" rel="noopener noreferrer" className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink min-h-[40px]">
          Open the airdrop page <ExternalLink className="w-3.5 h-3.5" aria-hidden />
        </a>
      )}
    </Card>
  );
}

export default function Airdrops() {
  const header = <PageHeader title="Airdrop Finder" sub="Projects give away tokens to early users. We list the live ones, X-Ray each for scams, and give you the steps." />;
  const can = useFeature("airdrops");
  const q = useQuery({ queryKey: ["airdrops"], queryFn: async () => (await api.get("/airdrops")).data, enabled: can });
  return (
    <Gate feature="airdrops" header={header}>
      <div className="space-y-4">
        {header}
        <Card inset><p className="text-[14px]"><b>Never</b> share your seed phrase or private key, and never send money to "unlock" an airdrop. Real airdrops don't ask for that.</p></Card>
        <Loadable q={q} what="airdrops" lines={5}>
          {(d) => {
            const items = d.items || [];
            const me = d.plan_risk;
            if (!items.length) return <div className="space-y-3"><ScanLine scan={d.scan} /><Empty icon={Gift} title="No live airdrops right now" sub="We add new ones as they open. You'll get an alert in your inbox." /></div>;
            const mine = me ? items.filter((a) => a.fits) : items;
            const other = me ? items.filter((a) => !a.fits) : [];
            const live = mine.filter((a) => a.status === "live").length;
            return (
              <div className="space-y-4">
                <ScanLine scan={d.scan} />
                {me ? (
                  <section className="rounded-bzcard border-2 border-bz-accent bg-bz-accent-tint px-5 py-4" data-testid="airdrops-for-you">
                    <p className="flex items-center gap-2 font-medium text-[16px]"><ShieldCheck className="w-5 h-5 text-bz-accent shrink-0" aria-hidden />Picked for your {me.name} plan</p>
                    <p className="text-[14px] mt-1">Your plan{me.goal_name ? ` "${me.goal_name}"` : ""} is {me.name}, so you see {LEVELS_TEXT[me.risk]}. <b>{live}</b> live {live === 1 ? "airdrop matches" : "airdrops match"} you.</p>
                    <p className="text-[13px] text-bz-muted mt-1.5">Change your risk level in <Link to="/app/plan" className="font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">My Crypto Plan</Link> and this list changes with it.</p>
                  </section>
                ) : (
                  <Card inset data-testid="airdrops-no-plan"><p className="text-[14px]"><b>Make your crypto plan</b> and we'll pick the airdrops that fit your risk level. <Link to="/app/plan" className="font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Make my plan</Link></p></Card>
                )}
                {mine.length ? (me?.risk === "safe" && mine.some((a) => a.risk !== "low") ? (
                  <>
                    {mine.some((a) => a.risk === "low") && <div className="grid gap-3 md:grid-cols-2 items-start">{mine.filter((a) => a.risk === "low").map((a) => <AirdropCard key={a.id} a={a} />)}</div>}
                    <section data-testid="airdrops-safe-testnets" className="space-y-3 pt-2">
                      <div>
                        <h2 className="font-bzdisplay text-[18px] font-medium">Needs a wallet: use a new, empty one</h2>
                        <p className="text-[14px] text-bz-muted mt-1 max-w-[65ch]">These cost nothing: you use free test tokens. But you connect a wallet, so make a new one just for this and never put real coins in it.</p>
                      </div>
                      <div className="grid gap-3 md:grid-cols-2 items-start">{mine.filter((a) => a.risk !== "low").map((a) => <AirdropCard key={a.id} a={a} />)}</div>
                    </section>
                  </>
                ) : <div className="grid gap-3 md:grid-cols-2 items-start">{mine.map((a) => <AirdropCard key={a.id} a={a} />)}</div>)
                  : <Empty icon={Gift} title={`No ${me?.name || ""} airdrops live right now`} sub="We add new ones as they open. The riskier ones are below." />}
                {other.length > 0 && (
                  <div data-testid="airdrops-other" className="border-t border-bz-line">
                    <Section title={`Riskier than your ${me.name} plan (${other.filter((a) => a.status === "live").length} live)`} meta="Tap to see">
                      <div className="grid gap-3 md:grid-cols-2 items-start">{other.map((a) => <AirdropCard key={a.id} a={a} />)}</div>
                    </Section>
                  </div>
                )}
              </div>
            );
          }}
        </Loadable>
      </div>
    </Gate>
  );
}

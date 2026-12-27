// /app/airdrops — live airdrops with a step checklist (tick → POST), X-Ray chip, deadline, reward, link.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ExternalLink, Gift } from "lucide-react";
import { useFeature } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { daysUntil, hdate, istToday } from "@/lib/format";
import { Card, Chip, Empty, Loadable, PageHeader, Section } from "../components/ui";
import { Gate, XrayChip } from "../components/common";
import { Hero, heroLink } from "../components/Hero";
import Steps from "../components/Steps";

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
    <p className="text-[13px] text-bz-hero-muted" data-testid="airdrops-next-scan">
      We look for new airdrops every day. Next scan: {whenIst(scan.next_at)}.{scan.last_at ? ` Last scan: ${whenIst(scan.last_at)}.` : ""}
    </p>
  );
}

const isEnded = (a) => a.status === "ended" || (a.deadline && String(a.deadline).slice(0, 10) < istToday());
const leftText = (n) => (n === 0 ? "last day" : `${n} day${n === 1 ? "" : "s"} left`);

// What matches the member's plan, what closes first, and the one rule that keeps a wallet safe.
function Top({ me, live, scan }) {
  const first = live.find((a) => a.deadline);              // the list is sorted by deadline
  const started = live.filter((a) => (a.done_steps || []).length && a.done_steps.length < (a.steps || []).length).length;
  const n = live.length;
  return (
    <Hero data-testid={me ? "airdrops-for-you" : "airdrops-no-plan"}>
      <div className="grid gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div>
          <h2 className="text-[24px] lg:text-[28px] font-medium leading-[1.2] max-w-[26ch]">
            {me ? `${n || "No"} live ${n === 1 ? "airdrop fits" : "airdrops fit"} your ${me.name} plan` : `${n || "No"} live ${n === 1 ? "airdrop" : "airdrops"} right now`}
          </h2>
          <p className="mt-2.5 text-[15px] text-bz-hero-muted max-w-[56ch]">
            {me ? <>You see {LEVELS_TEXT[me.risk]}. To change this, change your risk level in <Link to="/app/plan" className={heroLink}>My Crypto Plan</Link>.</>
              : <>Make your crypto plan and we'll pick the ones that fit your risk level. <Link to="/app/plan" className={heroLink}>Make my plan</Link></>}
          </p>
        </div>
        <dl className="grid grid-cols-2 gap-5 lg:border-l lg:border-bz-hero-line lg:pl-8">
          <div><dt className="text-[13px] text-bz-hero-muted">Closes first</dt><dd className="mt-1 text-[15px] font-medium break-words">{first ? first.name : "No end dates yet"}{first && <span className="block text-[13px] font-normal text-bz-gold mt-0.5">{leftText(daysUntil(first.deadline))}</span>}</dd></div>
          <div><dt className="text-[13px] text-bz-hero-muted">You've started</dt><dd className="mt-1 text-[24px] font-medium leading-tight tabular">{started}</dd></div>
        </dl>
      </div>
      <div className="mt-6 pt-4 border-t border-bz-hero-line space-y-1.5">
        <p className="text-[14px]"><b className="font-medium text-bz-gold">Never</b> share your seed phrase or private key, and never send money to "unlock" an airdrop. Real airdrops don't ask for that.</p>
        <ScanLine scan={scan} />
      </div>
    </Hero>
  );
}

function AirdropCard({ a, inner }) {
  const qc = useQueryClient();
  const left = daysUntil(a.deadline);
  const ended = isEnded(a);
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
  return (
    <Card data-testid={`airdrop-${a.id}`} className={inner ? "border-bz-line" : ""}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[18px] font-medium">{a.name}</h3>
          <p className="text-[13px] text-bz-muted">{[a.coin, a.chain].filter(Boolean).join(" · ")}</p>
        </div>
        {ended ? <Chip>{a.deadline ? `Ended ${hdate(a.deadline)}` : "Ended"}</Chip>
          : a.deadline && <Chip tone={left <= 3 ? "bear" : "gold"}>{leftText(left)}</Chip>}
      </div>
      <div className="flex flex-wrap gap-2 mt-3">
        {a.risk && AIRDROP_RISK[a.risk] && <Chip tone={AIRDROP_RISK[a.risk].tone}>{AIRDROP_RISK[a.risk].label}</Chip>}
        {a.link_verified && <Chip tone="bull">Verified official link</Chip>}
        {a.xray && <XrayChip label={a.xray.label} score={a.xray.score} />}
      </div>
      <dl className="mt-4 grid gap-x-6 gap-y-3 sm:grid-cols-2 text-[15px]">
        {a.reward && <div><dt className="text-[13px] text-bz-muted">Reward</dt><dd className="mt-0.5">{a.reward}</dd></div>}
        <div data-testid="airdrop-cost"><dt className="text-[13px] text-bz-muted">Cost</dt><dd className="mt-0.5">{a.cost || AIRDROP_RISK[a.risk]?.what || "See the steps below"}</dd></div>
        {!ended && a.deadline && <div><dt className="text-[13px] text-bz-muted">Ends</dt><dd className="mt-0.5">{hdate(a.deadline)}</dd></div>}
      </dl>
      {a.description && <p className="text-[14px] text-bz-muted mt-3">{a.description}</p>}
      {!ended && <Steps steps={a.steps} doneIds={a.done_steps} tick={tick} testid={`step-${a.id}`} />}
      {a.link && !ended && (
        <a href={a.link} target="_blank" rel="noopener noreferrer" className="mt-2 flex w-fit items-center gap-1.5 text-sm font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink min-h-[40px]">
          Open the airdrop page <ExternalLink className="w-3.5 h-3.5" aria-hidden />
        </a>
      )}
    </Card>
  );
}

const Grid = ({ items, inner = false }) => <div className="grid gap-4 md:grid-cols-2 items-start">{items.map((a) => <AirdropCard key={a.id} a={a} inner={inner} />)}</div>;

export default function Airdrops() {
  const header = <PageHeader title="Airdrop Finder" sub="Projects give away tokens to early users. We list the live ones, X-Ray each for scams, and give you the steps." />;
  const can = useFeature("airdrops");
  const q = useQuery({ queryKey: ["airdrops"], queryFn: async () => (await api.get("/airdrops")).data, enabled: can });
  return (
    <Gate feature="airdrops" header={header}>
      <div className="space-y-4">
        {header}
        <Loadable q={q} what="airdrops" lines={5}>
          {(d) => {
            const items = (d.items || []).slice().sort((a, b) => String(a.deadline || "9999").localeCompare(String(b.deadline || "9999")));
            const me = d.plan_risk;
            const live = items.filter((a) => !isEnded(a));
            const ended = items.filter(isEnded);
            const mine = me ? live.filter((a) => a.fits) : live;
            const other = me ? live.filter((a) => !a.fits) : [];
            const split = me?.risk === "safe" && mine.some((a) => a.risk !== "low");      // a safe plan: free ones first, then testnets that need a wallet
            const free = split ? mine.filter((a) => a.risk === "low") : mine;
            return (
              <div className="space-y-5">
                <Top me={me} live={mine} scan={d.scan} />
                {!mine.length && <Empty icon={Gift} title={me ? `No ${me.name} airdrops live right now` : "No live airdrops right now"} sub={`We add new ones as they open. ${other.length ? "The riskier ones are below." : "You'll get an alert in your inbox."}`} />}
                {free.length > 0 && <Grid items={free} />}
                {split && (
                  <section data-testid="airdrops-safe-testnets" className="space-y-3 pt-2">
                    <div>
                      <h2 className="text-[18px] font-medium">Needs a wallet: use a new, empty one</h2>
                      <p className="text-[14px] text-bz-muted mt-1 max-w-[65ch]">These cost nothing: you use free test tokens. But you connect a wallet, so make a new one just for this and never put real coins in it.</p>
                    </div>
                    <Grid items={mine.filter((a) => a.risk !== "low")} />
                  </section>
                )}
                {(other.length > 0 || ended.length > 0) && (
                  <Card className="!py-1 [&>details:last-child]:border-0">
                    {other.length > 0 && <div data-testid="airdrops-other"><Section title={`Riskier than your ${me.name} plan`} meta={`${other.length} live`}><Grid items={other} inner /></Section></div>}
                    {ended.length > 0 && <div data-testid="airdrops-ended"><Section title="Ended" meta={`${ended.length}`}><Grid items={ended} inner /></Section></div>}
                  </Card>
                )}
              </div>
            );
          }}
        </Loadable>
      </div>
    </Gate>
  );
}

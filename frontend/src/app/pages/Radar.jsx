// /app/radar: Early Coin Radar. How many of today's new and trending coins have a red flag leads the page; the coins
// follow as rows. Day 3 (slide 35) has members "tap any one coin": the whole row opens the coin's full X-Ray.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ChevronRight, Radar as RadarIcon } from "lucide-react";
import { useFeature } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { ago, usd, venueName } from "@/lib/format";
import { Card, Empty, Loadable, PageHeader, Segmented } from "../components/ui";
import { CoinBadge, Gate, Move, XrayChip } from "../components/common";
import { Hero, HERO_COLORS, SplitBar } from "../components/Hero";

const venues = (v) => venueName(v).split(" · ").join(" and ");
const where = (r) => (r.kind === "new_listing"
  ? `New on ${r.venue ? venues(r.venue) : "an exchange"}${r.listed_at ? `, ${ago(r.listed_at)}` : ""}`
  : `Trending${r.seen_at ? `, seen ${ago(r.seen_at)}` : ""}`);

function Row({ r }) {
  const navigate = useNavigate();
  const flags = r.xray?.red_flags || [];
  const checked = r.xray && r.xray.label !== "unchecked";
  return (
    <li>
      <button type="button" onClick={() => navigate("/app/xray", { state: { xray: r.symbol } })} data-testid={`radar-${r.id || r.symbol}`} aria-label={`Open the full X-Ray of ${r.name || r.symbol}`}
        className="w-full text-left py-4 -mx-3 px-3 !w-[calc(100%+1.5rem)] rounded-bzbtn hover:bg-bz-inset grid gap-x-4 gap-y-2.5 items-center grid-cols-[auto_minmax(0,1fr)_auto] lg:grid-cols-[auto_minmax(0,1.1fr)_minmax(0,1.3fr)_auto_110px_auto]">
        <CoinBadge symbol={r.symbol} size={40} />
        <span className="min-w-0">
          <span className="block text-[16px] font-medium break-words">{r.name || r.symbol} <span className="text-[13px] text-bz-muted font-normal">{r.symbol}</span></span>
          <span className="block text-[13px] text-bz-muted mt-0.5">{where(r)}</span>
        </span>
        <span className="order-last lg:order-none col-span-3 lg:col-span-1 text-[14px] text-bz-muted">
          {flags.length ? flags.slice(0, 3).join(". ") : checked ? "No red flags found in the check" : "We'll check this coin on the next scan"}
        </span>
        <span className="order-last lg:order-none col-span-3 lg:col-span-1 flex items-center justify-between gap-3">
          {r.xray ? <XrayChip label={r.xray.label} score={r.xray.score} /> : <span />}
          <span className="lg:hidden inline-flex items-center gap-0.5 text-[13px] font-medium">Full X-Ray<ChevronRight className="w-4 h-4" aria-hidden /></span>
        </span>
        <span className="text-right">
          <span className="block tabular font-medium text-[15px]">{usd(r.price_usd)}</span>
          <Move v={r.change_24h} className="text-[13px]" />
        </span>
        <ChevronRight className="hidden lg:block w-5 h-5 text-bz-muted" aria-hidden />
      </button>
    </li>
  );
}

function Summary({ items, asOf }) {
  const n = (...labels) => items.filter((r) => labels.includes(r.xray?.label || "unchecked")).length;
  const rows = [
    { key: "safe", label: "Look safe", n: n("safe"), color: HERO_COLORS.good },
    { key: "risky", label: "Risky", n: n("risky", "unknown"), color: HERO_COLORS.warn },
    { key: "scam", label: "Likely scam", n: n("likely_scam"), color: HERO_COLORS.bad },
    ...(n("unchecked") ? [{ key: "wait", label: "Not checked yet", n: n("unchecked"), color: HERO_COLORS.quiet }] : []),
  ];
  const bad = rows[1].n + rows[2].n;
  const checked = items.length - n("unchecked");
  return (
    <Hero data-testid="radar-summary">
      <div className="grid gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-end">
        <div>
          <h2 className="text-[24px] lg:text-[28px] font-medium leading-[1.2] max-w-[24ch]">
            {!checked ? `${items.length} coins on the radar, none checked yet` : bad ? `${bad} of ${checked} checked coins came back risky or worse` : `None of the ${checked} checked coins came back risky`}
          </h2>
          <p className="mt-2.5 text-[15px] text-bz-hero-muted max-w-[52ch]">Brand-new coins are the riskiest kind, and many fall sharply after listing. "Looks safe" means we found no red flags. It is not a tip to buy.</p>
        </div>
        <div>
          <SplitBar rows={rows} />
          {asOf && <p className="mt-3 text-[13px] text-bz-hero-muted">Checked every hour. Updated {ago(asOf)}.</p>}
        </div>
      </div>
    </Hero>
  );
}

export default function Radar() {
  const can = useFeature("radar");
  const q = useQuery({ queryKey: ["radar"], queryFn: async () => (await api.get("/radar")).data, enabled: can });
  const [kind, setKind] = useState("all");
  const header = <PageHeader title="Early Coin Radar" sub="Coins just listed on Binance or KuCoin, and coins suddenly trending. We X-Ray each one for red flags." />;
  return (
    <Gate feature="radar" header={header}>
      <div className="space-y-5">
        {header}
        <Loadable q={q} what="the radar" lines={5}>
          {(d) => {
            const all = d.items || [];
            const items = all.filter((r) => (kind === "all" ? true : kind === "safe" ? r.xray?.label === "safe" : r.kind === kind));
            if (!all.length) return <Empty icon={RadarIcon} title="Nothing on the radar yet" sub="We check for new listings and trending coins every hour." />;
            return (
              <>
                <Summary items={all} asOf={d.as_of} />
                <div className="overflow-x-auto -mx-1 px-1"><Segmented options={[{ value: "all", label: "All" }, { value: "new_listing", label: "New" }, { value: "trending", label: "Trending" }, { value: "safe", label: "Look safe" }]} value={kind} onChange={setKind} label="Filter" testid="radar-filter" className="sm:max-w-[460px]" /></div>
                {items.length ? <Card className="!py-2"><ul className="divide-y divide-bz-line">{items.map((r) => <Row key={r.id || r.symbol} r={r} />)}</ul></Card>
                  : <Empty icon={RadarIcon} title={kind === "safe" ? "No coin looks safe right now" : kind === "new_listing" ? "No new listings right now" : "No trending coins right now"} sub="We check again every hour." />}
              </>
            );
          }}
        </Loadable>
      </div>
    </Gate>
  );
}

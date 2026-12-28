// /app/verdicts: Monday Picks on the indigo panel, Market Pulse, then today's ten calls as rows with a count and filters.
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Scale } from "lucide-react";
import { api } from "@/lib/api";
import { useFeature } from "@/context/AuthContext";
import { ago, hdate, pct, usd } from "@/lib/format";
import PulseStrip from "../components/Pulse";
import VerdictRow from "../components/VerdictCard";
import { CARD_COLORS, Hero, HERO_COLORS, SplitBar } from "../components/Hero";
import { Card, Disclaimer, Empty, Label, Loadable, PageHeader, Segmented } from "../components/ui";
import { Gate, LockCard, useWatchlist } from "../components/common";

function MondayPicks() {
  const can = useFeature("monday_picks");
  const q = useQuery({ queryKey: ["picks"], queryFn: async () => (await api.get("/picks/monday", { _silentGate: true })).data, enabled: can });
  if (!can) return <LockCard feature="monday_picks" />;
  const color = { Bullish: HERO_COLORS.good, Bearish: HERO_COLORS.bad, Neutral: HERO_COLORS.warn };
  return (
    <Loadable q={q} what="Monday Picks">
      {(d) => !d.published ? (
        <Empty title="This week's picks are coming" sub="Up to two coins are picked every Monday morning, with the reasoning in plain words." />
      ) : (
        <Hero>
          <div className="flex items-baseline justify-between gap-3 flex-wrap">
            <h2 className="text-[20px] font-medium">Monday Picks</h2>
            {d.week_of && <p className="text-[13px] text-bz-hero-muted">Week of {hdate(d.week_of)}</p>}
          </div>
          {d.note && <p className="mt-2 text-[15px] max-w-[64ch]" data-testid="picks-note">{d.note}</p>}
          {!d.picks?.length && (
            <div className="mt-3" data-testid="picks-none">
              <p className="text-[24px] lg:text-[28px] font-medium leading-[1.2]">No picks this week</p>
              <p className="mt-2 text-[15px] text-bz-hero-muted max-w-[64ch]">Every coin was Bearish when this week's picks were made, so there was nothing to pick. New picks come next Monday.</p>
            </div>
          )}
          <div className="mt-4 grid gap-x-10 gap-y-6 md:grid-cols-2 md:[&>*+*]:border-l md:[&>*+*]:border-bz-hero-line md:[&>*+*]:pl-10">
            {(d.picks || []).map((p) => (
              <div key={p.symbol} data-testid={`pick-${p.symbol}`} className="flex flex-col">
                <Link to={`/app/coin/${p.symbol}`} className="self-start text-[28px] lg:text-[32px] font-medium leading-tight hover:underline decoration-bz-gold decoration-2 underline-offset-4">{p.name || p.symbol}</Link>
                <p className="mt-0.5 text-[14px]"><span style={{ color: color[p.verdict] }}>{p.verdict}</span>{p.confidence != null && p.verdict !== "Neutral" && <span className="text-bz-hero-muted">, {p.confidence}% confidence</span>}</p>
                {p.reasoning && <p className="text-[15px] leading-relaxed mt-3 max-w-[56ch]">{p.reasoning}</p>}
                <dl className="mt-auto pt-5 flex flex-wrap gap-x-8 gap-y-2 text-[13px] text-bz-hero-muted">
                  <div><dt>Picked at</dt><dd className="text-[16px] text-bz-hero-ink tabular">{usd(p.price_at_pick_usd)}</dd></div>
                  <div><dt>Now</dt><dd className="text-[16px] text-bz-hero-ink tabular">{usd(p.price_now_usd)}</dd></div>
                  {p.change_pct != null && <div><dt>Since the pick</dt><dd className="text-[16px] tabular" style={{ color: p.change_pct < 0 ? HERO_COLORS.bad : p.change_pct > 0 ? HERO_COLORS.good : undefined }}>{pct(p.change_pct)}</dd></div>}
                </dl>
              </div>
            ))}
          </div>
          {d.disclaimer && <p className="mt-6 pt-4 border-t border-bz-hero-line text-[12px] leading-relaxed text-bz-hero-muted">{d.disclaimer}</p>}
        </Hero>
      )}
    </Loadable>
  );
}

// The ten calls: how they split, a filter, then one row a coin.
function Calls({ coins, wl, details }) {
  const [show, setShow] = useState("all");
  const of = (x) => coins.filter((c) => c.verdict === x);
  const starred = coins.filter((c) => (wl.loaded ? wl.has(c.symbol) : c.watched));
  const rows = { all: coins, Bullish: of("Bullish"), Neutral: of("Neutral"), Bearish: of("Bearish"), starred }[show];
  return (
    <>
      <Card>
        <SplitBar light rows={[
          { key: "up", label: "Bullish", n: of("Bullish").length, color: CARD_COLORS.good },
          { key: "mid", label: "Neutral", n: of("Neutral").length, color: CARD_COLORS.warn },
          { key: "down", label: "Bearish", n: of("Bearish").length, color: CARD_COLORS.bad }]} />
      </Card>
      <div className="overflow-x-auto">
        <Segmented value={show} onChange={setShow} label="Which calls" testid="verdict-filter" className="min-w-[440px] sm:max-w-[520px]"
          options={[{ value: "all", label: "All" }, { value: "Bullish", label: "Bullish" }, { value: "Neutral", label: "Neutral" }, { value: "Bearish", label: "Bearish" }, { value: "starred", label: "Starred" }]} />
      </div>
      {rows.length ? <Card className="!py-1"><ul className="divide-y divide-bz-line">{rows.map((v) => <VerdictRow key={v.symbol} v={v} wl={wl} details={details} />)}</ul></Card>
        : <Empty icon={Scale} title={show === "starred" ? "You haven't starred a coin yet" : `No ${show.toLowerCase()} calls today`} sub={show === "starred" ? "Tap the star beside a coin and you'll get a note when its call changes." : "The calls are made fresh every morning."} />}
    </>
  );
}

export default function Verdicts() {
  const details = useFeature("verdict_details");
  const wl = useWatchlist();
  const q = useQuery({ queryKey: ["verdicts-today"], queryFn: async () => (await api.get("/verdicts/today")).data });
  const header = <PageHeader title="Crypto Verdicts" sub="Every morning each of the top 10 coins gets a Bullish, Neutral or Bearish call, with how sure it is and the reasons." />;
  return (
    <Gate feature="verdicts" header={header}>
      <div className="space-y-6">
        {header}
        {/* Day 3 (6 Dec): Monday Picks first, so the week's two coins are the first thing members see */}
        <section data-testid="monday-picks-section" aria-label="Monday Picks">
          <MondayPicks />
        </section>
        {/* Market Pulse, Fear and Greed and the Bitcoin Cycle Meter (slide 29) sat below all 10 coin cards, ~5 screens down */}
        <section>
          <Label>Market Pulse</Label>
          <PulseStrip />
        </section>
        <section className="space-y-3">
          <Loadable q={q} what="today's verdicts" lines={6}>
            {(d) => (
              <>
                {(d.date || d.updated_at) && <div className="flex items-baseline justify-between gap-3 flex-wrap"><h2 className="text-[20px] font-medium">Today's calls</h2><p className="text-[13px] text-bz-muted">{[d.date && hdate(d.date), d.updated_at && `updated ${ago(d.updated_at)}`].filter(Boolean).join(", ")}</p></div>}
                {(d.coins || []).length > 0 && d.coins.every((v) => v.made_by === "rules") && (
                  <p className="rounded-bzbtn bg-bz-inset px-3.5 py-2.5 text-[14px]" data-testid="verdicts-rules-note">
                    Today's calls come from our backup rules (price trend, momentum and 30-day change) because the AI analysis wasn't available this morning.
                  </p>
                )}
                {!(d.coins || []).length ? (
                  <Empty icon={Scale} title="Today's verdicts are on their way" sub="They are ready every morning by 6 am. Check back soon." />
                ) : <Calls coins={d.coins} wl={wl} details={details} />}
                {!details && (d.coins || []).length > 0 && (
                  <Card inset><p className="text-[14px]">Want the reasons behind each call? Bull points, bear points and the chair's call come with the <Link to="/app/plans?plan=lite&from=verdict_details" className="font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">₹2,000 plan</Link>.</p></Card>
                )}
                <Disclaimer text={d.disclaimer} />
              </>
            )}
          </Loadable>
        </section>
      </div>
    </Gate>
  );
}

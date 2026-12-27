// /app/p2p: P2P Rate Finder. The best price from a seller with a good record leads; every offer from both exchanges
// follows in one list, cheapest first. A cheaper offer from a seller with a weak record is never called the best.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeftRight, ShieldCheck } from "lucide-react";
import { useFeature } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { ago, inr, venueName } from "@/lib/format";
import { Button, Card, Chip, Empty, Label, Loadable, MoneyInput, PageHeader, Segmented } from "../components/ui";
import { Gate } from "../components/common";
import { Hero } from "../components/Hero";

const SAFETY = { high: { label: "Safer", tone: "bull" }, medium: { label: "Okay", tone: "gold" }, low: { label: "Careful", tone: "bear" } };
const QUICK = [5000, 10000, 25000, 50000];
const price = (v) => (v == null ? "—" : `₹${Number(v).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const usdt = (amount, p) => `${(amount / p).toLocaleString("en-IN", { maximumFractionDigits: 2 })} USDT`;
const record = (o) => [o.completion_pct != null ? `${Number(o.completion_pct).toFixed(1)}% completed` : null,
  o.orders != null ? `${Number(o.orders).toLocaleString("en-IN")} orders` : null].filter(Boolean).join(", ");

function Best({ offers, amount, asOf }) {
  const best = offers.find((o) => o.safety === "high") || offers.find((o) => o.safety === "medium");
  if (!best) {
    return (
      <Hero data-testid="p2p-best" className="h-full">
        <h2 className="text-[20px] font-medium">No seller with a good record for {inr(amount)} right now</h2>
        <p className="mt-2 text-[15px] text-bz-hero-muted max-w-[52ch]">Try another amount, or check again in a few minutes. The offers below are from sellers with a short or weak record.</p>
      </Hero>
    );
  }
  const cheaper = offers.filter((o) => o.price < best.price).length;
  const other = offers.find((o) => o.venue !== best.venue && o.safety === best.safety);
  return (
    <Hero data-testid="p2p-best" className="h-full">
      <p className="text-[14px] text-bz-hero-muted">{best.safety === "high" ? "Best price from a safer seller" : "Best price from a seller with an okay record"}</p>
      <div className="mt-1 flex items-baseline gap-x-3 flex-wrap">
        <span className="text-[36px] lg:text-[44px] font-medium leading-tight tabular">{price(best.price)}</span>
        <span className="text-[15px] text-bz-hero-muted">for 1 USDT</span>
      </div>
      <p className="mt-2 text-[16px]">{inr(amount)} gets you about <b className="font-medium tabular">{usdt(amount, best.price)}</b></p>
      <dl className="mt-5 grid gap-x-8 gap-y-3 sm:grid-cols-3 text-[15px]">
        <div><dt className="text-[13px] text-bz-hero-muted">Seller</dt><dd className="mt-0.5 break-words">{best.merchant} on {venueName(best.venue)}</dd></div>
        <div><dt className="text-[13px] text-bz-hero-muted">Record</dt><dd className="mt-0.5">{record(best) || "—"}</dd></div>
        <div><dt className="text-[13px] text-bz-hero-muted">Pay with</dt><dd className="mt-0.5">{(best.payment || []).join(", ") || "See the offer"}</dd></div>
      </dl>
      <div className="mt-5 pt-4 border-t border-bz-hero-line text-[14px] text-bz-hero-muted space-y-1">
        {other && <p>The best similar seller on {venueName(other.venue)} asks {price(other.price)}.</p>}
        {cheaper > 0 && <p>{cheaper === 1 ? "1 cheaper offer is" : `${cheaper} cheaper offers are`} from sellers with a weaker record, so we don't put them first.</p>}
        {asOf && <p>Updated {ago(asOf)}. Prices change often, so check again on the exchange.</p>}
      </div>
    </Hero>
  );
}

function Offers({ offers, amount }) {
  const trusted = offers.filter((o) => o.safety !== "low");
  const [pick, setPick] = useState(null);
  const show = pick || (trusted.length ? "trusted" : "all");
  const rows = show === "trusted" ? trusted : offers;
  return (
    <section className="space-y-4" aria-label="Offers">
      <div className="flex items-center justify-between gap-x-5 gap-y-3 flex-wrap">
        <Segmented value={show} onChange={setPick} label="Which sellers" testid="p2p-filter" className="w-full sm:w-auto sm:min-w-[320px]"
          options={[{ value: "trusted", label: "Good record" }, { value: "all", label: "All offers" }]} />
        <p className="text-[13px] text-bz-muted">{rows.length} {rows.length === 1 ? "offer" : "offers"}, cheapest first</p>
      </div>
      {!rows.length ? <Empty icon={ShieldCheck} title="No seller with a good record for this amount" sub="Try a different amount, or look at all offers." /> : (
        <Card className="!py-2">
          <div className="hidden md:grid grid-cols-[1.5fr_1.1fr_1.3fr_1.4fr_auto] gap-4 py-3 text-[13px] text-bz-muted border-b border-bz-line">
            <span>Seller</span><span>Price for 1 USDT</span><span>Limits</span><span>Record</span><span className="w-[72px]">Safety</span>
          </div>
          <ul className="divide-y divide-bz-line">
            {rows.map((o, i) => {
              const s = SAFETY[o.safety] || { label: "Not rated", tone: "muted" };
              return (
                <li key={`${o.venue}-${o.merchant}-${i}`} data-testid="p2p-offer" className="py-3.5 grid grid-cols-[minmax(0,1fr)_auto] md:grid-cols-[1.5fr_1.1fr_1.3fr_1.4fr_auto] gap-x-4 gap-y-1.5 md:items-center text-[14px]">
                  <div className="min-w-0"><span className="block text-[15px] font-medium break-words">{o.merchant}</span><span className="block text-[13px] text-bz-muted">{venueName(o.venue)}{(o.payment || []).length ? `: ${o.payment.join(", ")}` : ""}</span></div>
                  <div className="text-right md:text-left"><span className="block text-[16px] font-medium tabular">{price(o.price)}</span><span className="block text-[13px] text-bz-muted tabular">{usdt(amount, o.price)}</span></div>
                  <span className="tabular text-bz-muted md:text-bz-ink">{inr(o.min_inr)} to {inr(o.max_inr)}</span>
                  <span className="order-last md:order-none col-span-2 md:col-span-1 tabular text-bz-muted">{record(o) || "—"}</span>
                  <span className="justify-self-end md:justify-self-start md:w-[72px]"><Chip tone={s.tone}>{s.label}</Chip></span>
                </li>
              );
            })}
          </ul>
        </Card>
      )}
    </section>
  );
}

export default function P2P() {
  const [draft, setDraft] = useState(5000);
  const [amount, setAmount] = useState(5000);
  const [bad, setBad] = useState("");
  const can = useFeature("p2p");
  const q = useQuery({ queryKey: ["p2p", amount], queryFn: async () => (await api.get("/p2p", { params: { amount_inr: amount } })).data, staleTime: 2 * 60_000, enabled: can });
  const find = (v) => {
    const n = Number(v);
    if (!n || n < 100 || n > 10000000) { setBad("Enter an amount between ₹100 and ₹1,00,00,000."); return; }
    setBad(""); setDraft(n); setAmount(n);
  };
  const header = <PageHeader title="P2P Rates" sub="Buy USDT with rupees from other people on Binance and KuCoin. We compare the offers and check each seller's record." />;
  return (
    <Gate feature="p2p" header={header}>
      <div className="space-y-5">
        {header}
        <div className="grid gap-4 lg:grid-cols-[340px_minmax(0,1fr)] items-stretch">
          <Card>
            <form noValidate onSubmit={(e) => { e.preventDefault(); find(draft); }}>
              <label htmlFor="p2p-amount" className="block text-[15px] font-medium mb-3">How much do you want to spend?</label>
              <MoneyInput id="p2p-amount" value={draft} onChange={setDraft} data-testid="p2p-amount" />
              <div className="mt-2.5 grid grid-cols-2 gap-2">
                {QUICK.map((v) => (
                  <button key={v} type="button" onClick={() => find(v)} aria-pressed={amount === v} data-testid={`p2p-quick-${v}`}
                    className={`min-h-[40px] rounded-full border text-[14px] font-medium tabular ${amount === v ? "border-bz-ink" : "border-bz-line text-bz-muted hover:text-bz-ink hover:border-bz-line-strong"}`}>{inr(v)}</button>
                ))}
              </div>
              <Button type="submit" className="w-full mt-3" data-testid="p2p-submit" loading={q.isFetching}>Find rates</Button>
            </form>
            {bad && <p className="text-sm text-bz-miss mt-2" role="alert">{bad}</p>}
          </Card>
          <Loadable q={q} what="P2P rates" lines={6}>
            {(d) => <Best offers={flat(d)} amount={amount} asOf={d.as_of} />}
          </Loadable>
        </div>
        {q.data && (flat(q.data).length ? <Offers offers={flat(q.data)} amount={amount} />
          : <Empty icon={ArrowLeftRight} title="No offers found" sub="Try a different amount, or check again in a few minutes." />)}
        {(q.data?.tips || []).length > 0 && (
          <Card>
            <Label>Stay safe on P2P</Label>
            <ul className="grid gap-x-10 gap-y-2.5 md:grid-cols-2 text-[14px] list-disc pl-5">{q.data.tips.map((t, i) => <li key={i}>{t}</li>)}</ul>
          </Card>
        )}
      </div>
    </Gate>
  );
}

const flat = (d) => (d.venues || []).flatMap((v) => (v.offers || []).map((o) => ({ ...o, venue: v.venue }))).sort((a, b) => a.price - b.price);

// /app/autopilot — SIP Autopilot: link KuCoin / Binance (trade-only key), USDT balance, create and manage auto-buys.
// Patterns from Bullzeye CryptoDca.jsx + Earn.jsx (LinkExchangeSheet, DcaCard).
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ShieldCheck } from "lucide-react";
import { useFeature } from "@/context/AuthContext";
import { api, apiError } from "@/lib/api";
import { dtime, inr, venueName } from "@/lib/format";
import { Button, Card, Chip, Field, Input, Label, Loadable, MoneyInput, PageHeader, Segmented, Sheet } from "../components/ui";
import { Gate } from "../components/common";
import { DcaPlanCard, ScheduleFields, scheduleBody, VenuePicker } from "../components/Dca";
import { useConfirm } from "../components/Confirm";
import { Hero, HERO_COLORS } from "../components/Hero";

const VENUES = ["kucoin", "binance"];

// An exchange the team switched off (Admin › Features) isn't offered. One the member already linked stays listed so
// they can still unlink it. (Binance answers 451 to our US servers, so it is off until the server moves.)
const offered = (v) => v.available !== false;

function LinkSheet({ open, onClose, initialVenue, choices = VENUES }) {
  const qc = useQueryClient();
  const [venue, setVenue] = useState(initialVenue || choices[0] || "kucoin");
  const [f, setF] = useState({ api_key: "", api_secret: "", passphrase: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { if (open) { setVenue(initialVenue || choices[0] || "kucoin"); setF({ api_key: "", api_secret: "", passphrase: "" }); setErr(""); } }, [open, initialVenue]); // eslint-disable-line react-hooks/exhaustive-deps
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      const body = { venue, api_key: f.api_key.trim(), api_secret: f.api_secret.trim() };
      if (venue === "kucoin") body.passphrase = f.passphrase;
      const { data } = await api.post("/autopilot/link", body);
      qc.invalidateQueries({ queryKey: ["autopilot"] });
      qc.invalidateQueries({ queryKey: ["portfolio"] });
      if (data && data.linked === false) setErr(data.reason || "The key could not be linked.");
      else onClose();
    } catch (e2) { setErr(apiError(e2)); } finally { setBusy(false); }
  };
  const name = venueName(venue);
  return (
    <Sheet open={open} onClose={onClose} title="Link your exchange">
      <form onSubmit={submit} className="space-y-4">
        {choices.length > 1 && <Segmented options={choices.map((v) => ({ value: v, label: venueName(v) }))} value={venue} onChange={setVenue} label="Exchange" testid="link-venue" />}
        <div className="rounded-bzbtn border border-bz-accent bg-bz-accent-tint px-3.5 py-3 flex gap-2.5">
          <ShieldCheck className="w-5 h-5 text-bz-accent shrink-0 mt-0.5" aria-hidden />
          <p className="text-[14px]"><b>Trading ON, Withdrawals OFF.</b> We refuse keys that can withdraw. Your coins stay in your own {name} account; we can only place buys.</p>
        </div>
        <ol className="text-[14px] space-y-1.5 list-decimal pl-5">
          <li>Open {name} → <b>API Management</b> → Create API.</li>
          <li>Turn on <b>{venue === "kucoin" ? "General + Spot trading" : "Reading + Spot trading"}</b>. Leave <b>Withdrawals off</b>.</li>
          {venue === "kucoin" && <li>Set an API passphrase and note it down.</li>}
          <li>Paste the details below.</li>
          {venue === "kucoin" && <li data-testid="link-kucoin-trading">Before each buy date, move your USDT from <b>Funding</b> to <b>Trading</b> (Assets → Transfer). KuCoin puts deposits in Funding, and buys can only use Trading.</li>}
        </ol>
        <Field label="API key"><Input value={f.api_key} onChange={(e) => setF({ ...f, api_key: e.target.value })} autoComplete="off" spellCheck={false} data-testid="link-key" /></Field>
        <Field label="Secret key"><Input type="password" value={f.api_secret} onChange={(e) => setF({ ...f, api_secret: e.target.value })} autoComplete="off" data-testid="link-secret" /></Field>
        {venue === "kucoin" && (
          <Field label="API passphrase"><Input type="password" value={f.passphrase} onChange={(e) => setF({ ...f, passphrase: e.target.value })} autoComplete="off" data-testid="link-passphrase" /></Field>
        )}
        {err && <p className="text-sm text-bz-miss" role="alert">{err}</p>}
        <Button type="submit" className="w-full" loading={busy} disabled={!f.api_key || !f.api_secret || (venue === "kucoin" && !f.passphrase)} data-testid="link-submit">Check and link</Button>
        <p className="text-[12px] text-bz-muted">Your key is stored encrypted and never shown again.</p>
      </form>
    </Sheet>
  );
}

// `need`: one round of this exchange's active autopilots. A buy is skipped when the USDT runs short, so say it first.
function Balance({ venue, need = 0 }) {
  const q = useQuery({ queryKey: ["autopilot-balance", venue], queryFn: async () => (await api.get(`/autopilot/balance/${venue}`, { _silentGate: true })).data, staleTime: 60_000 });
  if (q.isLoading) return <span className="text-[13px] text-bz-muted">Checking balance…</span>;
  if (q.isError || !q.data) return <span className="text-[13px] text-bz-muted">Balance not available</span>;
  const have = Number(q.data.inr_est) || 0;
  return (
    <>
      <span className="text-[14px]"><b className="font-medium tabular">{Number(q.data.usdt || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })} USDT</b> <span className="text-bz-muted">about {inr(have)}{venue === "kucoin" ? ", in your Trading account" : ""}</span></span>
      {need > 0 && (have < need
        ? <p className="mt-2 rounded-bzbtn bg-bz-gold-tint px-3 py-2 text-[14px]" data-testid={`short-${venue}`}><b className="font-medium text-bz-gold-deep">About {inr(need - have)} short.</b> One round of your autopilots here needs {inr(need)}. Add USDT or we'll skip a buy.</p>
        : <p className="mt-1 text-[13px] text-bz-accent">Enough for {Math.floor(have / need) === 1 ? "the next round" : `the next ${Math.floor(have / need)} rounds`} of buys</p>)}
    </>
  );
}

function VenueRow({ v, need, onLink }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [busy, setBusy] = useState(false);
  const unlink = async () => {
    if (!(await confirm({ title: `Unlink ${venueName(v.venue)}?`, danger: true, confirmLabel: `Unlink ${venueName(v.venue)}`,
      body: "Autopilots on this exchange will stop. Your coins stay in your exchange account." }))) return;
    setBusy(true);
    try { await api.delete(`/autopilot/link/${v.venue}`); qc.invalidateQueries({ queryKey: ["autopilot"] }); qc.invalidateQueries({ queryKey: ["portfolio"] }); }
    finally { setBusy(false); }
  };
  const ok = v.linked && (v.status === "active" || v.status === "ok" || !v.status);
  return (
    <li className="py-3 flex items-start justify-between gap-3" data-testid={`venue-${v.venue}`}>
      <div className="min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-[16px] font-medium">{venueName(v.venue)}</span>
          {v.linked ? <Chip tone={ok ? "bull" : "bear"}>{ok ? "Linked" : v.status || "Problem"}</Chip> : <Chip>Not linked</Chip>}
          {v.key_tail && <span className="text-[12px] text-bz-muted">key …{v.key_tail}</span>}
        </div>
        {v.reason && <p className="text-[13px] text-bz-miss mt-1">{v.reason}</p>}
        {v.linked && <div className="mt-1"><Balance venue={v.venue} need={need} /></div>}
      </div>
      {v.linked ? <Button variant="small" onClick={unlink} loading={busy} data-testid={`unlink-${v.venue}`}>Unlink</Button>
        : <Button variant="small" onClick={() => onLink(v.venue)} data-testid={`link-${v.venue}`}>Link</Button>}
    </li>
  );
}

function NewPlan({ d }) {
  const qc = useQueryClient();
  const coins = d.allowed?.coins?.length ? d.allowed.coins : ["BTC"];
  const freqs = d.allowed?.frequencies?.length ? d.allowed.frequencies : ["monthly"];
  const min = d.min_inr || 1000;
  const linked = (d.venues || []).filter((v) => v.linked && offered(v));
  const [venue, setVenue] = useState(linked[0]?.venue || "kucoin");
  const [coin, setCoin] = useState(coins[0]);
  const [amount, setAmount] = useState(Math.max(min, 2000));
  const [sch, setSch] = useState({ frequency: freqs.includes("monthly") ? "monthly" : freqs[0], weekday: 0, day: 5 });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  useEffect(() => { if (linked[0] && !linked.find((v) => v.venue === venue)) setVenue(linked[0].venue); }, [linked, venue]);
  const submit = async (e) => {
    e.preventDefault();
    setErr(""); setOk("");
    if (Number(amount) < min) { setErr(`The smallest amount is ${inr(min)}.`); return; }
    setBusy(true);
    try {
      await api.post("/autopilot/plan", { venue, coin, amount_inr: Number(amount), ...scheduleBody(sch) });
      qc.invalidateQueries({ queryKey: ["autopilot"] });
      setOk(`Autopilot on: ${inr(amount)} into ${coin}.`);
    } catch (e2) { setErr(apiError(e2)); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={submit} className="space-y-4" data-testid="dca-new">
      <VenuePicker venues={d.venues} value={venue} onChange={setVenue} />
      <Field label="Coin" hint={coins.length === 1 ? "More coins (ETH, SOL, XRP) and weekly buys come with the ₹5,000 plan." : null}>
        <Segmented options={coins} value={coin} onChange={setCoin} label="Coin" testid="dca-coin" />
      </Field>
      <Field label="Amount each time" hint={`At least ${inr(min)}. Converted to USDT at the day's rate.`}>
        <MoneyInput value={amount} onChange={setAmount} min={min} data-testid="dca-amount" />
      </Field>
      <ScheduleFields value={sch} onChange={setSch} frequencies={freqs} />
      {err && <p className="text-sm text-bz-miss" role="alert">{err}</p>}
      {ok && <p className="text-sm text-bz-accent font-medium" role="status">{ok}</p>}
      <Button type="submit" className="w-full sm:w-auto" loading={busy} disabled={!linked.length} data-testid="dca-create">Start my autopilot</Button>
    </form>
  );
}

function Totals({ plans, invested, value }) {
  const next = plans.filter((p) => p.status === "active" && p.next_at).sort((a, b) => String(a.next_at).localeCompare(String(b.next_at)))[0];
  const gain = value - invested;
  return (
    <Hero data-testid="autopilot-totals" className="grid gap-x-12 gap-y-6 md:grid-cols-2">
      <div>
        <p className="text-[14px] text-bz-hero-muted">Next buy</p>
        <p className="mt-1 text-[24px] lg:text-[28px] font-medium leading-tight">{next ? `${inr(next.amount_inr)} into ${next.kind === "basket" ? "your basket" : next.coin}` : "Nothing planned"}</p>
        <p className="mt-1.5 text-[15px] text-bz-hero-muted">{next ? `${dtime(next.next_at)}, on ${venueName(next.venue)}` : "All your autopilots are paused."}</p>
      </div>
      <dl className="grid grid-cols-3 gap-5 md:border-l md:border-bz-hero-line md:pl-10 md:items-center">
        <div><dt className="text-[13px] text-bz-hero-muted">Put in</dt><dd className="mt-1 text-[18px] font-medium tabular">{inr(invested)}</dd></div>
        <div><dt className="text-[13px] text-bz-hero-muted">Worth now</dt><dd className="mt-1 text-[18px] font-medium tabular">{inr(value)}</dd></div>
        <div><dt className="text-[13px] text-bz-hero-muted">Return</dt><dd className="mt-1 text-[18px] font-medium tabular" style={{ color: invested ? (gain >= 0 ? HERO_COLORS.good : HERO_COLORS.bad) : undefined }}>{invested ? `${gain >= 0 ? "+" : "−"}${Math.abs((gain / invested) * 100).toFixed(1)}%` : "—"}</dd></div>
      </dl>
    </Hero>
  );
}

export default function Autopilot() {
  const can = useFeature("autopilot");
  const q = useQuery({ queryKey: ["autopilot"], queryFn: async () => (await api.get("/autopilot")).data, enabled: can });
  const [link, setLink] = useState(null);
  const header = <PageHeader title="SIP Autopilot" sub="Set an amount once. We buy for you from your own exchange account, on the day you pick. No timing the market." />;
  return (
    <Gate feature="autopilot" header={header}>
      <div className="space-y-5">
        {header}
        <Loadable q={q} what="your autopilot" lines={5}>
          {(d) => {
            const all = (d.venues || []).length ? d.venues : VENUES.map((v) => ({ venue: v, linked: false }));
            const venues = all.filter((v) => offered(v) || v.linked);
            const choices = venues.filter(offered).map((v) => v.venue);
            const names = choices.map(venueName).join(" or ") || "a supported exchange";
            const anyLinked = venues.some((v) => v.linked && offered(v));
            const plans = d.plans || [];
            const invested = plans.reduce((s, p) => s + (Number(p.invested_inr) || 0), 0);
            const value = plans.reduce((s, p) => s + (Number(p.value_inr) || 0), 0);
            return (
              <>
                {plans.length ? <Totals plans={plans} invested={invested} value={value} /> : (
                  <Hero data-testid="autopilot-start">
                    <h2 className="text-[24px] lg:text-[28px] font-medium leading-[1.2]">{anyLinked ? "Your exchange is linked. Pick a coin and a day" : "Three steps to your first automatic buy"}</h2>
                    <ol className="mt-5 grid gap-x-8 gap-y-5 md:grid-cols-3">
                      {[["Link your exchange", `Use a key from ${names} that can trade but not withdraw. We refuse any other kind.`, anyLinked],
                        ["Keep some USDT there", "Each buy uses USDT from your own account. If it runs short, we skip that buy and tell you.", false],
                        ["Pick a coin, amount and day", "We buy at about 10 am on that day. Pause or stop whenever you want.", false]].map(([t, x, done], i) => (
                        <li key={t} className="flex gap-3">
                          <span className={`w-7 h-7 rounded-full grid place-items-center shrink-0 text-[14px] font-medium ${done ? "bg-bz-gold text-bz-on-gold" : "border border-bz-hero-line"}`}>{done ? <Check className="w-4 h-4" aria-label="Done" /> : i + 1}</span>
                          <div><p className="text-[16px] font-medium">{t}</p><p className="mt-1 text-[14px] text-bz-hero-muted">{x}</p></div>
                        </li>
                      ))}
                    </ol>
                    {!anyLinked && choices.length > 0 && <Button variant="gold" className="w-full sm:w-auto mt-6" onClick={() => setLink(choices[0])} data-testid="link-open">Link {choices.length === 1 ? `your ${venueName(choices[0])} account` : "an exchange"}</Button>}
                  </Hero>
                )}
                {d.enabled === false && <Card inset><p className="text-[14px]">Autopilot buys are paused for maintenance. Your plans are safe and will resume.</p></Card>}
                <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px] items-start">
                  <div className="space-y-4 min-w-0">
                    {plans.map((p) => <DcaPlanCard key={p.id} p={p} />)}
                    <Card>
                      <Label>{plans.length ? "Add another autopilot" : "Start an autopilot"}</Label>
                      {anyLinked ? <NewPlan d={{ ...d, venues }} />
                        : <p className="text-[15px] text-bz-muted" data-testid="dca-needs-link">You can set this up once {choices.length === 1 ? `your ${venueName(choices[0])} account is` : "an exchange is"} linked. Your coins always stay in your own account.</p>}
                    </Card>
                  </div>
                  <Card>
                    <Label>Your exchanges</Label>
                    <ul className="divide-y divide-bz-line">{venues.map((v) => <VenueRow key={v.venue} v={v} onLink={setLink} need={plans.filter((p) => p.venue === v.venue && p.status === "active").reduce((s, p) => s + (Number(p.amount_inr) || 0), 0)} />)}</ul>
                    {!choices.length && <p className="text-[14px] text-bz-muted mt-3">Linking an exchange is paused right now. Your plans are safe.</p>}
                  </Card>
                </div>
                <p className="text-[12px] text-bz-muted">Buys run at about 10 am IST. Keep enough USDT in your exchange (on KuCoin, in the Trading account); if it's short we skip that buy and tell you in your inbox. Crypto is unregulated in India and volatile; 30% tax and 1% TDS apply.</p>
              </>
            );
          }}
        </Loadable>
        <LinkSheet open={!!link} initialVenue={link} choices={(q.data?.venues || []).filter(offered).map((v) => v.venue)} onClose={() => setLink(null)} />
      </div>
    </Gate>
  );
}

// /app/xray — Coin X-Ray full page: checker, usage line, history.
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { ago } from "@/lib/format";
import XrayBox from "../components/Xray";
import { Card, Chip, ErrorCard, Label, PageHeader, Skeleton } from "../components/ui";
import { Gate, UsageLine, XRAY } from "../components/common";

const KIND = { coin: "Coin", link: "Link", message: "Message" };

// What we look at, for a member who hasn't checked anything yet.
const LOOKS = [["Coin", "Who made it, who holds it, whether you can sell it, and its trading pool."],
  ["Link", "Whether the site is known, how new it is, and tricks in the address."],
  ["Message", "Promises of fixed returns, pressure to hurry, and requests for keys or money."]];

function HistoryList({ onAgain }) {
  const [all, setAll] = useState(false);
  const q = useQuery({ queryKey: ["xray-history"], queryFn: async () => (await api.get("/xray/history")).data });
  if (q.isLoading) return <Card><Skeleton lines={3} /></Card>;
  if (q.isError) return <ErrorCard error={q.error} onRetry={() => q.refetch()} what="your checks" />;
  const items = q.data?.items || [];
  if (!items.length) {
    return (
      <Card>
        <Label>What we look at</Label>
        <dl className="space-y-3.5">{LOOKS.map(([t, d]) => <div key={t}><dt className="text-[15px] font-medium">{t}</dt><dd className="text-[14px] text-bz-muted mt-0.5">{d}</dd></div>)}</dl>
        <p className="mt-4 pt-4 border-t border-bz-line text-[13px] text-bz-muted">Your checks will be listed here so you can look back at them.</p>
      </Card>
    );
  }
  const bad = items.filter((h) => ["risky", "likely_scam"].includes(h.label)).length;
  return (
    <Card>
      <Label className="mb-1">Your recent checks</Label>
      <p className="text-[13px] text-bz-muted mb-2">{bad ? `${bad} of ${items.length} came back risky or a likely scam` : "None came back risky"}</p>
      <ul className="divide-y divide-bz-line" data-testid="xray-history">
        {(all ? items : items.slice(0, 6)).map((h, i) => {
          const x = XRAY[h.label];
          return (
            <li key={`${h.at}-${i}`} className="py-3">
              <div className="flex items-start justify-between gap-3">
                <span className="min-w-0 text-[15px] font-medium break-words [overflow-wrap:anywhere] line-clamp-2">{h.query}</span>
                {x && <Chip tone={x.tone} className="shrink-0">{x.label}</Chip>}
              </div>
              <div className="flex items-center justify-between gap-3 text-[13px] text-bz-muted">
                <span>{[KIND[h.kind] || h.kind, h.score != null && `risk ${h.score}`, h.at && ago(h.at)].filter(Boolean).join(", ")}</span>
                <button type="button" onClick={() => onAgain(h.query)} className="min-h-[36px] font-medium hover:text-bz-ink shrink-0">Check again</button>
              </div>
            </li>
          );
        })}
      </ul>
      {items.length > 6 && <button type="button" onClick={() => setAll(!all)} aria-expanded={all} className="min-h-[40px] text-[14px] font-medium text-bz-muted hover:text-bz-ink">{all ? "Show fewer" : `Show all ${items.length}`}</button>}
    </Card>
  );
}

export default function XrayPage() {
  // Text from the top bar's quick check arrives in router state, not the URL, so a pasted tip never lands in
  // browser history or server logs. It is used once and cleared, so a reload doesn't spend another check.
  const location = useLocation();
  const navigate = useNavigate();
  const [seed, setSeed] = useState({ q: "", n: 0 });
  useEffect(() => {
    const incoming = String(location.state?.xray || "").slice(0, 500).trim();
    if (!incoming) return;
    setSeed((s) => ({ q: incoming, n: s.n + 1 }));
    navigate(location.pathname, { replace: true, state: null });
  }, [location.key]); // eslint-disable-line react-hooks/exhaustive-deps
  const { plan, refreshMe } = useAuth();
  const [checked, setChecked] = useState(false);     // after a check, the result shows the up-to-date usage line
  const header = <PageHeader title="Coin X-Ray" sub="Paste a coin name, contract address, link or a message you got. You get a plain answer in seconds." />;
  return (
    <Gate feature="xray" header={header}>
      <div className="space-y-5">
        {header}
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px] items-start">
        <div className="min-w-0">
          <XrayBox panel key={seed.n} initialQuery={seed.q} autoFocus={!seed.q} onDone={() => { setChecked(true); refreshMe(); }} />
          {!checked && <UsageLine usage={plan?.limits?.xray} what="checks" className="mt-3" />}
        </div>
        <HistoryList onAgain={(text) => { setSeed((s) => ({ q: text, n: s.n + 1 })); window.scrollTo({ top: 0 }); }} />
        </div>
      </div>
    </Gate>
  );
}

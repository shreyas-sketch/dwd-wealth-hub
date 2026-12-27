// /app/nft-games — NFT & Game Finder. Two tabs (?tab=games | nfts):
//   Games: crypto games to play and earn, each with its cost to start, how you earn, the game coin's price in rupees,
//          X-Ray of the coin and the site, and a step checklist (tick → POST). Below: 8 game coins picked for the
//          risk level of the member's plan (like the Airdrop Finder).
//   NFTs:  collections worth knowing, each with what holders get, a risk note and the floor in its coin and in rupees
//          (live from Magic Eden for Solana collections, else typed in by the team). Below: trending on Magic Eden.
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AlertTriangle, CheckSquare, ExternalLink, Gamepad2, Globe, Image as ImageIcon, Lightbulb, Monitor, ScanSearch, ShieldCheck, Smartphone, Square } from "lucide-react";
import { useFeature } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { ago, hdate, inr, inrPrice } from "@/lib/format";
import { Card, Chip, Disclaimer, Empty, Label, Loadable, Meter, PageHeader, Segmented } from "../components/ui";
import { CoinBadge, Gate, Move, XRAY } from "../components/common";

const START = {
  free: { label: "Free to start", tone: "bull" },
  nft: { label: "Needs an NFT to start", tone: "gold" },
  tokens: { label: "Needs tokens to start", tone: "gold" },
};
const PLATFORM = {
  phone: { label: "Phone", icon: Smartphone },
  computer: { label: "Computer", icon: Monitor },
  browser: { label: "Web browser", icon: Globe },
};
const ASCI = "Crypto products and NFTs are unregulated and can be highly risky. There may be no regulatory recourse for any loss from such transactions.";

// "Coin X-Ray: Looks safe · 22" / "Site X-Ray: Unknown site · 30"
function CheckChip({ what, x }) {
  const info = x && XRAY[x.label];
  if (!info) return null;
  return <Chip tone={info.tone}>{what} X-Ray: {info.label}{x.score != null ? ` · ${x.score}` : ""}</Chip>;
}

function Fact({ label, children }) {
  if (!children) return null;
  return <p className="text-[15px] mt-1.5"><b>{label}:</b> {children}</p>;
}

function RiskNote({ children }) {
  if (!children) return null;
  return (
    <p className="mt-3 flex items-start gap-2 rounded-bzbtn bg-bz-gold-tint px-3 py-2.5 text-[14px]">
      <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-bz-gold-deep" aria-hidden />
      <span><b>Risk:</b> {children}</span>
    </p>
  );
}

function OutLink({ href, children }) {
  if (!href) return null;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink min-h-[40px]">
      {children} <ExternalLink className="w-3.5 h-3.5" aria-hidden />
    </a>
  );
}

// One line on top (the list comes first on a phone); the full tips sit under the list.
function Never({ children }) {
  return <Card inset data-testid="nftgames-never"><p className="text-[14px]"><b>Never</b> {children}</p></Card>;
}

function Blocked({ show }) {
  if (!show) return null;
  return <p className="mt-3 text-[14px] text-bz-miss font-medium" data-testid="link-blocked">We removed the link: Coin X-Ray marks it as a likely scam. Do not open it from anywhere else either.</p>;
}

function Tips({ title, tips }) {
  if (!(tips || []).length) return null;
  return (
    <Card inset data-testid="nftgames-tips">
      <Label className="flex items-center gap-1.5"><Lightbulb className="w-3.5 h-3.5" aria-hidden /> {title}</Label>
      <ul className="space-y-1.5 text-[14px] list-disc pl-5">{tips.map((t, i) => <li key={i}>{t}</li>)}</ul>
    </Card>
  );
}

// ---- Games tab ---------------------------------------------------------------
function GameCard({ g }) {
  const qc = useQueryClient();
  const key = ["nftgames", "games"];
  const steps = g.steps || [];
  const done = new Set(g.done_steps || []);
  const start = START[g.start_cost] || START.free;
  const patch = (fn) => qc.setQueryData(key, (d) => d && ({ ...d, items: (d.items || []).map((x) => (x.id === g.id ? fn(x) : x)) }));
  const tick = async (stepId, on) => {
    // optimistic tick, then take the server's item
    patch((x) => ({ ...x, done_steps: on ? [...(x.done_steps || []), stepId] : (x.done_steps || []).filter((s) => s !== stepId) }));
    try {
      const { data } = await api.post(`/nftgames/games/${g.id}/steps/${stepId}`, { done: on });
      if (data?.id) patch((x) => ({ ...x, ...data }));
    } catch { qc.invalidateQueries({ queryKey: key }); }
  };
  return (
    <Card data-testid={`game-${g.id}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[18px] font-medium">{g.name}</h3>
          <p className="text-[13px] text-bz-muted">{[g.genre, g.chain].filter(Boolean).join(" · ")}</p>
        </div>
        <Chip tone={start.tone}>{start.label}</Chip>
      </div>
      <div className="flex flex-wrap gap-2 mt-3">
        {(g.platforms || []).map((p) => {
          const P = PLATFORM[p];
          if (!P) return null;
          return <Chip key={p}><P.icon className="w-3.5 h-3.5" aria-hidden />{P.label}</Chip>;
        })}
        {g.coin && <CheckChip what="Coin" x={g.xray_coin} />}
        {g.link_verified ? <Chip tone="bull">Verified official site</Chip> : <CheckChip what="Site" x={g.xray_site} />}
      </div>
      {g.coin && (
        <div className="mt-3 flex items-center justify-between gap-3 rounded-bzbtn border border-bz-line px-3.5 py-2.5" data-testid={`game-price-${g.id}`}>
          <span className="flex items-center gap-2.5 min-w-0">
            <CoinBadge symbol={g.coin} size={32} />
            <span className="min-w-0">
              <span className="block text-[13px] text-bz-muted">Game coin</span>
              <span className="block text-[15px] font-medium truncate">{g.coin}</span>
            </span>
          </span>
          {g.price ? (
            <span className="text-right">
              <span className="block font-bzdisplay text-[18px] font-medium leading-tight tabular">{inrPrice(g.price.inr)}</span>
              <span className="block text-[12px] text-bz-muted">today <Move v={g.price.change_24h} /></span>
            </span>
          ) : <span className="text-[13px] text-bz-muted">Price not available right now</span>}
        </div>
      )}
      <div className="mt-3">
        <Fact label="Cost to start">{g.cost_note || start.label}</Fact>
        <Fact label="How you earn">{g.earn}</Fact>
      </div>
      {g.description && <p className="text-[14px] text-bz-muted mt-1.5">{g.description}</p>}
      <RiskNote>{g.risk_note}</RiskNote>
      {steps.length > 0 && (
        <div className="mt-4">
          <div className="flex items-center justify-between mb-1.5"><Label className="mb-0">Steps to start</Label><span className="text-[12px] text-bz-muted tabular">{done.size} of {steps.length} done</span></div>
          <Meter value={(done.size / steps.length) * 100} className="mb-2" label="Steps done" />
          <ul className="divide-y divide-bz-line">
            {steps.map((s, i) => {
              const on = done.has(s.id);
              return (
                <li key={s.id}>
                  <button type="button" onClick={() => tick(s.id, !on)} aria-pressed={on} data-testid={`game-step-${g.id}-${s.id}`}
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
      <OutLink href={g.link}>Open the official site</OutLink>
      <Blocked show={g.link_blocked} />
    </Card>
  );
}

// A coin's size (market value) in rupees: ₹8,976 Cr · ₹42 L
const size = (v) => (v >= 1e7 ? `₹${Math.round(v / 1e7).toLocaleString("en-IN")} Cr` : `₹${Math.round(v / 1e5).toLocaleString("en-IN")} L`);

const TOKEN_RISK = {
  low: { label: "Lower risk", tone: "bull" },
  medium: { label: "Medium risk", tone: "gold" },
  high: { label: "Higher risk", tone: "bear" },
};

const LEVELS = [["safe", "Safe"], ["moderate", "Moderate"], ["aggressive", "Aggressive"]];

// 8 game coins for each risk level, no coin in two lists. Opens on the member's own plan; the switch shows the others.
function GameTokens({ t, rate }) {
  const navigate = useNavigate();
  const [lvl, setLvl] = useState(null);
  if (!t) return null;
  const me = t.plan_risk;
  const sets = t.sets || { [t.risk]: { picked: t.picked, items: t.items || [] } };
  const show = lvl || t.risk;
  const cur = sets[show] || { items: [] };
  if (!Object.values(sets).some((x) => (x.items || []).length)) return null;
  const own = me ? me.risk : null;
  return (
    <Card data-testid="game-tokens">
      <h2 className="font-bzdisplay text-[18px] font-medium leading-tight">8 game coins for each risk level</h2>
      {me ? (
        <div className="mt-2 rounded-bzcard border-2 border-bz-accent bg-bz-accent-tint px-4 py-3" data-testid="game-tokens-for-you">
          <p className="flex items-center gap-2 font-medium text-[15px]"><ShieldCheck className="w-5 h-5 text-bz-accent shrink-0" aria-hidden />Your plan is {me.name}</p>
          <p className="text-[14px] mt-1">Your plan{me.goal_name ? ` "${me.goal_name}"` : ""} is {me.name}, so we open on the {me.name} list. Change your risk level in <Link to="/app/plan" className="font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">My Crypto Plan</Link> and this changes with it.</p>
        </div>
      ) : (
        <p className="text-[14px] mt-2" data-testid="game-tokens-no-plan"><b>Make your crypto plan</b> and we'll open on the list that fits your risk level. <Link to="/app/plan" className="font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Make my plan</Link></p>
      )}
      <Segmented className="mt-3" label="Risk level" testid="game-tokens-level" value={show} onChange={setLvl}
        options={LEVELS.map(([v, l]) => ({ value: v, label: own === v ? `${l} (your plan)` : l }))} />
      <p className="text-[14px] mt-2" data-testid="game-tokens-picked"><b>{LEVELS.find(([v]) => v === show)?.[1]}:</b> {cur.picked}. No coin is in two lists.</p>
      <p className="text-[13px] text-bz-muted mt-1">Only coins of real crypto games and gaming networks, each on Binance or KuCoin. Prices from CoinGecko, in rupees. Almost every game coin is far below its high: X-Ray a coin before you buy it.</p>
      <ul className="mt-2 divide-y divide-bz-line" data-testid={`game-tokens-list-${show}`}>
        {(cur.items || []).map((c) => (
          <li key={c.symbol} className="flex items-center gap-3 py-3" data-testid={`game-token-${c.symbol}`}>
            <CoinBadge symbol={c.symbol} size={34} />
            <span className="min-w-0 flex-1">
              <span className="block text-[15px] font-medium truncate">{c.name || c.symbol} <span className="text-bz-muted font-normal">{c.symbol}</span></span>
              {c.what && <span className="block text-[12px] text-bz-muted truncate">{c.what}</span>}
              <span className="mt-1 flex flex-wrap gap-1.5">
                {TOKEN_RISK[c.risk] && <Chip tone={TOKEN_RISK[c.risk].tone}>{TOKEN_RISK[c.risk].label}</Chip>}
                {(c.venues || []).length > 0 && <Chip tone="muted">On {c.venues.join(" and ")}</Chip>}
              </span>
              <span className="block text-[12px] text-bz-muted mt-1">
                {c.market_cap_usd && rate ? `Size ${size(c.market_cap_usd * rate)}` : ""}
                {c.from_high_pct != null ? `${c.market_cap_usd && rate ? " · " : ""}${Math.abs(c.from_high_pct)}% below its high` : ""}
              </span>
            </span>
            <span className="text-right shrink-0">
              <span className="block text-[15px] font-medium tabular">{inrPrice(c.inr)}</span>
              <Move v={c.change_24h} className="text-[12px]" />
            </span>
            <button type="button" onClick={() => navigate("/app/xray", { state: { xray: c.symbol } })} aria-label={`X-Ray ${c.symbol}`} title="X-Ray this coin"
              className="w-10 h-10 grid place-items-center rounded-full border border-bz-line text-bz-muted hover:text-bz-ink hover:bg-bz-inset shrink-0">
              <ScanSearch className="w-[18px] h-[18px]" strokeWidth={1.75} aria-hidden />
            </button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function GamesTab({ q }) {
  return (
    <Loadable q={q} what="games" lines={6}>
      {(d) => (
        <div className="space-y-4">
          <Never>give a game your seed phrase or private key. Use a separate wallet that holds only what the game needs.</Never>
          {(d.items || []).length
            ? <div className="grid gap-3 md:grid-cols-2 items-start">{d.items.map((g) => <GameCard key={g.id} g={g} />)}</div>
            : <Empty icon={Gamepad2} title="No games listed right now" sub="Our team adds games after checking them. Look again soon." />}
          <Tips title="Stay safe with crypto games" tips={d.tips} />
          <GameTokens t={d.game_tokens} rate={d.usd_inr} />
        </div>
      )}
    </Loadable>
  );
}

// ---- NFTs tab ----------------------------------------------------------------
const amount = (v) => (v == null ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: Number(v) >= 100 ? 0 : Number(v) >= 1 ? 2 : 4 }));

function Floor({ f }) {
  if (!f) return <p className="mt-3 text-[14px] text-bz-muted">Floor price: see today's price on the marketplace.</p>;
  const live = f.source === "magiceden";
  const meta = live
    ? ["Live from Magic Eden", f.listed != null ? `${Number(f.listed).toLocaleString("en-IN")} on sale` : null,
      f.volume_7d ? `${amount(f.volume_7d)} SOL traded this week` : null].filter(Boolean).join(" · ")
    : `Typed in by our team${f.as_of ? ` on ${hdate(f.as_of)}` : ""}. Check today's price on the marketplace.`;
  return (
    <div className="mt-3 rounded-bzbtn border border-bz-line px-3.5 py-2.5" data-testid="nft-floor">
      <div className="text-[13px] text-bz-muted">Lowest price to buy one (the floor)</div>
      <div className="flex flex-wrap items-baseline gap-x-2.5 mt-0.5">
        <span className="font-bzdisplay text-[18px] font-medium leading-tight tabular">{amount(f.amount)} {f.unit}</span>
        {f.inr != null && <span className="text-[15px] font-medium text-bz-muted tabular">about {inr(f.inr)}</span>}
      </div>
      <div className="text-[12px] text-bz-muted mt-0.5">{meta}</div>
    </div>
  );
}

// A collection's own risk, from how it trades on Magic Eden (not the link check, which every marketplace link passes).
const NFT_RISK = {
  low: { label: "Lower risk: trades often", tone: "bull" },
  medium: { label: "Medium risk", tone: "gold" },
  high: { label: "Higher risk: few buyers", tone: "bear" },
};

function Rating({ r }) {
  if (!r) return <Chip tone="muted">Risk not rated: no live sales data</Chip>;
  const k = NFT_RISK[r.risk];
  return k ? <Chip tone={k.tone}>{k.label}</Chip> : null;
}

// ₹28 L · ₹3.7 Cr · ₹38,500
const lakhs = (v) => (v >= 1e7 ? `₹${(v / 1e7).toFixed(1)} Cr` : v >= 1e5 ? `₹${(v / 1e5).toFixed(1)} L` : inr(v));

function ratingLine(r) {
  if (!r) return null;
  const w = r.weeks_of_listings;
  const weeks = w == null ? null : w < 1 ? "under a week" : `about ${Math.round(w)} week${Math.round(w) === 1 ? "" : "s"}`;
  return [
    `About ${Number(r.sold_week).toLocaleString("en-IN")} sold this week`,
    r.volume_7d_inr ? `${lakhs(r.volume_7d_inr)} traded` : null,
    weeks ? `${Number(r.listed).toLocaleString("en-IN")} on sale: ${weeks} of sales` : null,
  ].filter(Boolean).join(" · ");
}

function CollectionCard({ c }) {
  const x = c.xray && XRAY[c.xray.label];
  // The link check only says whether the link is a real marketplace. A good one is a plain "checked" chip, not a score.
  const linkOk = c.xray?.label === "safe";
  return (
    <Card data-testid={`nft-${c.id}`}>
      <h3 className="text-[18px] font-medium">{c.name}</h3>
      <p className="text-[13px] text-bz-muted">{[c.chain, c.marketplace !== "other" ? `on ${c.marketplace_name}` : null].filter(Boolean).join(" · ")}</p>
      <div className="flex flex-wrap gap-2 mt-3" data-testid="nft-rating">
        <Rating r={c.rating} />
        {linkOk ? <Chip tone="muted">Link checked: real {c.marketplace !== "other" ? c.marketplace_name : "marketplace"} page</Chip>
          : x && <Chip tone={x.tone}>Link X-Ray: {x.label}{c.xray.score != null ? ` · ${c.xray.score}` : ""}</Chip>}
      </div>
      {c.rating && <p className="text-[13px] text-bz-muted mt-1.5">{ratingLine(c.rating)}</p>}
      <Floor f={c.floor} />
      <div className="mt-3"><Fact label="What holders get">{c.holders_get}</Fact></div>
      {c.description && <p className="text-[14px] text-bz-muted mt-1.5">{c.description}</p>}
      <RiskNote>{c.risk_note}</RiskNote>
      <OutLink href={c.link}>Open on {c.marketplace !== "other" ? c.marketplace_name : "the marketplace"}</OutLink>
      <Blocked show={c.link_blocked} />
    </Card>
  );
}

function Trending({ rows }) {
  if (!(rows || []).length) return null;
  return (
    <Card data-testid="nft-trending">
      <h2 className="font-bzdisplay text-[18px] font-medium leading-tight">Trending on Magic Eden today</h2>
      <p className="text-[14px] text-bz-muted mt-1">The collections people are trading most today. Trending does not mean safe, and we have not checked these.</p>
      <ul className="mt-3 divide-y divide-bz-line">
        {rows.map((t, i) => (
          <li key={t.symbol}>
            <a href={t.link} target="_blank" rel="noopener noreferrer" className="flex items-center gap-3 py-2.5 min-h-[52px] hover:bg-bz-inset">
              <span className="w-5 text-[13px] text-bz-muted tabular text-right shrink-0">{i + 1}</span>
              <span className="min-w-0 flex-1 text-[15px] font-medium truncate">{t.name}</span>
              <span className="text-right shrink-0">
                <span className="block text-[15px] font-medium tabular">{amount(t.floor_sol)} SOL</span>
                {t.floor_inr != null && <span className="block text-[12px] text-bz-muted tabular">about {inr(t.floor_inr)}</span>}
              </span>
              <ExternalLink className="w-3.5 h-3.5 text-bz-muted shrink-0" aria-hidden />
            </a>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function NftsTab({ q }) {
  return (
    <Loadable q={q} what="NFT collections" lines={6}>
      {(d) => (
        <div className="space-y-4">
          <Never>open a "free mint" link from a DM or a group. Open the marketplace yourself and check the collection's verified mark.</Never>
          {d.magic_eden === "off" && (
            <Card inset data-testid="magiceden-off"><p className="text-[14px]">Live prices from Magic Eden are switched off right now. The floor prices below are the ones our team typed in.</p></Card>
          )}
          {(d.items || []).length
            ? <div className="grid gap-3 md:grid-cols-2 items-start">{d.items.map((c) => <CollectionCard key={c.id} c={c} />)}</div>
            : <Empty icon={ImageIcon} title="No collections listed right now" sub="Our team adds collections after checking them. Look again soon." />}
          <Tips title="Stay safe with NFTs" tips={d.tips} />
          <Trending rows={d.trending} />
          {d.as_of && <p className="text-[13px] text-bz-muted">Updated {ago(d.as_of)}. Rupee prices use today's dollar rate of {inr(d.usd_inr, 2)}.</p>}
        </div>
      )}
    </Loadable>
  );
}

export default function NftGames() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "nfts" ? "nfts" : "games";
  const can = useFeature("nftgames");
  const games = useQuery({ queryKey: ["nftgames", "games"], queryFn: async () => (await api.get("/nftgames/games")).data, enabled: can && tab === "games", staleTime: 60_000 });
  const nfts = useQuery({ queryKey: ["nftgames", "nfts"], queryFn: async () => (await api.get("/nftgames/nfts")).data, enabled: can && tab === "nfts", staleTime: 60_000 });
  const header = <PageHeader title="NFT & Game Finder" sub="Crypto games you can play to earn, and NFT collections worth knowing. Each one is checked with Coin X-Ray, and every price is in rupees." />;
  return (
    <Gate feature="nftgames" header={header}>
      <div className="space-y-4">
        {header}
        <Segmented label="Games or NFTs" testid="nftgames-tab" value={tab} onChange={(v) => setParams(v === "nfts" ? { tab: "nfts" } : {}, { replace: true })}
          options={[{ value: "games", label: "Games" }, { value: "nfts", label: "NFTs" }]} className="max-w-[420px]" />
        {tab === "games" ? <GamesTab q={games} /> : <NftsTab q={nfts} />}
        <Disclaimer text={`This is for learning, not advice to play or buy. ${ASCI}`} />
      </div>
    </Gate>
  );
}

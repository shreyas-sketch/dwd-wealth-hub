// Admin › NFT & Games: the two lists behind the NFT & Game Finder. Games (with the same step editor as Airdrops) and
// NFT collections. Each entry is X-Rayed when it is saved and again every morning. When a list is empty, a button
// loads the starter list so the member screens are not blank.
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, apiError } from "@/lib/api";
import { Button, Card, Chip, Field, Input, Segmented, Select } from "../components/ui";
import { XrayChip } from "../components/common";
import { StepsEditor, newRow } from "./Airdrops";
import { asList, CrudPage, textareaCls, useAdmin } from "./shared";

const PLATFORMS = [["phone", "Phone"], ["computer", "Computer"], ["browser", "Web browser"]];
const START = { free: "Free to start", nft: "Needs an NFT", tokens: "Needs tokens" };
const MARKET = { magiceden: "Magic Eden", opensea: "OpenSea", tensor: "Tensor", other: "Other" };
const linkOk = (v) => !v || /^https?:\/\//.test(v.trim());
const t = (v) => (v || "").trim();

// ---- games -------------------------------------------------------------------
const blankGame = { name: "", chain: "", genre: "", platforms: [], start_cost: "free", cost_note: "", earn: "", coin: "", link: "",
  description: "", risk_note: "", status: "live", steps: [] };

function GameForm({ value: v, onChange }) {
  const set = (k) => (e) => onChange({ ...v, [k]: e.target.value });
  const toggle = (p) => onChange({ ...v, platforms: v.platforms.includes(p) ? v.platforms.filter((x) => x !== p) : [...v.platforms, p] });
  return (
    <div className="space-y-3">
      <Field label="Name"><Input value={v.name} onChange={set("name")} data-testid="game-name" /></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Type of game"><Input value={v.genre} onChange={set("genre")} placeholder="Farming, card battles…" /></Field>
        <Field label="Chain"><Input value={v.chain} onChange={set("chain")} placeholder="Ronin, Solana…" /></Field>
      </div>
      <div>
        <span className="text-[14px] font-semibold text-bz-muted">Where it runs</span>
        <div className="flex flex-wrap gap-x-5 gap-y-2 mt-1.5">
          {PLATFORMS.map(([k, label]) => (
            <label key={k} className="inline-flex items-center gap-2 text-[15px] min-h-[40px]">
              <input type="checkbox" className="w-5 h-5" checked={v.platforms.includes(k)} onChange={() => toggle(k)} data-testid={`game-platform-${k}`} /> {label}
            </label>
          ))}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Cost to start">
          <Select value={v.start_cost} onChange={set("start_cost")}>
            <option value="free">Free to start</option><option value="nft">Needs an NFT</option><option value="tokens">Needs tokens</option>
          </Select>
        </Field>
        <Field label="Game coin" hint="Its rupee price is shown live."><Input value={v.coin} onChange={set("coin")} placeholder="PIXEL" /></Field>
      </div>
      <Field label="Cost in one line"><Input value={v.cost_note} onChange={set("cost_note")} placeholder="e.g. Free to play. Land NFTs are optional." /></Field>
      <Field label="How you earn"><textarea className={textareaCls} rows={2} value={v.earn} onChange={set("earn")} /></Field>
      <Field label="Official site" hint="The coin and this site are X-Rayed when you save. A site that is the coin's own website shows as verified.">
        <Input type="url" value={v.link} onChange={set("link")} placeholder="https://" />
      </Field>
      <Field label="Description"><textarea className={textareaCls} rows={2} value={v.description} onChange={set("description")} /></Field>
      <Field label="Risk note" hint="Shown in a yellow box on the card."><textarea className={textareaCls} rows={2} value={v.risk_note} onChange={set("risk_note")} /></Field>
      <Field label="Status"><Select value={v.status} onChange={set("status")}><option value="live">Shown to members</option><option value="hidden">Hidden</option></Select></Field>
      <StepsEditor rows={v.steps} onChange={(steps) => onChange({ ...v, steps })} />
    </div>
  );
}

function Games() {
  return (
    <CrudPage path="games" title="game" blank={blankGame} Form={GameForm} empty="No games yet."
      toForm={(r) => ({ ...blankGame, ...Object.fromEntries(Object.keys(blankGame).map((k) => [k, r[k] ?? blankGame[k]])),
        steps: (r.steps || []).map((s) => newRow(s.text, s.id)) })}
      toBody={(v) => ({ name: t(v.name), chain: t(v.chain), genre: t(v.genre), platforms: v.platforms, start_cost: v.start_cost,
        cost_note: t(v.cost_note), earn: t(v.earn), coin: t(v.coin), link: t(v.link), description: t(v.description),
        risk_note: t(v.risk_note), status: v.status,
        steps: v.steps.map((s) => ({ ...(s.id ? { id: s.id } : {}), text: s.text.trim() })).filter((s) => s.text) })}
      validate={(v) => (!t(v.name) ? "Name is required." : !linkOk(v.link) ? "The link must start with http:// or https://"
        : v.steps.filter((s) => s.text.trim()).length > 30 ? "Use at most 30 steps." : "")}
      cols={[
        { key: "name", label: "Name", render: (r) => <b>{r.name}</b> },
        { key: "coin", label: "Coin" },
        { key: "start_cost", label: "To start", render: (r) => START[r.start_cost] || r.start_cost },
        { key: "status", label: "Status", render: (r) => <Chip tone={r.status === "live" ? "bull" : "muted"}>{r.status === "live" ? "shown" : "hidden"}</Chip> },
        { key: "steps", label: "Steps", render: (r) => (r.steps || []).length, right: true },
        { key: "site", label: "Site", render: (r) => (r.link_verified ? <Chip tone="bull">Verified</Chip> : r.xray_site ? <XrayChip label={r.xray_site.label} score={r.xray_site.score} /> : "—") },
        { key: "xray_coin", label: "Coin check", render: (r) => (r.xray_coin ? <XrayChip label={r.xray_coin.label} score={r.xray_coin.score} /> : "—") },
      ]} />
  );
}

// ---- NFT collections ---------------------------------------------------------
const blankCol = { name: "", chain: "", marketplace: "magiceden", me_symbol: "", link: "", floor: "", floor_unit: "", holders_get: "",
  risk_note: "", description: "", status: "live" };

function CollectionForm({ value: v, onChange }) {
  const set = (k) => (e) => onChange({ ...v, [k]: e.target.value });
  return (
    <div className="space-y-3">
      <Field label="Name"><Input value={v.name} onChange={set("name")} data-testid="nft-name" /></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Chain"><Input value={v.chain} onChange={set("chain")} placeholder="Solana, Ethereum…" /></Field>
        <Field label="Marketplace">
          <Select value={v.marketplace} onChange={set("marketplace")}>
            {Object.entries(MARKET).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </Select>
        </Field>
      </div>
      <Field label="Magic Eden symbol" hint="Solana collections only. It is the last part of the collection's Magic Eden address: magiceden.io/marketplace/mad_lads → mad_lads. With it, the floor price is live.">
        <Input value={v.me_symbol} onChange={set("me_symbol")} placeholder="mad_lads" data-testid="nft-symbol" />
      </Field>
      <Field label="Link" hint="The collection's page on the marketplace. It is X-Rayed when you save. Leave empty to use its Magic Eden page.">
        <Input type="url" value={v.link} onChange={set("link")} placeholder="https://" />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Floor price (typed in)" hint="Shown when there is no live floor. Update it every week."><Input type="number" min="0" step="any" value={v.floor} onChange={set("floor")} placeholder="0.5" /></Field>
        <Field label="In which coin"><Input value={v.floor_unit} onChange={set("floor_unit")} placeholder="ETH" /></Field>
      </div>
      <Field label="What holders get"><textarea className={textareaCls} rows={2} value={v.holders_get} onChange={set("holders_get")} /></Field>
      <Field label="Risk note" hint="Shown in a yellow box on the card."><textarea className={textareaCls} rows={2} value={v.risk_note} onChange={set("risk_note")} /></Field>
      <Field label="Description"><textarea className={textareaCls} rows={2} value={v.description} onChange={set("description")} /></Field>
      <Field label="Status"><Select value={v.status} onChange={set("status")}><option value="live">Shown to members</option><option value="hidden">Hidden</option></Select></Field>
    </div>
  );
}

function Collections() {
  return (
    <CrudPage path="nft-collections" title="collection" blank={blankCol} Form={CollectionForm} empty="No collections yet."
      toForm={(r) => ({ ...blankCol, ...Object.fromEntries(Object.keys(blankCol).map((k) => [k, r[k] ?? blankCol[k]])) })}
      toBody={(v) => ({ name: t(v.name), chain: t(v.chain), marketplace: v.marketplace, me_symbol: t(v.me_symbol), link: t(v.link),
        floor: v.floor === "" || v.floor == null ? null : Number(v.floor), floor_unit: t(v.floor_unit),
        holders_get: t(v.holders_get), risk_note: t(v.risk_note), description: t(v.description), status: v.status })}
      validate={(v) => (!t(v.name) ? "Name is required." : !linkOk(v.link) ? "The link must start with http:// or https://"
        : v.floor !== "" && v.floor != null && !(Number(v.floor) >= 0) ? "The floor price must be a number." : "")}
      cols={[
        { key: "name", label: "Name", render: (r) => <b>{r.name}</b> },
        { key: "chain", label: "Chain" },
        { key: "marketplace", label: "Marketplace", render: (r) => MARKET[r.marketplace] || r.marketplace },
        { key: "floor", label: "Floor price", render: (r) => (r.me_symbol ? `Live (${r.me_symbol})` : r.floor ? `Typed: ${r.floor} ${r.floor_unit || ""}` : "—") },
        { key: "status", label: "Status", render: (r) => <Chip tone={r.status === "live" ? "bull" : "muted"}>{r.status === "live" ? "shown" : "hidden"}</Chip> },
        { key: "xray", label: "Link check", render: (r) => (r.xray ? <XrayChip label={r.xray.label} score={r.xray.score} /> : "—") },
      ]} />
  );
}

// Shown while a list is empty: one tap loads the starter list (a list with entries is never touched).
function Starter() {
  const qc = useQueryClient();
  const games = useAdmin("games");
  const cols = useAdmin("nft-collections");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const emptyGames = games.isSuccess && asList(games.data).length === 0;
  const emptyCols = cols.isSuccess && asList(cols.data).length === 0;
  if (!emptyGames && !emptyCols && !msg) return null;
  const load = async () => {
    setBusy(true); setMsg("");
    try {
      const { data } = await api.post("/admin/nftgames/starter");
      setMsg(`Added ${data.games} games and ${data.collections} collections. Read each one against the project's own site, then edit or delete.`);
      qc.invalidateQueries({ queryKey: ["admin", "games"] });
      qc.invalidateQueries({ queryKey: ["admin", "nft-collections"] });
    } catch (e) { setMsg(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Card inset data-testid="nftgames-starter">
      {(emptyGames || emptyCols) && (
        <div className="flex flex-col sm:flex-row sm:items-center gap-3">
          <p className="text-[14.5px] flex-1">
            {emptyGames && emptyCols ? "Both lists are empty, so members see a blank page." : emptyGames ? "The games list is empty." : "The collections list is empty."}{" "}
            Load the starter list (8 games, 10 collections), then check and edit each entry. A list that already has entries is not touched.
          </p>
          <Button variant="quiet" onClick={load} loading={busy} data-testid="nftgames-starter-load">Load the starter list</Button>
        </div>
      )}
      {msg && <p className="text-[14px] mt-2" role="status">{msg}</p>}
    </Card>
  );
}

export default function AdminNftGames() {
  const [tab, setTab] = useState("games");
  const cols = useAdmin("nft-collections");
  return (
    <div className="space-y-4">
      <Starter />
      <Segmented label="List" testid="admin-nftgames-tab" value={tab} onChange={setTab} className="max-w-[420px]"
        options={[{ value: "games", label: "Games" }, { value: "nfts", label: "NFT collections" }]} />
      {tab === "nfts" && cols.data?.magic_eden && cols.data.magic_eden !== "live" && (
        <p className="text-[13.5px] text-bz-muted" data-testid="admin-magiceden-mode">
          {cols.data.magic_eden === "off"
            ? "Magic Eden is switched off, so members see the floors typed in here. Switch it on in Features (Magic Eden live data)."
            : "Sample mode: the live floors members see are sample numbers, not Magic Eden's."}
        </p>
      )}
      {tab === "games" ? <Games /> : <Collections />}
    </div>
  );
}

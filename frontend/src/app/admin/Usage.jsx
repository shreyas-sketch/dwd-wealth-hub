// Admin › Feature usage: out of all members, how many opened and how many used each feature (6 Dec).
// e.g. 90 members: 20 ran an X-Ray, 90 saved a plan. Click a feature to see who.
import { useState } from "react";
import { Card, Field, Input, Segmented } from "../components/ui";
import { AdminH, AdminLoadable, Kpi, KpiGrid, Table, dt, useAdmin } from "./shared";

// Calendar date in India (the backend reads these dates as IST days).
const iso = (d) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(d);
const daysAgo = (n) => iso(new Date(Date.now() - n * 86400000));
const n = (v) => Number(v || 0).toLocaleString("en-IN");

const PRESETS = [
  { value: "all", label: "All time" },
  { value: "today", label: "Today" },
  { value: "3", label: "Last 3 days" },
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "custom", label: "Pick dates" },
];

function rangeOf(preset, custom) {
  if (preset === "all") return {};
  if (preset === "today") return { start: iso(new Date()), end: iso(new Date()) };
  if (preset === "custom") return custom;
  return { start: daysAgo(Number(preset) - 1), end: iso(new Date()) };
}

// "20 · 22%" with a thin bar under it, so the table reads at a glance.
function Share({ count, pct }) {
  if (count == null) return <span className="text-bz-muted">—</span>;
  return (
    <span className="inline-block min-w-[110px] text-right">
      <span className="tabular font-semibold">{n(count)}</span>
      <span className="text-bz-muted tabular"> · {pct}%</span>
      <span className="block h-1.5 mt-1 rounded-full bg-bz-inset overflow-hidden" aria-hidden>
        <span className="block h-full bg-bz-accent" style={{ width: `${Math.min(100, pct || 0)}%` }} />
      </span>
    </span>
  );
}

function People({ feature, range }) {
  const q = useAdmin(`usage/${feature.key}`, range);
  return (
    <Card data-testid="usage-people">
      <AdminH>{feature.feature}: who opened or used it</AdminH>
      <AdminLoadable q={q} what="the list">
        {(d) => (
          <>
            <p className="text-[13px] text-bz-muted mb-2">{n(d.total)} members{d.total > (d.items || []).length ? `, first ${n(d.items.length)} shown` : ""}. Most uses first.</p>
            <Table rows={d.items} cols={[
              { key: "name", label: "Name", render: (r) => r.name || "—" },
              { key: "phone", label: "Phone" },
              { key: "uses", label: "Times used", right: true, render: (r) => (r.uses ? n(r.uses) : "Opened only") },
              { key: "last_used", label: "Last used", render: (r) => (r.last_used ? dt(r.last_used) : "—") },
            ]} empty="Nobody yet." />
          </>
        )}
      </AdminLoadable>
    </Card>
  );
}

export default function Usage() {
  const [preset, setPreset] = useState("all");
  const [custom, setCustom] = useState({ start: daysAgo(2), end: iso(new Date()) });
  const [pick, setPick] = useState(null);
  const range = rangeOf(preset, custom);
  const ok = preset !== "custom" || (custom.start && custom.end && custom.start <= custom.end);
  const q = useAdmin("usage", range, { enabled: !!ok });
  return (
    <div className="space-y-4">
      <Card>
        <Segmented options={PRESETS} value={preset} onChange={(v) => { setPreset(v); setPick(null); }} label="Time range" testid="usage-range" className="flex-wrap" />
        {preset === "custom" && (
          <div className="grid grid-cols-2 gap-3 max-w-[460px] mt-3">
            <Field label="From"><Input type="date" value={custom.start} onChange={(e) => setCustom({ ...custom, start: e.target.value })} data-testid="usage-start" /></Field>
            <Field label="To"><Input type="date" value={custom.end} onChange={(e) => setCustom({ ...custom, end: e.target.value })} data-testid="usage-end" /></Field>
          </div>
        )}
        {!ok && <p className="text-sm text-bz-miss mt-2">The start date must be on or before the end date (at most 3 months).</p>}
      </Card>
      {ok && (
        <AdminLoadable q={q} what="feature usage">
          {(d) => {
            const total = d.total_users || 0;
            const pct = (x) => (total ? Math.round((x / total) * 1000) / 10 : 0);
            return (
              <div className="space-y-4">
                <KpiGrid cols="grid-cols-1 sm:grid-cols-3">
                  <Kpi label="Members" value={n(total)} sub={preset === "all" ? "All member accounts" : "Accounts that existed by the end date"} />
                  <Kpi label="Did something" value={n(d.active_users)} tone="up" sub={`${pct(d.active_users)}% logged in or opened a feature`} />
                  <Kpi label="Did nothing" value={n(d.inactive_users)} tone="gold" sub={`${pct(d.inactive_users)}% of members`} />
                </KpiGrid>
                <Card data-testid="usage-table">
                  <AdminH>Out of {n(total)} members</AdminH>
                  <Table rows={(d.features || []).map((r) => ({ ...r, id: r.key }))} onRow={(r) => setPick(r)} cols={[
                    { key: "feature", label: "Feature", render: (r) => <span className="font-semibold">{r.feature}</span> },
                    { key: "opened", label: "Opened it", right: true, render: (r) => <Share count={r.opened} pct={r.opened_pct} /> },
                    { key: "used", label: "Used it", right: true, render: (r) => <Share count={r.used} pct={r.used_pct} /> },
                    { key: "used_label", label: "Used means", wrap: true, render: (r) => <span className="text-bz-muted">{r.used_label || "Opening is the use"}</span> },
                    { key: "uses", label: "Times used", right: true, render: (r) => (r.uses == null ? "—" : n(r.uses)) },
                  ]} />
                  <p className="text-[13px] text-bz-muted mt-3">{d.note} Click a feature to see who.</p>
                </Card>
                {pick && <People feature={pick} range={range} />}
              </div>
            );
          }}
        </AdminLoadable>
      )}
    </div>
  );
}

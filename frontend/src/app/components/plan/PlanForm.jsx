// Create / edit a crypto plan: goal name, target ₹, lump sum ₹, monthly ₹, years, risk.
import { useState } from "react";
import { Button, Field, Input, MoneyInput, Segmented } from "../ui";
import { SERIES } from "../chart";

export const RISKS = [
  { value: "safe", label: "Safe" },
  { value: "moderate", label: "Moderate" },
  { value: "aggressive", label: "Aggressive" },
];
// The four parts by risk level (same numbers as the server's PART_SPLITS). Moderate is the split Deepak teaches.
export const RISK_SPLIT = {
  safe: { base: 55, income: 38, trading: 5, meme: 2 },
  moderate: { base: 50, income: 35, trading: 10, meme: 5 },
  aggressive: { base: 45, income: 30, trading: 20, meme: 5 },
};
const RISK_NOTE = {
  safe: "More in Bitcoin and steady income, little in trading and meme coins. Smaller swings.",
  moderate: "The split Deepak teaches: 50 / 35 / 10 / 5.",
  aggressive: "More in trading and in Solana. Bigger swings both ways.",
};
const PART_NAME = { base: "coins", income: "DeFi and income", trading: "trading", meme: "meme" };

function SplitPreview({ risk }) {
  const sp = RISK_SPLIT[risk] || RISK_SPLIT.moderate;
  return (
    <div className="mt-2.5 rounded-bzbtn bg-bz-inset px-3 py-2.5" data-testid="plan-split-preview">
      <div className="h-2.5 rounded-full overflow-hidden flex" aria-hidden>
        {["base", "income", "trading", "meme"].map((k, i) => (
          <div key={k} style={{ width: `${sp[k]}%`, background: SERIES[i] }} className="h-full" />
        ))}
      </div>
      <p className="text-[13px] mt-2 tabular"><b>{sp.base}%</b> {PART_NAME.base} · <b>{sp.income}%</b> {PART_NAME.income} · <b>{sp.trading}%</b> {PART_NAME.trading} · <b>{sp.meme}%</b> {PART_NAME.meme}</p>
      <p className="text-[12.5px] text-bz-muted mt-0.5">{RISK_NOTE[risk]}</p>
    </div>
  );
}
const EMPTY = { goal_name: "", target_inr: 1000000, lump_sum_inr: 0, monthly_inr: 5000, years: 5, risk: "moderate" };

export default function PlanForm({ initial, onSubmit, onCancel, busy, error }) {
  const [f, setF] = useState(() => ({ ...EMPTY, ...(initial ? {
    goal_name: initial.goal_name || "", target_inr: initial.target_inr ?? EMPTY.target_inr, lump_sum_inr: initial.lump_sum_inr ?? 0,
    monthly_inr: initial.monthly_inr ?? EMPTY.monthly_inr, years: initial.years ?? 5, risk: initial.risk || "moderate",
  } : {}) }));
  const set = (k) => (v) => setF((s) => ({ ...s, [k]: v }));
  const valid = f.goal_name.trim() && Number(f.target_inr) > 0 && (Number(f.monthly_inr) > 0 || Number(f.lump_sum_inr) > 0) && Number(f.years) > 0;
  const submit = (e) => {
    e.preventDefault();
    if (!valid) return;
    onSubmit({
      goal_name: f.goal_name.trim(), target_inr: Number(f.target_inr) || 0, lump_sum_inr: Number(f.lump_sum_inr) || 0,
      monthly_inr: Number(f.monthly_inr) || 0, years: Number(f.years), risk: f.risk,
    });
  };
  return (
    <form onSubmit={submit} className="space-y-4" data-testid="plan-form">
      <Field label="What is the goal for?">
        <Input value={f.goal_name} onChange={(e) => set("goal_name")(e.target.value)} placeholder="e.g. Daughter's college, Retirement top-up" maxLength={80} data-testid="plan-goal" />
      </Field>
      <Field label="Target amount" hint="How much you want to have at the end.">
        <MoneyInput value={f.target_inr} onChange={set("target_inr")} data-testid="plan-target" />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="One-time amount now"><MoneyInput value={f.lump_sum_inr} onChange={set("lump_sum_inr")} data-testid="plan-lump" /></Field>
        <Field label="Every month"><MoneyInput value={f.monthly_inr} onChange={set("monthly_inr")} data-testid="plan-monthly" /></Field>
      </div>
      <Field label="For how many years">
        <Segmented options={[1, 3, 5, 7, 10].map((y) => ({ value: y, label: `${y}y` }))} value={Number(f.years)} onChange={set("years")} label="Years" testid="plan-years" />
      </Field>
      <Field label="How much risk can you take?">
        <Segmented options={RISKS} value={f.risk} onChange={set("risk")} label="Risk" testid="plan-risk" />
        <SplitPreview risk={f.risk} />
      </Field>
      {error && <p className="text-sm text-bz-miss" role="alert">{error}</p>}
      <div className="flex flex-col sm:flex-row gap-2">
        <Button type="submit" className="flex-1" loading={busy} disabled={!valid} data-testid="plan-save">{initial ? "Save changes" : "Make my plan"}</Button>
        {onCancel && <Button variant="secondary" onClick={onCancel}>Cancel</Button>}
      </div>
    </form>
  );
}

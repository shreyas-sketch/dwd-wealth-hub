// Mobile number with a country picker. India is the default. value = {country: "IN", phone: "as typed"}; the server
// checks and normalises the number (backend/accounts/phone.py).
import { ChevronDown } from "lucide-react";
import { COUNTRIES, countryByDial, dialOf } from "@/lib/countries";
import { inputCls } from "./ui";

export const EMPTY_PHONE = { country: "IN", phone: "" };
const digits = (s) => String(s || "").replace(/\D/g, "");

// Message for an obviously incomplete number, or "".
export function phoneError({ country, phone }) {
  const n = digits(phone).length;
  if (country === "IN" && !/^\s*(\+|00)/.test(phone)) return n < 10 ? "Enter your 10-digit mobile number." : "";
  return n < 5 ? "Enter your mobile number." : "";
}

export default function PhoneField({ value, onChange, id, autoFocus = false, large = false, testid = "phone" }) {
  // "+44 7400…" typed or pasted: pick the country from the code and keep the rest.
  const type = (phone) => {
    if (phone.trim().startsWith("+")) {
      const hit = countryByDial(digits(phone));
      if (hit) {
        const same = dialOf(value.country) === hit.dial;            // keep Canada when +1 is typed
        onChange({ country: same ? value.country : hit.iso, phone: digits(phone).slice(hit.dial.length) });
        return;
      }
    }
    onChange({ ...value, phone });
  };
  const size = large ? "h-14 text-[20px] font-semibold tracking-wide" : "";
  return (
    <div className="flex gap-2">
      <div className={`${inputCls} ${large ? "h-14 text-[19px]" : ""} relative !w-auto shrink-0 flex items-center gap-1 font-semibold text-bz-muted focus-within:border-bz-accent`}>
        <span aria-hidden>+{dialOf(value.country)}</span>
        <ChevronDown className="w-4 h-4" aria-hidden />
        <select value={value.country} onChange={(e) => onChange({ ...value, country: e.target.value })} aria-label="Country"
          autoComplete="off" data-testid={`${testid}-country`} className="absolute inset-0 w-full h-full opacity-0 cursor-pointer text-[16px] text-bz-ink bg-bz-card">
          {COUNTRIES.map((c) => <option key={c.iso} value={c.iso}>{c.name} (+{c.dial})</option>)}
        </select>
      </div>
      <input id={id} type="tel" inputMode="tel" autoComplete="tel" aria-label="Mobile number" autoFocus={autoFocus}
        placeholder={value.country === "IN" ? "98765 43210" : "Mobile number"} value={value.phone} maxLength={20}
        onChange={(e) => type(e.target.value)} data-testid={testid} className={`${inputCls} min-w-0 tabular ${size}`} />
    </div>
  );
}

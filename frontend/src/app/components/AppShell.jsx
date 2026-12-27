// Member app shell. Computer (≥1024px): compact sidebar with every tool on one screen. Tablet (768–1023px): icon
// rail with the main tools plus "All tools" (drawer). Both get a sticky top bar with the quick scam check.
// Phone: top bar with ☰ (drawer) and a bottom bar: Today, X-Ray, Verdicts, My Plan, Menu.
import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeftRight, Bell, CalendarDays, CandlestickChart, CreditCard, Gamepad2, Gift, Home, LayoutGrid, Layers, Lock, LogOut, Menu,
  MessageCircle, Newspaper, Radar, Repeat, ScanSearch, Scale, Shield, Target, User, X,
} from "lucide-react";
import { api } from "@/lib/api";
import { loginRedirect, useAuth } from "@/context/AuthContext";
import { ThemeToggle } from "@/context/ThemeContext";
import { captureAttribution, track } from "@/lib/attribution";
import { daysUntil, hdate } from "@/lib/format";
import brand from "@/brand";
import Logo, { LogoMark } from "./Logo";
import { PlanChip } from "./common";
import { Spinner } from "./ui";

export const NAV_MAIN = [
  { to: "/app", key: "today", label: "Today", sub: "Your day at a glance", icon: Home, end: true },
  { to: "/app/xray", key: "xray", label: "Coin X-Ray", sub: "Is this coin or tip a scam?", icon: ScanSearch, feature: "xray" },
  { to: "/app/verdicts", key: "verdicts", label: "Crypto Verdicts", sub: "Daily call on the top coins", icon: Scale, feature: "verdicts" },
  { to: "/app/plan", key: "plan", label: "My Crypto Plan", sub: "Goal plan + paper money", icon: Target, feature: "plan" },
  { to: "/app/airdrops", key: "airdrops", label: "Airdrop Finder", sub: "Free tokens, checked for scams", icon: Gift, feature: "airdrops" },
  { to: "/app/nft-games", key: "nftgames", label: "NFT & Game Finder", sub: "Games and NFTs, checked first", icon: Gamepad2, feature: "nftgames" },
  { to: "/app/autopilot", key: "autopilot", label: "SIP Autopilot", sub: "Auto-buy every week or month", icon: Repeat, feature: "autopilot" },
  { to: "/app/chart", key: "chart", label: "Chart Reader", sub: "Upload a chart, get a read", icon: CandlestickChart, feature: "chart" },
];
export const NAV_PRO = [
  { to: "/app/ask", key: "ask", label: `Ask ${brand.coach} AI`, sub: "Your crypto teacher, any time", icon: MessageCircle, feature: "ask" },
  { to: "/app/baskets", key: "baskets", label: "Baskets", sub: "Ready-made coin groups", icon: Layers, feature: "baskets" },
  { to: "/app/radar", key: "radar", label: "Early Coin Radar", sub: "New and trending coins", icon: Radar, feature: "radar" },
  { to: "/app/calendar", key: "calendar", label: "Events Calendar", sub: "Dates that move prices", icon: CalendarDays, feature: "calendar" },
  { to: "/app/p2p", key: "p2p", label: "P2P Rates", sub: "Best ₹ → USDT rates", icon: ArrowLeftRight, feature: "p2p" },
  { to: "/app/news", key: "news", label: "News Decoder", sub: "News in plain words", icon: Newspaper, feature: "news" },
];
const NAV_ACCOUNT = [
  { to: "/app/inbox", key: "inbox", label: "Inbox", sub: "Your alerts", icon: Bell },
  { to: "/app/plans", key: "plans", label: "Plans", sub: "Free, ₹2,000 and ₹5,000", icon: CreditCard },
  { to: "/app/account", key: "account", label: "Account", sub: "Profile, usage, theme", icon: User },
];
const BAR = [NAV_MAIN[0], NAV_MAIN[1], NAV_MAIN[2], NAV_MAIN[3]];
const RAIL = NAV_MAIN;

const iconBtn = "w-10 h-10 grid place-items-center rounded-full border border-bz-line text-bz-muted hover:text-bz-ink hover:bg-bz-inset";

// Three densities of the same item:
//   "full"    phone/tablet drawer: label + one-line description (room to explain each tool to a beginner)
//   "compact" computer sidebar: one line, so all 17 items fit a 900px-tall screen without scrolling
//   "rail"    tablet icon rail: icon only; the name shows on hover/focus and is the accessible name
function NavItem({ item, onGo, locked, badge, density = "full" }) {
  const { to, key, label, sub, icon: Icon, end } = item;
  if (density === "rail") {
    return (
      <NavLink to={to} end={end} onClick={onGo} data-testid={`rail-${key}`} aria-label={locked ? `${label} (not on your plan)` : label}
        className={({ isActive }) => `group relative w-12 h-12 grid place-items-center rounded-[14px] ${isActive ? "bg-bz-card border border-bz-line text-bz-gold" : "text-bz-muted hover:text-bz-ink hover:bg-bz-inset"}`}>
        <Icon className="w-5 h-5" strokeWidth={1.75} aria-hidden />
        {locked && <Lock className="absolute bottom-1.5 right-1.5 w-2.5 h-2.5" aria-hidden />}
        <span role="tooltip" className="pointer-events-none absolute left-[calc(100%+10px)] top-1/2 -translate-y-1/2 whitespace-nowrap rounded-[8px] bg-bz-btn text-bz-on-btn text-[13px] font-semibold px-2.5 py-1 opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 z-50">{label}</span>
      </NavLink>
    );
  }
  const compact = density === "compact";
  return (
    <NavLink to={to} end={end} onClick={onGo} data-testid={`nav-${key}`} title={compact ? sub : undefined}
      className={({ isActive }) => `relative flex items-center gap-3 px-3 rounded-[10px] ${compact ? "py-1.5 min-h-[38px]" : "py-2.5 min-h-[48px]"} ${isActive ? "bg-bz-card border border-bz-line" : "border border-transparent hover:bg-bz-inset"}`}>
      {({ isActive }) => (
        <>
          {isActive && <span aria-hidden className="absolute -left-px top-2 bottom-2 w-[3px] rounded-r-full bg-bz-gold" />}
          <Icon className={`w-[18px] h-[18px] shrink-0 ${isActive ? "text-bz-gold" : "text-bz-muted"}`} strokeWidth={1.75} aria-hidden />
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-1.5 text-[15px] font-semibold leading-tight">
              <span className={`truncate ${isActive ? "text-bz-ink" : "text-bz-muted"}`}>{label}</span>
              {locked && <Lock className="w-3 h-3 shrink-0 text-bz-muted" aria-label="Locked on your plan" />}
            </span>
            {!compact && <span className="block text-[13px] text-bz-muted truncate leading-snug">{sub}</span>}
          </span>
          {badge ? <span className="min-w-[20px] h-5 px-1.5 rounded-full bg-bz-gold text-[#1b1f4a] text-[12px] font-bold grid place-items-center">{badge}</span> : null}
        </>
      )}
    </NavLink>
  );
}

function GroupLabel({ children, compact }) {
  return <div className={`px-3 ${compact ? "pt-4" : "pt-5"} pb-1 text-[13px] font-semibold text-bz-muted`}>{children}</div>;
}

function useNavState(user, plan) {
  const feat = plan?.features || {};
  const admin = user?.role === "admin";
  return { admin, locked: (i) => i.feature && !admin && !feat[i.feature] };
}

function initialOf(user) {
  return (user?.name || user?.phone || "?").replace(/^\+(91)?/, "").slice(0, 1).toUpperCase();
}

function MenuBody({ onGo, user, plan, unread, onLogout, density = "full" }) {
  const { admin, locked } = useNavState(user, plan);
  const compact = density === "compact";
  const trialDays = plan?.source === "trial" ? daysUntil(plan?.trial_ends_at) : null;
  return (
    <div className="flex flex-col h-full min-h-0">
      <Link to="/app" onClick={onGo} className={`px-2 ${onGo ? "mr-12" : ""}`} aria-label={`${brand.name} home`}><Logo /></Link>
      <div className="mt-4 px-2 flex flex-wrap items-center gap-x-2 gap-y-1">
        <Link to="/app/plans" onClick={onGo} aria-label="Plans" title="See plans" className="rounded-full"><PlanChip plan={plan} /></Link>
        {trialDays != null && <span className="text-[12px] font-semibold text-bz-gold-deep" data-testid="trial-left">Trial ends in {trialDays} day{trialDays === 1 ? "" : "s"}</span>}
        {plan?.source === "event" && plan?.event_pass_until && <span className="text-[12px] font-semibold text-bz-gold-deep" data-testid="event-pass">Every tool open until {hdate(new Date(new Date(plan.event_pass_until).getTime() - 1000).toISOString())}</span>}
      </div>
      <nav aria-label="Main" className="mt-3 flex flex-col gap-0.5 overflow-y-auto no-scrollbar -mx-1 px-1 pb-2 flex-1 min-h-0">
        {NAV_MAIN.map((i) => <NavItem key={i.to} item={i} onGo={onGo} locked={locked(i)} density={density} />)}
        <GroupLabel compact={compact}>On the ₹5,000 plan</GroupLabel>
        {NAV_PRO.map((i) => <NavItem key={i.to} item={i} onGo={onGo} locked={locked(i)} density={density} />)}
        {/* On a computer, Inbox is the bell in the top bar, Plans is the plan chip and Account is the profile row,
            so the sidebar fits a 900px-tall screen. The drawer lists them as well. */}
        {!compact && <GroupLabel>You</GroupLabel>}
        {!compact && NAV_ACCOUNT.map((i) => <NavItem key={i.to} item={i} onGo={onGo} badge={i.key === "inbox" ? unread : 0} density={density} />)}
        {admin && <NavItem item={{ to: "/admin", key: "admin", label: "Admin panel", sub: "Staff only", icon: Shield }} onGo={onGo} density={density} />}
      </nav>
      <div className="pt-3 border-t border-bz-line flex items-center gap-3 px-2">
        <Link to="/app/account" onClick={onGo} className="flex items-center gap-3 min-w-0 flex-1 rounded-[10px] hover:bg-bz-inset -m-1 p-1">
          <span className="w-9 h-9 shrink-0 rounded-full grid place-items-center font-bzdisplay text-[16px] font-bold bg-bz-btn text-bz-on-btn">{initialOf(user)}</span>
          <span className="min-w-0">
            <span className="block text-sm font-semibold truncate">{user?.name || user?.phone}</span>
            <span className="block text-[13px] text-bz-muted">Profile and usage</span>
          </span>
        </Link>
        <button type="button" onClick={onLogout} title="Log out" aria-label="Log out" data-testid="logout" className="w-10 h-10 grid place-items-center rounded-full text-bz-muted hover:text-bz-ink hover:bg-bz-inset shrink-0">
          <LogOut className="w-4 h-4" strokeWidth={1.6} />
        </button>
      </div>
    </div>
  );
}

// Tablet (768–1023px): the main tools as icons; "All tools" opens the drawer with every tool and its description.
function Rail({ user, plan, unread, onMore }) {
  const { locked } = useNavState(user, plan);
  return (
    <aside className="hidden md:flex lg:hidden flex-col items-center w-[76px] shrink-0 py-4 gap-1 sticky top-0 h-screen border-r border-bz-line bg-bz-panel">
      <Link to="/app" aria-label={`${brand.name} home`} className="mb-3 grid place-items-center w-12 h-12"><LogoMark size={32} /></Link>
      <nav aria-label="Main" className="flex flex-col items-center gap-1 flex-1 min-h-0 overflow-y-auto no-scrollbar">
        {RAIL.map((i) => <NavItem key={i.to} item={i} locked={locked(i)} density="rail" />)}
        <button type="button" onClick={onMore} data-testid="rail-more" aria-label="All tools"
          className="group relative w-12 h-12 grid place-items-center rounded-[14px] text-bz-muted hover:text-bz-ink hover:bg-bz-inset">
          <LayoutGrid className="w-5 h-5" strokeWidth={1.75} aria-hidden />
          <span role="tooltip" className="pointer-events-none absolute left-[calc(100%+10px)] top-1/2 -translate-y-1/2 whitespace-nowrap rounded-[8px] bg-bz-btn text-bz-on-btn text-[13px] font-semibold px-2.5 py-1 opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 z-50">All tools</span>
        </button>
      </nav>
      <Link to="/app/account" aria-label="Account" title={user?.name || user?.phone}
        className="mt-2 w-10 h-10 rounded-full grid place-items-center font-bzdisplay text-[16px] font-bold bg-bz-btn text-bz-on-btn relative">
        {initialOf(user)}
        {unread > 0 && <span className="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 rounded-full bg-bz-gold ring-2 ring-bz-panel" aria-hidden />}
      </Link>
    </aside>
  );
}

// The quick check: the product's first job (is this coin, link or tip a scam?) one step away on every page.
// The text goes to X-Ray in router state, never in the URL.
function QuickCheck() {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const submit = (e) => {
    e.preventDefault();
    const text = q.trim();
    if (!text) { navigate("/app/xray"); return; }
    navigate("/app/xray", { state: { xray: text } });
    setQ("");
  };
  return (
    <form onSubmit={submit} role="search" className="flex-1 min-w-0 max-w-[520px]" data-testid="quick-check">
      <label htmlFor="quick-check" className="sr-only">Check a coin, link or tip for scams</label>
      <div className="relative">
        <ScanSearch className="absolute left-3.5 top-1/2 -translate-y-1/2 w-[18px] h-[18px] text-bz-muted pointer-events-none" strokeWidth={1.75} aria-hidden />
        <input id="quick-check" value={q} onChange={(e) => setQ(e.target.value)} autoComplete="off" maxLength={500}
          placeholder="Check a coin, link or tip for scams"
          className="w-full h-10 rounded-full border border-bz-line bg-bz-card pl-10 pr-[84px] text-[15px] placeholder:text-bz-muted outline-none focus:border-bz-line-strong" />
        <button type="submit" className="absolute right-1 top-1 bottom-1 px-3.5 rounded-full bg-bz-btn text-bz-on-btn text-[13px] font-semibold hover:opacity-90">X-Ray it</button>
      </div>
    </form>
  );
}

// Redirects to /login when logged out (with ?next= unless the member logged out on purpose).
export function RequireAuth({ children }) {
  const { user, checking, signedOut } = useAuth();
  const { pathname, search } = useLocation();
  if (checking || user === null) return <div className="min-h-screen bg-bz-bg grid place-items-center"><Spinner /></div>;
  if (!user) return <Navigate to={loginRedirect("/login", signedOut, pathname + search)} replace />;
  return children;
}

export default function AppShell() {
  const { user, plan, logout } = useAuth();
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const [drawer, setDrawer] = useState(false);

  useEffect(() => { captureAttribution(search); }, [search]);
  useEffect(() => { track("page_view", { path: pathname }); setDrawer(false); window.scrollTo(0, 0); }, [pathname]);
  useEffect(() => {
    if (!drawer) return undefined;
    const onKey = (e) => { if (e.key === "Escape") setDrawer(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer]);

  const inbox = useQuery({ queryKey: ["inbox"], queryFn: async () => (await api.get("/inbox")).data, enabled: !!user, staleTime: 60_000 });
  const unread = inbox.data?.unread || 0;
  const menu = { user, plan, unread, onLogout: async () => { await logout(); navigate("/login", { replace: true }); } };

  return (
    <div className="min-h-screen flex bg-bz-bg font-bz text-bz-ink antialiased">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] focus:px-4 focus:py-2 focus:rounded-full focus:bg-bz-btn focus:text-bz-on-btn">Skip to content</a>
      <aside className="hidden lg:flex flex-col w-[248px] shrink-0 px-3 py-5 sticky top-0 h-screen border-r border-bz-line bg-bz-panel">
        <MenuBody {...menu} density="compact" />
      </aside>
      <Rail {...menu} onMore={() => setDrawer(true)} />

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-30 cz-bar border-b border-bz-line">
          <div className="flex items-center justify-between gap-3 px-4 md:px-8 lg:px-10 xl:px-14 h-16 max-w-[calc(1040px+7rem)] mx-auto">
            <div className="flex items-center gap-2 md:hidden min-w-0">
              <button type="button" aria-label="Open menu" data-testid="menu-open" onClick={() => setDrawer(true)} className={iconBtn}>
                <Menu className="w-5 h-5" strokeWidth={1.75} aria-hidden />
              </button>
              <Link to="/app" aria-label={`${brand.name} home`}><Logo word="hidden min-[380px]:inline" /></Link>
            </div>
            <div className="hidden md:flex flex-1 min-w-0"><QuickCheck /></div>
            <div className="flex items-center gap-2 shrink-0">
              <Link to="/app/inbox" aria-label={`Inbox${unread ? `, ${unread} unread` : ""}`} className={`${iconBtn} relative`} data-testid="topbar-inbox">
                <Bell className="w-[18px] h-[18px]" strokeWidth={1.75} aria-hidden />
                {unread > 0 && <span className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-bz-gold text-[#1b1f4a] text-[11px] font-bold grid place-items-center">{unread > 9 ? "9+" : unread}</span>}
              </Link>
              <ThemeToggle />
            </div>
          </div>
        </header>

        {drawer && (
          <div className="lg:hidden fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Menu">
            <button type="button" aria-label="Close menu" className="absolute inset-0 bg-bz-scrim" onClick={() => setDrawer(false)} />
            <div className="absolute left-0 top-0 bottom-0 w-[320px] max-w-[88vw] bg-bz-panel border-r border-bz-line px-4 pt-5 pb-[max(1rem,env(safe-area-inset-bottom))] shadow-xl flex flex-col">
              <button type="button" aria-label="Close menu" onClick={() => setDrawer(false)} className={`${iconBtn} absolute right-3 top-4`}>
                <X className="w-5 h-5" strokeWidth={1.75} aria-hidden />
              </button>
              <MenuBody {...menu} onGo={() => setDrawer(false)} />
            </div>
          </div>
        )}

        <main id="main" className="flex-1 px-4 md:px-8 lg:px-10 xl:px-14 pt-5 md:pt-8 pb-28 md:pb-16">
          <div className="max-w-[1040px] mx-auto">
            <Outlet />
          </div>
        </main>

        <nav aria-label="Quick" className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-bz-panel border-t border-bz-line pb-[env(safe-area-inset-bottom)]">
          <ul className="max-w-[600px] mx-auto grid grid-cols-5">
            {BAR.map(({ to, key, label, icon: Icon, end }) => (
              <li key={to}>
                <NavLink to={to} end={end} data-testid={`bar-${key}`}
                  className={({ isActive }) => `flex flex-col items-center gap-1 pt-2.5 pb-3 text-[11.5px] font-medium ${isActive ? "text-bz-ink" : "text-bz-muted hover:text-bz-ink"}`}>
                  {({ isActive }) => (<><Icon className={`w-5 h-5 ${isActive ? "text-bz-gold" : ""}`} strokeWidth={1.75} aria-hidden />{{ xray: "X-Ray", plan: "My Plan", verdicts: "Verdicts" }[key] || label}</>)}
                </NavLink>
              </li>
            ))}
            <li>
              <button type="button" onClick={() => setDrawer(true)} data-testid="bar-menu"
                className="w-full flex flex-col items-center gap-1 pt-2.5 pb-3 text-[11.5px] font-medium text-bz-muted hover:text-bz-ink relative">
                <Menu className="w-5 h-5" strokeWidth={1.75} aria-hidden />Menu
                {unread > 0 && <span className="absolute top-1.5 right-[calc(50%-18px)] w-2 h-2 rounded-full bg-bz-gold" aria-hidden />}
              </button>
            </li>
          </ul>
        </nav>
      </div>
    </div>
  );
}

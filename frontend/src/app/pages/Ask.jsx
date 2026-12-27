// /app/ask — Ask the coach AI: crash note, thread list with the goal under it, chat with collapsible sources and follow-ups.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BookOpen, MessageCircle, Plus, Send, ShieldAlert } from "lucide-react";
import { api, apiError } from "@/lib/api";
import { ago, inr } from "@/lib/format";
import brand from "@/brand";
import { Button, Card, Label, Meter, PageHeader, Sheet, Spinner } from "../components/ui";
import RichText from "../components/RichText";
import { Gate, LockCard, UsageLine } from "../components/common";

const STARTERS = [
  "What is staking?",
  "What is a Bitcoin halving and why does it matter?",
  "How much of my savings should be in crypto?",
  "How do I keep my coins safe on an exchange?",
  "What tax do I pay on crypto in India?",
  "What is a stablecoin like USDT?",
];
// Offered under the last answer. Each is a normal question in the same chat.
const FOLLOW_UPS = ["Explain that more simply", "Give me an example", "What are the risks?"];

const useCoach = () => useQuery({ queryKey: ["coach"], queryFn: async () => (await api.get("/ask/coach", { _silentGate: true })).data });

function GoalNote() {
  const g = useCoach().data?.goal;
  if (!g) return null;
  return (
    <Link to="/app/plan" className="block mt-3 pt-3 px-1 border-t border-bz-line" data-testid="coach-goal">
      <span className="block text-[13px] text-bz-muted">Your goal</span>
      <span className="block text-[15px] font-medium">{g.name}</span>
      <span className="flex justify-between text-[13px] mt-1.5"><span className="tabular">{inr(g.value_inr || 0)} of {inr(g.target_inr)}</span><span className="tabular font-medium">{Math.round(Number(g.pct) || 0)}%</span></span>
      <Meter value={g.pct} className="mt-1.5" label="Goal progress" />
    </Link>
  );
}

function CrashNote() {
  const c = useCoach().data?.crash;
  if (!c?.active) return null;
  return (
    <Card className="border-bz-miss bg-bz-miss-tint" data-testid="coach-crash">
      <div className="flex gap-2.5">
        <AlertTriangle className="w-5 h-5 text-bz-miss shrink-0 mt-0.5" aria-hidden />
        <div>
          <p className="font-medium">Market drop: Bitcoin {c.drawdown_pct != null ? `−${Math.abs(Number(c.drawdown_pct)).toFixed(0)}%` : "down sharply"}{c.level ? ` (past the ${c.level}% level)` : ""}</p>
          {c.note && <p className="text-[14px] mt-1">{c.note}</p>}
        </div>
      </div>
    </Card>
  );
}

function Sources({ sources }) {
  if (!sources?.length) return null;
  return (
    <details className="mt-2 group">
      <summary className="cursor-pointer inline-flex items-center gap-1.5 text-[12px] font-medium text-bz-muted py-1 select-none">
        <BookOpen className="w-3.5 h-3.5" aria-hidden /> {sources.length} source{sources.length === 1 ? "" : "s"} from {brand.coach}'s sessions
      </summary>
      <ul className="mt-1.5 space-y-2">
        {sources.map((s, i) => (
          <li key={i} className="rounded-bzbtn bg-bz-inset px-3 py-2">
            <p className="text-[13px] font-medium">{s.title}</p>
            {s.snippet && <p className="text-[12px] text-bz-muted mt-0.5 line-clamp-3">{s.snippet}</p>}
          </li>
        ))}
      </ul>
    </details>
  );
}

function Bubble({ m }) {
  if (m.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-[16px] rounded-br-[4px] bg-bz-btn text-bz-on-btn px-4 py-2.5 text-[15px] whitespace-pre-wrap">{m.text}</div>
      </div>
    );
  }
  if (m.refused) {
    return (
      <div className="max-w-[92%] rounded-[16px] rounded-bl-[4px] border border-bz-gold bg-bz-gold-tint px-4 py-3" data-testid="ask-refused">
        <div className="flex items-center gap-1.5 text-[12px] text-bz-gold-deep mb-1"><ShieldAlert className="w-3.5 h-3.5" aria-hidden /> Not a buy / sell call</div>
        <RichText text={m.text} className="text-[15px]" />
        <p className="text-[13px] mt-2">Try <Link to="/app/xray" className="font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Coin X-Ray</Link> or today's <Link to="/app/verdicts" className="font-medium text-bz-ink underline decoration-bz-gold decoration-2 underline-offset-4 hover:decoration-bz-ink">Verdicts</Link>.</p>
      </div>
    );
  }
  return (
    <div className="max-w-[92%]">
      <div className="rounded-[16px] rounded-bl-[4px] border border-bz-line bg-bz-card px-4 py-3 text-[15px] leading-relaxed" data-testid="ask-answer"><RichText text={m.text} /></div>
      <Sources sources={m.sources} />
    </div>
  );
}

function ThreadList({ threads, active, onPick, onNew }) {
  return (
    <div className="space-y-1">
      <Button variant="small" className="w-full mb-2" onClick={onNew} data-testid="ask-new"><Plus className="w-3.5 h-3.5" aria-hidden /> New chat</Button>
      {threads.length === 0 && <p className="text-[13px] text-bz-muted px-1">Your chats appear here.</p>}
      {threads.map((t) => (
        <button key={t.id} type="button" onClick={() => onPick(t.id)} aria-current={active === t.id ? "true" : undefined}
          className={`w-full text-left rounded-bzbtn px-3 py-2.5 min-h-[48px] ${active === t.id ? "bg-bz-inset" : "hover:bg-bz-inset"}`}>
          <span className="block text-[14px] font-medium truncate">{t.title || "Chat"}</span>
          {t.updated_at && <span className="block text-[12px] text-bz-muted">{ago(t.updated_at)}</span>}
        </button>
      ))}
    </div>
  );
}

function Chat() {
  const qc = useQueryClient();
  const threads = useQuery({ queryKey: ["ask-threads"], queryFn: async () => (await api.get("/ask/threads", { _silentGate: true })).data });
  const [tid, setTid] = useState(null);
  const [msgs, setMsgs] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [gate, setGate] = useState(null);
  const [usage, setUsage] = useState(null);
  const [listOpen, setListOpen] = useState(false);
  const [loadingThread, setLoadingThread] = useState(false);
  const endRef = useRef(null);
  const items = threads.data?.items || [];

  // Not on an empty chat: that scrolled the page down before anything was asked.
  useEffect(() => { if (msgs.length) endRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [msgs, busy]);
  const last = msgs[msgs.length - 1];

  const open = async (id) => {
    setListOpen(false); setErr(""); setGate(null);
    setTid(id); setMsgs([]); setLoadingThread(true);
    try { const { data } = await api.get(`/ask/threads/${id}`); setMsgs(data?.messages || []); }
    catch (e) { setErr(apiError(e)); } finally { setLoadingThread(false); }
  };
  const fresh = () => { setTid(null); setMsgs([]); setErr(""); setGate(null); setListOpen(false); };

  const send = async (q) => {
    const question = (q ?? text).trim();
    if (!question || busy) return;
    setErr(""); setGate(null); setText("");
    setMsgs((m) => [...m, { role: "user", text: question }]);
    setBusy(true);
    try {
      const { data } = await api.post("/ask", { question, ...(tid ? { thread_id: tid } : {}) }, { _silentGate: true });
      setMsgs((m) => [...m, { role: "assistant", text: data?.answer || "", sources: data?.sources || [], refused: !!data?.refused }]);
      if (data?.thread_id) setTid(data.thread_id);
      if (data?.usage) setUsage(data.usage);
      qc.invalidateQueries({ queryKey: ["ask-threads"] });
    } catch (e) {
      const d = e?.response?.data?.detail;
      if ((e?.response?.status === 402 || e?.response?.status === 403) && d) setGate(d);
      else setErr(apiError(e));
      setMsgs((m) => m.slice(0, -1));
      setText(question);
    } finally { setBusy(false); }
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[230px_minmax(0,1fr)] items-start">
      <aside className="hidden lg:block rounded-bzcard bg-bz-panel p-3 sticky top-4 max-h-[70vh] overflow-y-auto">
        <ThreadList threads={items} active={tid} onPick={open} onNew={fresh} />
        <GoalNote />
      </aside>
      <div className="rounded-bzcard bg-bz-panel flex flex-col lg:min-h-[60vh]">
        <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-bz-line">
          <span className="text-[14px] font-medium truncate">{tid ? items.find((t) => t.id === tid)?.title || "Chat" : "New chat"}</span>
          <div className="flex gap-2 lg:hidden">
            <Button variant="small" onClick={() => setListOpen(true)} data-testid="ask-threads">Chats</Button>
            <Button variant="small" onClick={fresh}><Plus className="w-3.5 h-3.5" aria-hidden /></Button>
          </div>
        </div>
        <div className="flex-1 px-3 sm:px-4 py-4 space-y-4 overflow-y-auto" aria-live="polite">
          {loadingThread && <Spinner label="Opening chat" />}
          {!loadingThread && msgs.length === 0 && (
            <div className="sm:py-4">
              <MessageCircle className="hidden sm:block w-8 h-8 text-bz-gold" strokeWidth={1.6} aria-hidden />
              <p className="hidden sm:block font-bzdisplay text-[18px] font-medium mt-2">Ask anything about crypto.</p>
              <p className="sm:hidden text-[14px] font-medium text-bz-muted">Tap a question or type your own below.</p>
              <p className="hidden sm:block text-[14px] text-bz-muted mt-1">Ask in your own words and get a plain answer. It won't tell you what to buy or sell; it will help you understand.</p>
              <div className="mt-2 sm:mt-4 grid gap-2 sm:grid-cols-2">
                {STARTERS.map((s, i) => (
                  <button key={s} type="button" onClick={() => send(s)} className={`${i > 3 ? "hidden sm:block " : ""}text-left rounded-bzbtn border border-bz-line bg-bz-card px-3.5 py-3 text-[14px] hover:border-bz-line-strong min-h-[48px]`}>{s}</button>
                ))}
              </div>
            </div>
          )}
          {msgs.map((m, i) => <Bubble key={i} m={m} />)}
          {last?.role === "assistant" && !last.refused && !busy && !gate && !loadingThread && (
            <div className="flex flex-wrap gap-2" data-testid="ask-follow-ups">
              {FOLLOW_UPS.map((f) => <button key={f} type="button" onClick={() => send(f)} className="min-h-[36px] rounded-full border border-bz-line px-3.5 py-1.5 text-[14px] hover:border-bz-line-strong">{f}</button>)}
            </div>
          )}
          {busy && <div className="flex items-center gap-2 text-bz-muted text-[14px]"><span className="flex gap-1" aria-hidden><span className="w-1.5 h-1.5 rounded-full bg-bz-gold animate-bounce" /><span className="w-1.5 h-1.5 rounded-full bg-bz-gold animate-bounce [animation-delay:120ms]" /><span className="w-1.5 h-1.5 rounded-full bg-bz-gold animate-bounce [animation-delay:240ms]" /></span>{brand.coach} AI is thinking</div>}
          {gate && <LockCard feature="ask" planNeeded={gate.plan_needed} kind={gate.code === "limit" ? "limit" : "locked"} used={gate.used} limit={gate.limit} msg={gate.msg} />}
          {err && <p className="text-sm text-bz-miss" role="alert">{err}</p>}
          <div ref={endRef} />
        </div>
        <form onSubmit={(e) => { e.preventDefault(); send(); }} className="border-t border-bz-line p-3 flex gap-2 items-end bg-bz-card rounded-b-bzcard">
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={1} placeholder="Type your question" data-testid="ask-input"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
            className="flex-1 min-h-[48px] max-h-40 resize-y rounded-bzbtn border border-bz-line-strong bg-bz-card px-3.5 py-3 text-[16px] outline-none focus:border-bz-ink" />
          <Button type="submit" className="!px-4" disabled={!text.trim() || busy} aria-label="Send" data-testid="ask-send"><Send className="w-4 h-4" aria-hidden /></Button>
        </form>
      </div>
      {usage && <UsageLine usage={usage} what="questions" className="lg:col-start-2" />}
      <Sheet open={listOpen} onClose={() => setListOpen(false)} title="Your chats">
        <ThreadList threads={items} active={tid} onPick={open} onNew={fresh} />
      </Sheet>
    </div>
  );
}

export default function Ask() {
  const header = <PageHeader title={`Ask ${brand.coach} AI`} sub={`Ask in your own words. Plain answers in ${brand.coach}'s teaching style, at any hour.`} />;
  return (
    <Gate feature="ask" header={header}>
      <div className="space-y-4">
        {header}
        <CrashNote />
        <Chat />
        <p className="text-[12px] text-bz-muted">AI answers can be wrong. This is education, not investment advice.</p>
      </div>
    </Gate>
  );
}

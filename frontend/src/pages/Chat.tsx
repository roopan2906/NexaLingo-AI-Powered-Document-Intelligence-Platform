import { Bot, ChevronDown, FileText, MessageSquarePlus, Send, Trash2, User as UserIcon } from "lucide-react";
import { FormEvent, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DocMultiSelect } from "../components/DocPicker";
import { CopyButton, ErrorNote, PageHeader, Spinner } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { useProcessedDocuments } from "../hooks/useDocuments";
import { api, errorMessage } from "../services/api";
import type { ChatMessage, ChatSession } from "../types";

const FALLBACK_SUGGESTIONS = ["What is the main objective of this document?", "What are the key findings?", "List the important dates.", "What challenges are mentioned?", "Summarize the conclusion.", "What is the total financial amount mentioned?"];

function Sources({ message }: { message: ChatMessage }) {
  const [open, setOpen] = useState(false);
  if (!message.sources.length) return null;
  return (
    <div className="mt-3">
      <button className="flex items-center gap-1 text-xs font-medium text-brand-700 dark:text-brand-300" onClick={() => setOpen(!open)} aria-expanded={open}>
        <ChevronDown className={`h-3.5 w-3.5 transition ${open ? "rotate-180" : ""}`} />{message.sources.length} source{message.sources.length > 1 ? "s" : ""}
      </button>
      {open && (
        <ul className="mt-2 space-y-2" aria-label="Sources">
          {message.sources.map((s, i) => (
            <li key={i} className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs dark:border-slate-700 dark:bg-ink-900">
              <p className="mb-1 flex flex-wrap items-center gap-1.5 font-medium text-slate-700 dark:text-slate-200"><FileText className="h-3.5 w-3.5" />{s.document_name}{s.page != null && <span className="badge bg-brand-50 text-brand-800 dark:bg-brand-900/40 dark:text-brand-200">Page {s.page}</span>}{s.section && <span className="text-slate-400">· {s.section}</span>}</p>
              <p className="leading-relaxed text-slate-600 dark:text-slate-400">“{s.excerpt}”</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Bubble({ m }: { m: ChatMessage }) {
  const mine = m.role === "user";
  return (
    <div className={`flex gap-3 ${mine ? "flex-row-reverse" : ""}`} data-testid={`msg-${m.role}`}>
      <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${mine ? "bg-slate-200 text-slate-600 dark:bg-ink-700 dark:text-slate-300" : "bg-brand-700 text-white"}`}>{mine ? <UserIcon className="h-4 w-4" /> : <Bot className="h-4 w-4" />}</div>
      <div className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${mine ? "rounded-tr-md bg-brand-700 text-white" : `rounded-tl-md border ${m.grounded === false ? "border-amber-200 bg-amber-50 dark:border-amber-500/30 dark:bg-amber-500/10" : "border-slate-200 bg-white dark:border-slate-700 dark:bg-ink-800"}`}`}>
        <p className="whitespace-pre-wrap">{m.content}</p>
        {!mine && (
          <>
            <Sources message={m} />
            <div className="mt-2 flex items-center gap-2 text-[11px] text-slate-400">
              <CopyButton text={m.content} label="Copy answer" />
              {m.engine && <span title="Answer engine">{m.engine}</span>}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export default function Chat() {
  const [params] = useSearchParams();
  const { notify } = useToast();
  const { docs, loading: docsLoading } = useProcessedDocuments();
  const [selected, setSelected] = useState<number[]>(params.get("doc") ? [Number(params.get("doc"))] : []);
  const [sessionId, setSessionId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [suggestions, setSuggestions] = useState<string[]>(FALLBACK_SUGGESTIONS);
  const endRef = useRef<HTMLDivElement>(null);

  const loadSessions = () => api.chatSessions().then(setSessions).catch(() => undefined);
  const openSession = async (id: number) => {
    try {
      const s = await api.chatSession(id);
      setSessionId(s.id); setMessages(s.messages); setSelected(s.document_ids);
    } catch (e) { setError(errorMessage(e)); }
  };
  useEffect(() => { void loadSessions(); api.suggestions().then((r) => setSuggestions(r.questions)).catch(() => undefined); const s = params.get("session"); if (s) void openSession(Number(s)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { endRef.current?.scrollIntoView?.({ behavior: "smooth" }); }, [messages, busy]);

  const send = async (text: string) => {
    const q = text.trim();
    if (!q || busy || !selected.length) return;
    setError(null); setBusy(true); setInput("");
    const optimistic: ChatMessage = { id: -Date.now(), role: "user", content: q, sources: [], grounded: null, engine: null, created_at: new Date().toISOString() };
    setMessages((m) => [...m, optimistic]);
    try {
      const res = await api.ask({ question: q, document_ids: selected, session_id: sessionId });
      setSessionId(res.session_id);
      setMessages((m) => [...m.filter((x) => x.id !== optimistic.id), res.user_message, res.assistant_message]);
      void loadSessions();
    } catch (e) {
      setMessages((m) => m.filter((x) => x.id !== optimistic.id));
      setInput(q);
      setError(errorMessage(e));
    } finally { setBusy(false); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void send(input); };
  const reset = () => { setSessionId(null); setMessages([]); setError(null); };
  const clear = async () => {
    if (!sessionId) return reset();
    if (!window.confirm("Clear this conversation? It will be deleted from your history.")) return;
    try { await api.deleteSession(sessionId); notify("success", "Conversation cleared."); reset(); void loadSessions(); } catch (e) { notify("error", errorMessage(e)); }
  };

  return (
    <>
      <PageHeader title="Chat with documents" description="Answers are generated from retrieved passages of the documents you select, with page references. If the answer isn't there, the assistant says so."
        actions={<><button className="btn-secondary" onClick={reset}><MessageSquarePlus className="h-4 w-4" />New chat</button><button className="btn-secondary" onClick={clear} disabled={!messages.length}><Trash2 className="h-4 w-4" />Clear conversation</button></>} />
      <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
        <aside className="space-y-4">
          <section className="card p-4" aria-label="Documents to chat with">
            <h2 className="mb-2 text-sm font-semibold">Documents</h2>
            {docsLoading ? <Spinner className="mx-auto my-4" /> : <DocMultiSelect docs={docs} selected={selected} onChange={setSelected} />}
            <p className="mt-2 text-xs text-slate-400">Select one or several documents.</p>
          </section>
          {sessions.length > 0 && (
            <section className="card p-4" aria-label="Chat history">
              <h2 className="mb-2 text-sm font-semibold">History</h2>
              <ul className="max-h-64 space-y-1 overflow-y-auto">
                {sessions.map((s) => <li key={s.id}><button onClick={() => openSession(s.id)} className={`w-full truncate rounded-lg px-2.5 py-1.5 text-left text-sm hover:bg-slate-100 dark:hover:bg-ink-700 ${s.id === sessionId ? "bg-brand-50 font-medium dark:bg-brand-900/20" : ""}`}>{s.title}</button></li>)}
              </ul>
            </section>
          )}
        </aside>

        <section className="card flex h-[calc(100vh-15rem)] min-h-[480px] flex-col" aria-label="Conversation">
          <div className="flex-1 space-y-5 overflow-y-auto p-4 sm:p-6" aria-live="polite">
            {messages.length === 0 && (
              <div className="flex h-full flex-col items-center justify-center text-center">
                <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-900/30 dark:text-brand-300"><Bot className="h-6 w-6" /></div>
                <p className="font-medium">{selected.length ? "Ask anything about your selected documents" : "Select a document to begin"}</p>
                <div className="mt-5 flex max-w-xl flex-wrap justify-center gap-2">
                  {suggestions.map((s) => <button key={s} className="rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 hover:border-brand-400 hover:text-brand-800 disabled:opacity-40 dark:border-slate-600 dark:text-slate-300" disabled={!selected.length || busy} onClick={() => send(s)}>{s}</button>)}
                </div>
              </div>
            )}
            {messages.map((m) => <Bubble key={m.id} m={m} />)}
            {busy && <div className="flex items-center gap-3 text-sm text-slate-500" data-testid="typing"><div className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-700 text-white"><Bot className="h-4 w-4" /></div><span className="flex gap-1" aria-label="Assistant is typing">{[0, 1, 2].map((i) => <span key={i} className="h-2 w-2 animate-bounce rounded-full bg-slate-400" style={{ animationDelay: `${i * 0.15}s` }} />)}</span></div>}
            <div ref={endRef} />
          </div>
          {error && <div className="px-4 pb-2"><ErrorNote message={error} /></div>}
          <form onSubmit={submit} className="flex gap-2 border-t border-slate-200 p-3 dark:border-slate-700/60">
            <input aria-label="Your question" className="input" placeholder={selected.length ? "Ask a question about the selected documents…" : "Select a document first"} value={input} onChange={(e) => setInput(e.target.value)} disabled={!selected.length || busy} maxLength={2000} />
            <button className="btn-primary" disabled={!input.trim() || !selected.length || busy} aria-label="Send question"><Send className="h-4 w-4" /><span className="hidden sm:inline">Send</span></button>
          </form>
        </section>
      </div>
    </>
  );
}

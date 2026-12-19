import { CheckCircle2, MinusCircle, XCircle } from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import { ErrorNote, PageHeader, Spinner } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { useToast } from "../context/ToastContext";
import { api, errorMessage } from "../services/api";
import type { SystemStatus } from "../types";
import { LANGUAGE_NAMES } from "../utils/format";

export default function SettingsPage() {
  const { user, setUser } = useAuth();
  const { theme, toggle } = useTheme();
  const { notify } = useToast();
  const [name, setName] = useState(user?.full_name ?? "");
  const [lang, setLang] = useState(user?.preferred_language ?? "en");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  useEffect(() => { api.systemStatus().then(setStatus).catch(() => undefined); }, []);

  const save = async (e: FormEvent) => {
    e.preventDefault(); setError(null); setBusy(true);
    try {
      const body: Record<string, string> = { full_name: name, preferred_language: lang };
      if (next) { body.current_password = current; body.new_password = next; }
      setUser(await api.updateMe(body));
      setCurrent(""); setNext("");
      notify("success", "Profile updated.");
    } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  };

  const icon = (state: string) => state === "loaded" ? <CheckCircle2 className="h-4 w-4 text-emerald-500" /> : state === "not_loaded" ? <MinusCircle className="h-4 w-4 text-slate-400" /> : <XCircle className="h-4 w-4 text-amber-500" />;
  const label = (k: string) => k.replace(/_/g, " ");

  return (
    <>
      <PageHeader title="Settings" description="Profile, appearance and the AI engines running on this server." />
      <div className="grid gap-6 lg:grid-cols-2">
        <form onSubmit={save} className="card space-y-4 p-5" aria-label="Profile settings">
          <h2 className="text-sm font-semibold">Profile</h2>
          <ErrorNote message={error} />
          <div><label className="label" htmlFor="s-email">Email</label><input id="s-email" className="input" value={user?.email ?? ""} disabled /></div>
          <div><label className="label" htmlFor="s-name">Full name</label><input id="s-name" className="input" value={name} onChange={(e) => setName(e.target.value)} required /></div>
          <div><label className="label" htmlFor="s-lang">Preferred language</label><select id="s-lang" className="input" value={lang} onChange={(e) => setLang(e.target.value)}>{Object.entries(LANGUAGE_NAMES).map(([c, n]) => <option key={c} value={c}>{n}</option>)}</select></div>
          <div className="grid gap-4 sm:grid-cols-2"><div><label className="label" htmlFor="s-cur">Current password</label><input id="s-cur" type="password" autoComplete="current-password" className="input" value={current} onChange={(e) => setCurrent(e.target.value)} /></div><div><label className="label" htmlFor="s-new">New password</label><input id="s-new" type="password" autoComplete="new-password" className="input" value={next} onChange={(e) => setNext(e.target.value)} /></div></div>
          <button className="btn-primary" disabled={busy || !name.trim()}>{busy && <Spinner className="h-4 w-4" />}Save changes</button>
        </form>

        <div className="space-y-6">
          <section className="card p-5"><h2 className="mb-3 text-sm font-semibold">Appearance</h2>
            <div className="flex items-center justify-between"><p className="text-sm text-slate-600 dark:text-slate-300">Dark mode</p><button role="switch" aria-checked={theme === "dark"} aria-label="Toggle dark mode" onClick={toggle} className={`relative h-6 w-11 rounded-full transition ${theme === "dark" ? "bg-brand-700" : "bg-slate-300"}`}><span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${theme === "dark" ? "left-[22px]" : "left-0.5"}`} /></button></div>
          </section>
          <section className="card p-5" aria-label="AI engine status">
            <h2 className="mb-1 text-sm font-semibold">AI engines</h2>
            {!status ? <Spinner className="my-4" /> : (
              <>
                <p className="mb-3 text-xs text-slate-500">Mode <code>{status.ai_mode}</code> · OCR: <code>{status.ocr_engine ?? "none"}</code> · vectors: <code>{status.vector_backend}</code> · database: <code>{status.database}</code></p>
                <ul className="space-y-2 text-sm">
                  {Object.entries(status.models).map(([k, m]) => (
                    <li key={k} className="flex items-start gap-2">{icon(m.state)}<div className="min-w-0"><p className="font-medium capitalize">{label(k)} <span className="font-normal text-slate-400">· {m.state.replace("_", " ")}</span></p><p className="truncate text-xs text-slate-500" title={m.model}>{m.model}</p>{m.state !== "loaded" && m.state !== "not_loaded" && <p className="text-xs text-amber-700 dark:text-amber-300">Fallback: {status.fallbacks[k === "answer_generation" ? "answer_generation" : k === "zero_shot_classifier" ? "classifier" : k] ?? "n/a"}</p>}</div></li>
                  ))}
                </ul>
              </>
            )}
          </section>
        </div>
      </div>
    </>
  );
}

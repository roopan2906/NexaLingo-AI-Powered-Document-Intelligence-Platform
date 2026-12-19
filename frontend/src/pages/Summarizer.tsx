import { Download, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DocSelect } from "../components/DocPicker";
import { CopyButton, ErrorNote, InfoNote, PageHeader, Spinner } from "../components/ui";
import { useProcessedDocuments } from "../hooks/useDocuments";
import { api, errorMessage } from "../services/api";
import type { Summary, SummaryLength, SummaryType } from "../types";
import { saveBlob } from "../utils/download";
import { formatDateTime, LANGUAGE_NAMES, SUMMARY_LABELS } from "../utils/format";

const TYPES: { id: SummaryType; desc: string }[] = [
  { id: "short", desc: "A few sentences capturing the essence." },
  { id: "detailed", desc: "A fuller account of the main content." },
  { id: "executive", desc: "Overview, key points and recommendation." },
  { id: "bullets", desc: "Scannable bullet points." },
  { id: "chapter_wise", desc: "One summary per section or page range." },
  { id: "key_findings", desc: "Statements with results, figures and conclusions." },
];

export function SummaryView({ s }: { s: Summary }) {
  const download = () => saveBlob(`${SUMMARY_LABELS[s.summary_type]}\n${"=".repeat(30)}\n\n${s.content}\n`, `summary-${s.summary_type}.txt`);
  return (
    <section className="card p-5 sm:p-6" aria-label="Generated summary">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">{SUMMARY_LABELS[s.summary_type]}</h2>
        <span className={`badge ${s.meta.abstractive ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300" : "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300"}`}>{s.meta.abstractive ? "Transformer model" : "Extractive fallback"}</span>
        <span className="text-xs text-slate-400">{LANGUAGE_NAMES[s.language] ?? s.language} · {s.length}</span>
        <div className="ml-auto flex gap-1"><CopyButton text={s.content} label="Copy summary" /><button className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={download}><Download className="h-3.5 w-3.5" />Download</button></div>
      </div>
      {s.sections.length > 0 && s.summary_type === "chapter_wise" ? (
        <div className="space-y-4">{s.sections.map((sec, i) => <div key={i}><h3 className="text-sm font-semibold">{sec.title}{sec.pages?.length ? <span className="ml-2 text-xs font-normal text-slate-400">p. {sec.pages[0]}{sec.pages.length > 1 ? `–${sec.pages[sec.pages.length - 1]}` : ""}</span> : null}</h3><p className="mt-1 text-sm leading-relaxed">{sec.content}</p></div>)}</div>
      ) : s.sections.length > 0 ? (
        <div className="space-y-4">{s.sections.map((sec, i) => <div key={i}><h3 className="text-sm font-semibold text-brand-800 dark:text-brand-300">{sec.title}</h3>{sec.content && <p className="mt-1 text-sm leading-relaxed">{sec.content}</p>}{sec.bullets && <ul className="mt-1 list-disc space-y-1 pl-5 text-sm leading-relaxed">{sec.bullets.map((b, j) => <li key={j}>{b}</li>)}</ul>}</div>)}</div>
      ) : s.bullets.length > 0 ? (
        <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed">{s.bullets.map((b, i) => <li key={i}>{b}</li>)}</ul>
      ) : <p className="whitespace-pre-wrap text-sm leading-relaxed">{s.content}</p>}
      <div className="mt-5 space-y-2 border-t border-slate-100 pt-4 text-xs text-slate-500 dark:border-slate-700/60">
        <p>Engine: <code>{s.engine}</code> · Covered {Number(s.meta.sentences ?? 0)} sentences ({Number(s.meta.characters ?? 0).toLocaleString()} characters){s.meta.chunks ? ` in ${s.meta.chunks} chunk(s), ${s.meta.passes} pass(es)` : ""}. Nothing was truncated.</p>
        {s.meta.engine_note && <InfoNote tone="warn">{s.meta.engine_note}</InfoNote>}
        {s.meta.language_note && <InfoNote tone="warn">{s.meta.language_note}</InfoNote>}
        {s.meta.note && <InfoNote>{s.meta.note}</InfoNote>}
      </div>
    </section>
  );
}

export default function Summarizer() {
  const [params] = useSearchParams();
  const { docs, loading: docsLoading } = useProcessedDocuments();
  const [docId, setDocId] = useState<number | null>(params.get("doc") ? Number(params.get("doc")) : null);
  const [type, setType] = useState<SummaryType>("short");
  const [length, setLength] = useState<SummaryLength>("medium");
  const [language, setLanguage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Summary | null>(null);
  const [history, setHistory] = useState<Summary[]>([]);

  useEffect(() => { if (docId) api.listSummaries(docId).then(setHistory).catch(() => setHistory([])); else setHistory([]); setResult(null); }, [docId]);

  const generate = async () => {
    if (!docId) return;
    setBusy(true); setError(null);
    try {
      const s = await api.summarize({ document_id: docId, summary_type: type, length, language: language || null });
      setResult(s); setHistory((h) => [s, ...h]);
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title="AI summarizer" description="Choose a summary style and length. Long documents are processed in full — chunked to the model's token limit and merged." />
      <div className="grid gap-6 lg:grid-cols-[340px_1fr]">
        <div className="card h-fit space-y-5 p-5">
          <DocSelect docs={docs} loading={docsLoading} value={docId} onChange={setDocId} />
          <div>
            <p className="label">Summary type</p>
            <div className="grid grid-cols-1 gap-2" role="radiogroup" aria-label="Summary type">
              {TYPES.map((t) => (
                <button key={t.id} role="radio" aria-checked={type === t.id} onClick={() => setType(t.id)} className={`rounded-xl border px-3 py-2 text-left transition ${type === t.id ? "border-brand-500 bg-brand-50 dark:border-brand-500/60 dark:bg-brand-900/20" : "border-slate-200 hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-ink-700"}`}>
                  <span className="block text-sm font-medium">{SUMMARY_LABELS[t.id]}</span><span className="block text-xs text-slate-500">{t.desc}</span>
                </button>
              ))}
            </div>
          </div>
          <div>
            <p className="label">Length</p>
            <div className="grid grid-cols-3 gap-1 rounded-xl bg-slate-100 p-1 dark:bg-ink-700/60" role="radiogroup" aria-label="Summary length">
              {(["short", "medium", "long"] as SummaryLength[]).map((l) => <button key={l} role="radio" aria-checked={length === l} onClick={() => setLength(l)} className={`rounded-lg py-1.5 text-sm font-medium capitalize ${length === l ? "bg-white shadow-sm dark:bg-ink-800" : "text-slate-500"}`}>{l}</button>)}
            </div>
          </div>
          <div>
            <label htmlFor="lang" className="label">Output language</label>
            <select id="lang" className="input" value={language} onChange={(e) => setLanguage(e.target.value)}>
              <option value="">Same as document</option>
              {Object.entries(LANGUAGE_NAMES).map(([c, n]) => <option key={c} value={c}>{n}</option>)}
            </select>
            <p className="mt-1 text-xs text-slate-400">Translation needs the NLLB model; if it is unavailable you'll be told.</p>
          </div>
          <button className="btn-primary w-full" disabled={!docId || busy} onClick={generate}>{busy ? <Spinner className="h-4 w-4" /> : <Sparkles className="h-4 w-4" />}{busy ? "Summarizing…" : "Generate summary"}</button>
        </div>

        <div className="space-y-4">
          <ErrorNote message={error} />
          {busy && <div className="card flex items-center gap-3 p-6 text-sm text-slate-600 dark:text-slate-300"><Spinner className="h-5 w-5 text-brand-600" />Reading the whole document and generating a summary. Large documents can take a minute…</div>}
          {result && !busy && <SummaryView s={result} />}
          {!result && !busy && !error && (
            <div className="card flex h-64 flex-col items-center justify-center text-center text-sm text-slate-500"><Sparkles className="mb-3 h-8 w-8 text-brand-500" />Select a document and generate your first summary.</div>
          )}
          {history.length > 1 && (
            <section aria-label="Previous summaries"><h2 className="mb-2 text-sm font-semibold">Previous summaries for this document</h2>
              <div className="space-y-2">{history.filter((h) => h.id !== result?.id).slice(0, 8).map((h) => (
                <button key={h.id} className="card w-full p-3 text-left text-sm hover:border-brand-400" onClick={() => setResult(h)}><span className="font-medium">{SUMMARY_LABELS[h.summary_type]}</span> <span className="text-xs text-slate-400">· {h.length} · {formatDateTime(h.created_at)}</span><p className="mt-1 line-clamp-2 text-slate-500">{h.content}</p></button>
              ))}</div>
            </section>
          )}
        </div>
      </div>
    </>
  );
}

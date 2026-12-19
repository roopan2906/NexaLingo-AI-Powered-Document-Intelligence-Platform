import { Download, FileText, MessageSquareText, RefreshCw, ScanText, Sparkles } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ConfidenceBar, CopyButton, ErrorNote, InfoNote, PageHeader, Spinner, StatusBadge, Tabs } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { api, errorMessage } from "../services/api";
import type { ChatSession, DocumentDetail as Doc, PageText, Summary } from "../types";
import { saveBlob } from "../utils/download";
import { formatBytes, formatDateTime, LANGUAGE_NAMES, SUMMARY_LABELS } from "../utils/format";

type Tab = "overview" | "text" | "summaries" | "chats";

export default function DocumentDetail() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const { notify } = useToast();
  const [doc, setDoc] = useState<Doc | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [pages, setPages] = useState<PageText[] | null>(null);
  const [summaries, setSummaries] = useState<Summary[] | null>(null);
  const [chats, setChats] = useState<(ChatSession & { messages: any[] })[] | null>(null);

  const load = useCallback(() => api.getDocument(id).then(setDoc).catch((e) => setError(errorMessage(e))), [id]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (doc && (doc.status === "processing" || doc.status === "uploaded")) { const t = setTimeout(load, 2000); return () => clearTimeout(t); }
  }, [doc, load]);
  useEffect(() => {
    if (!doc || doc.status !== "processed") return;
    if (tab === "text" && !pages) api.getDocumentText(id).then((r) => setPages(r.pages)).catch((e) => setError(errorMessage(e)));
    if (tab === "summaries" && !summaries) api.listSummaries(id).then(setSummaries).catch((e) => setError(errorMessage(e)));
    if (tab === "chats" && !chats) api.chatHistory(id).then(setChats).catch((e) => setError(errorMessage(e)));
  }, [tab, doc, id, pages, summaries, chats]);

  if (error && !doc) return <ErrorNote message={error} />;
  if (!doc) return <div className="flex justify-center py-20"><Spinner className="h-8 w-8 text-brand-600" /></div>;

  const info = doc.extraction_info as Record<string, any>;
  return (
    <>
      <PageHeader
        title={doc.filename}
        description={`${doc.file_type.toUpperCase()} · ${formatBytes(doc.file_size)} · uploaded ${formatDateTime(doc.created_at)}`}
        actions={<>
          <StatusBadge status={doc.status} />
          <button className="btn-secondary" onClick={async () => saveBlob((await api.downloadDocument(id)).data, doc.filename)}><Download className="h-4 w-4" />Original</button>
          <button className="btn-secondary" disabled={doc.status === "processing"} onClick={async () => { try { await api.reprocessDocument(id); notify("success", "Reprocessing started."); setPages(null); setSummaries(null); void load(); } catch (e) { notify("error", errorMessage(e)); } }}><RefreshCw className="h-4 w-4" />Reprocess</button>
          <button className="btn-secondary text-red-600" onClick={async () => { if (window.confirm("Delete this document and all of its analysis?")) { await api.deleteDocument(id); navigate("/documents"); } }}>Delete</button>
        </>}
      />
      {doc.status === "failed" && <div className="mb-4"><ErrorNote message={doc.error_message ?? "Processing failed."} /></div>}
      {doc.status === "processing" && <div className="mb-4"><InfoNote><Spinner className="mr-2 inline h-4 w-4" />Processing — extracting text, building the search index and detecting entities…</InfoNote></div>}

      <Tabs tabs={[{ id: "overview", label: "Overview" }, { id: "text", label: "Extracted text" }, { id: "summaries", label: "Summaries" }, { id: "chats", label: "Conversations" }]} value={tab} onChange={setTab} />

      {tab === "overview" && (
        <div className="grid gap-4 lg:grid-cols-3">
          <section className="card p-5 lg:col-span-2" aria-label="Document metadata">
            <h2 className="mb-4 text-sm font-semibold">Metadata</h2>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-4 text-sm sm:grid-cols-3">
              {[["Pages", doc.page_count || "—"], ["Words", doc.word_count.toLocaleString()], ["Language", doc.language ? LANGUAGE_NAMES[doc.language] ?? doc.language : "unknown"],
                ["Text chunks", doc.chunk_count], ["Entities", doc.entity_count], ["Summaries", doc.summary_count],
                ["OCR used", doc.ocr_used ? `Yes (${info.ocr_engine ?? "ocr"})` : "No"], ["NER engine", info.ner_engine ?? "—"], ["Embeddings", String(info.embedding_engine ?? "—").replace("sentence-transformers:", "ST: ")],
                ...(info.title ? [["Title", info.title]] : []), ...(info.author ? [["Author", info.author]] : [])].map(([k, v]) => (
                <div key={String(k)}><dt className="text-xs text-slate-500">{k}</dt><dd className="mt-0.5 break-words font-medium text-slate-900 dark:text-slate-100">{String(v)}</dd></div>
              ))}
            </dl>
            {Array.isArray(info.warnings) && info.warnings.length > 0 && <div className="mt-4"><InfoNote tone="warn">{info.warnings.join(" ")}</InfoNote></div>}
          </section>
          <section className="card p-5" aria-label="Classification">
            <h2 className="mb-3 text-sm font-semibold">Classification</h2>
            {doc.category ? (
              <>
                <p className="text-lg font-semibold">{doc.category.category}</p>
                <ConfidenceBar value={doc.category.confidence} uncertain={doc.category.uncertain} />
                {doc.category.uncertain && <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">The classifier was not confident enough to assign a category.</p>}
                <p className="mt-2 text-xs text-slate-400">Method: {doc.category.method}</p>
              </>
            ) : <p className="text-sm text-slate-500">Not classified yet.</p>}
            {doc.keywords.length > 0 && <div className="mt-5"><h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Keywords</h3><div className="flex flex-wrap gap-1.5">{doc.keywords.map((k) => <span key={k} className="badge bg-slate-100 text-slate-700 dark:bg-ink-700 dark:text-slate-300">{k}</span>)}</div></div>}
          </section>
          {doc.status === "processed" && (
            <div className="flex flex-wrap gap-2 lg:col-span-3">
              <Link to={`/summarizer?doc=${id}`} className="btn-primary"><Sparkles className="h-4 w-4" />Summarize</Link>
              <Link to={`/chat?doc=${id}`} className="btn-secondary"><MessageSquareText className="h-4 w-4" />Chat</Link>
              <Link to={`/extraction?doc=${id}`} className="btn-secondary"><ScanText className="h-4 w-4" />Extract information</Link>
            </div>
          )}
        </div>
      )}

      {tab === "text" && (!pages ? <Spinner className="mx-auto my-10 h-6 w-6" /> : (
        <div className="space-y-4">
          {pages.map((p) => (
            <section key={p.page_number} className="card p-5" aria-label={`Page ${p.page_number}`}>
              <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <span className="font-semibold text-slate-700 dark:text-slate-200">Page {p.page_number}{p.estimated_pagination ? " (estimated)" : ""}</span>
                <span className={`badge ${p.method === "ocr" ? "bg-violet-100 text-violet-800 dark:bg-violet-500/15 dark:text-violet-300" : "bg-slate-100 text-slate-600 dark:bg-ink-700 dark:text-slate-300"}`}>{p.method === "ocr" ? `OCR${p.ocr_confidence != null ? ` · ${Math.round(p.ocr_confidence * 100)}% confidence` : ""}` : "text layer"}</span>
                <span className="ml-auto"><CopyButton text={p.text} /></span>
              </div>
              <pre className="whitespace-pre-wrap break-words font-sans text-sm leading-relaxed">{p.text || "(no text on this page)"}</pre>
            </section>
          ))}
        </div>
      ))}

      {tab === "summaries" && (!summaries ? <Spinner className="mx-auto my-10 h-6 w-6" /> : summaries.length === 0 ? (
        <div className="card p-8 text-center text-sm text-slate-500"><FileText className="mx-auto mb-2 h-6 w-6" />No summaries yet. <Link className="font-medium text-brand-700 underline" to={`/summarizer?doc=${id}`}>Generate one</Link>.</div>
      ) : <div className="space-y-4">{summaries.map((s) => (
        <section key={s.id} className="card p-5"><div className="mb-2 flex items-center gap-2 text-xs text-slate-500"><span className="font-semibold text-slate-700 dark:text-slate-200">{SUMMARY_LABELS[s.summary_type]}</span><span>· {s.length} · {formatDateTime(s.created_at)}</span><span className="ml-auto"><CopyButton text={s.content} /></span></div><p className="whitespace-pre-wrap text-sm leading-relaxed">{s.content}</p></section>
      ))}</div>)}

      {tab === "chats" && (!chats ? <Spinner className="mx-auto my-10 h-6 w-6" /> : chats.length === 0 ? (
        <div className="card p-8 text-center text-sm text-slate-500">No conversations yet. <Link className="font-medium text-brand-700 underline" to={`/chat?doc=${id}`}>Ask a question</Link>.</div>
      ) : <div className="space-y-3">{chats.map((c) => (
        <Link key={c.id} to={`/chat?session=${c.id}`} className="card block p-4 hover:border-brand-400"><p className="font-medium">{c.title}</p><p className="text-xs text-slate-500">{c.messages.length} messages · {formatDateTime(c.updated_at)}</p></Link>
      ))}</div>)}
    </>
  );
}

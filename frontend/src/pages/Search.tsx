import { FileText, Search as SearchIcon } from "lucide-react";
import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorNote, InfoNote, PageHeader, Spinner } from "../components/ui";
import { api, errorMessage } from "../services/api";
import type { SearchFilters, SearchResponse } from "../types";

const CATEGORIES = ["Research Paper", "Business Report", "Resume", "Invoice", "Legal Document", "Academic Document", "Technical Documentation", "Financial Report", "Other", "Unknown"];

function highlight(text: string, query: string) {
  const terms = Array.from(new Set(query.toLowerCase().split(/\W+/).filter((t) => t.length > 2)));
  if (!terms.length) return text;
  const rx = new RegExp(`(${terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return text.split(rx).map((part, i) => (i % 2 ? <mark key={i} className="rounded bg-amber-200/70 px-0.5 text-inherit dark:bg-amber-400/30">{part}</mark> : part));
}

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<"semantic" | "keyword">("semantic");
  const [filters, setFilters] = useState<SearchFilters>({});
  const [res, setRes] = useState<SearchResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof SearchFilters, v: string) => setFilters((f) => ({ ...f, [k]: v || undefined }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (query.trim().length < 2) return;
    setBusy(true); setError(null);
    try { setRes(await api.search({ query: query.trim(), mode, top_k: 12, ...filters })); } catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title="Smart search" description="Ask in natural language. Passages from all your documents are ranked by relevance, with page references." />
      <form onSubmit={submit} className="card mb-4 space-y-4 p-4 sm:p-5">
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="relative flex-1"><SearchIcon className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-400" /><input aria-label="Search query" className="input pl-10" placeholder="What does the document mention about artificial intelligence?" value={query} onChange={(e) => setQuery(e.target.value)} /></div>
          <button className="btn-primary" disabled={busy || query.trim().length < 2}>{busy && <Spinner className="h-4 w-4" />}Search</button>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <select aria-label="Search mode" className="input" value={mode} onChange={(e) => setMode(e.target.value as any)}><option value="semantic">Semantic</option><option value="keyword">Keyword</option></select>
          <input aria-label="Filter by document name" className="input" placeholder="Document name" onChange={(e) => set("document_name", e.target.value)} />
          <select aria-label="Filter by category" className="input" onChange={(e) => set("category", e.target.value)}><option value="">Any category</option>{CATEGORIES.map((c) => <option key={c}>{c}</option>)}</select>
          <select aria-label="Filter by file type" className="input" onChange={(e) => set("file_type", e.target.value)}><option value="">Any type</option>{["pdf", "docx", "txt", "png", "jpg"].map((t) => <option key={t} value={t}>{t.toUpperCase()}</option>)}</select>
          <input aria-label="Uploaded after" type="date" className="input" onChange={(e) => set("uploaded_after", e.target.value)} />
          <input aria-label="Uploaded before" type="date" className="input" onChange={(e) => set("uploaded_before", e.target.value)} />
        </div>
      </form>
      <ErrorNote message={error} />
      {res?.note && <div className="mb-4"><InfoNote tone="warn">{res.note}</InfoNote></div>}
      {res && (
        <>
          <p className="mb-3 text-sm text-slate-500" aria-live="polite">{res.total} result{res.total === 1 ? "" : "s"} across {res.searched_documents} document{res.searched_documents === 1 ? "" : "s"}{res.engine ? ` · ${res.engine}` : ""}</p>
          {res.results.length === 0 ? <div className="card"><EmptyState icon={SearchIcon} title="No matching passages" description={res.searched_documents ? "Try different words or remove filters." : "No processed documents match your filters."} /></div> : (
            <ol className="space-y-3">
              {res.results.map((r) => (
                <li key={`${r.document_id}-${r.rank}`} className="card p-4">
                  <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-brand-50 font-semibold text-brand-800 dark:bg-brand-900/40 dark:text-brand-200">{r.rank}</span>
                    <Link to={`/documents/${r.document_id}`} className="flex items-center gap-1 font-medium hover:underline"><FileText className="h-3.5 w-3.5" />{r.document_name}</Link>
                    <span className="badge bg-slate-100 text-slate-600 dark:bg-ink-700 dark:text-slate-300">Page {r.page}</span>
                    {r.section && <span className="text-slate-400">{r.section}</span>}
                    {r.category && <span className="badge bg-brand-50 text-brand-800 dark:bg-brand-900/30 dark:text-brand-200">{r.category}</span>}
                    <span className="ml-auto tabular-nums text-slate-400" title="Relevance score">score {r.score.toFixed(2)}</span>
                  </div>
                  <p className="text-sm leading-relaxed">{highlight(r.snippet, query)}</p>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </>
  );
}

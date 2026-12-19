import { Download, FileText, RefreshCw, Search, Trash2, UploadCloud } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorNote, PageHeader, Skeleton, StatusBadge } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { useDocuments } from "../hooks/useDocuments";
import { api, errorMessage } from "../services/api";
import { saveBlob } from "../utils/download";
import { formatBytes, formatDate } from "../utils/format";

export default function Documents() {
  const { notify } = useToast();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [fileType, setFileType] = useState("");
  const [sort, setSort] = useState("newest");
  const [page, setPage] = useState(1);
  const params = { q: q || undefined, status: status || undefined, file_type: fileType || undefined, sort, page, page_size: 15 };
  const { items, total, loading, error, reload } = useDocuments(params);

  const remove = async (id: number, name: string) => {
    if (!window.confirm(`Delete "${name}"? Its analysis, chat history and search index will also be removed.`)) return;
    try { await api.deleteDocument(id); notify("success", "Document deleted."); void reload(); } catch (e) { notify("error", errorMessage(e)); }
  };
  const reprocess = async (id: number) => {
    try { await api.reprocessDocument(id); notify("success", "Reprocessing started."); void reload(); } catch (e) { notify("error", errorMessage(e)); }
  };
  const download = async (id: number, name: string) => {
    try { saveBlob((await api.downloadDocument(id)).data, name); } catch (e) { notify("error", errorMessage(e)); }
  };
  const filtered = !!(q || status || fileType);

  return (
    <>
      <PageHeader title="My documents" description="Everything you've uploaded, with processing status and classification."
        actions={<Link to="/upload" className="btn-primary"><UploadCloud className="h-4 w-4" />Upload</Link>} />
      <div className="card mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative sm:col-span-2 lg:col-span-1">
          <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" />
          <input aria-label="Search documents" className="input pl-9" placeholder="Search by name…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        </div>
        <select aria-label="Filter by status" className="input" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">All statuses</option><option value="processed">Processed</option><option value="processing">Processing</option><option value="failed">Failed</option>
        </select>
        <select aria-label="Filter by type" className="input" value={fileType} onChange={(e) => { setFileType(e.target.value); setPage(1); }}>
          <option value="">All types</option>{["pdf", "docx", "txt", "png", "jpg"].map((t) => <option key={t} value={t}>{t.toUpperCase()}</option>)}
        </select>
        <select aria-label="Sort" className="input" value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="name">Name</option><option value="size">Largest</option>
        </select>
      </div>
      <ErrorNote message={error} onRetry={reload} />

      <div className="card overflow-hidden">
        {loading && !items.length ? (
          <div className="space-y-3 p-5">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-10" />)}</div>
        ) : items.length === 0 ? (
          <EmptyState icon={FileText} title={filtered ? "No documents match" : "No documents yet"} description={filtered ? "Try different filters or search terms." : "Upload your first document to get started."}
            action={!filtered && <Link to="/upload" className="btn-primary">Upload documents</Link>} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px]">
              <thead className="border-b border-slate-200 dark:border-slate-700/60"><tr><th className="th">Name</th><th className="th">Category</th><th className="th">Pages</th><th className="th">Size</th><th className="th">Uploaded</th><th className="th">Status</th><th className="th"><span className="sr-only">Actions</span></th></tr></thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
                {items.map((d) => (
                  <tr key={d.id} className="hover:bg-slate-50/70 dark:hover:bg-ink-700/40">
                    <td className="td"><Link to={`/documents/${d.id}`} className="flex items-center gap-2 font-medium hover:text-brand-700 dark:hover:text-brand-300"><FileText className="h-4 w-4 shrink-0 text-slate-400" /><span className="max-w-[260px] truncate">{d.filename}</span></Link>{d.status === "failed" && <p className="ml-6 mt-0.5 text-xs text-red-600">{d.error_message}</p>}</td>
                    <td className="td">{d.category ? <span className={`badge ${d.category.uncertain ? "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300" : "bg-brand-50 text-brand-800 dark:bg-brand-900/30 dark:text-brand-200"}`}>{d.category.category}</span> : <span className="text-slate-400">—</span>}</td>
                    <td className="td tabular-nums">{d.page_count || "—"}</td>
                    <td className="td tabular-nums">{formatBytes(d.file_size)}</td>
                    <td className="td whitespace-nowrap">{formatDate(d.created_at)}</td>
                    <td className="td"><StatusBadge status={d.status} /></td>
                    <td className="td"><div className="flex justify-end gap-1">
                      <button className="btn-ghost !p-2" title="Download original" aria-label={`Download ${d.filename}`} onClick={() => download(d.id, d.filename)}><Download className="h-4 w-4" /></button>
                      <button className="btn-ghost !p-2" title="Reprocess" aria-label={`Reprocess ${d.filename}`} onClick={() => reprocess(d.id)} disabled={d.status === "processing"}><RefreshCw className="h-4 w-4" /></button>
                      <button className="btn-ghost !p-2 text-red-600" title="Delete" aria-label={`Delete ${d.filename}`} onClick={() => remove(d.id, d.filename)}><Trash2 className="h-4 w-4" /></button>
                    </div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {total > 15 && (
        <div className="mt-4 flex items-center justify-between text-sm text-slate-500">
          <span>{total} documents</span>
          <div className="flex gap-2"><button className="btn-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><button className="btn-secondary" disabled={page * 15 >= total} onClick={() => setPage(page + 1)}>Next</button></div>
        </div>
      )}
    </>
  );
}

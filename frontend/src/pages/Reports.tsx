import { Download, FileDown, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { DocSelect } from "../components/DocPicker";
import { EmptyState, ErrorNote, InfoNote, PageHeader, Spinner } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { useProcessedDocuments } from "../hooks/useDocuments";
import { api, errorMessage } from "../services/api";
import type { ReportFormat, ReportItem } from "../types";
import { saveBlob } from "../utils/download";
import { formatBytes, formatDateTime } from "../utils/format";

const FORMATS: { id: ReportFormat; label: string; desc: string }[] = [
  { id: "pdf", label: "PDF", desc: "Formatted report" }, { id: "docx", label: "Word", desc: "Editable DOCX" }, { id: "txt", label: "Text", desc: "Plain text" },
  { id: "json", label: "JSON", desc: "Structured data" }, { id: "csv", label: "CSV", desc: "Tabular rows" },
];

export default function Reports() {
  const { notify } = useToast();
  const { docs, loading } = useProcessedDocuments();
  const [docId, setDocId] = useState<number | null>(null);
  const [format, setFormat] = useState<ReportFormat>("pdf");
  const [reports, setReports] = useState<ReportItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () => api.listReports().then(setReports).catch((e) => setError(errorMessage(e)));
  useEffect(() => { void load(); }, []);

  const generate = async () => {
    if (!docId) return;
    setBusy(true); setError(null);
    try {
      const r = await api.generateReport(docId, format);
      notify("success", "Report generated.");
      setReports((x) => [r, ...(x ?? [])]);
      saveBlob((await api.downloadReport(r.id)).data, `${r.title}.${r.format}`);
    } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const download = async (r: ReportItem) => { try { saveBlob((await api.downloadReport(r.id)).data, `${r.title}.${r.format}`); } catch (e) { notify("error", errorMessage(e)); } };
  const remove = async (r: ReportItem) => { try { await api.deleteReport(r.id); setReports((x) => x?.filter((y) => y.id !== r.id) ?? null); } catch (e) { notify("error", errorMessage(e)); } };

  return (
    <>
      <PageHeader title="Reports & exports" description="Generate a complete analysis report: metadata, executive summary, key findings, entities, keywords, dates, action items and engine information." />
      <div className="grid gap-6 lg:grid-cols-[360px_1fr]">
        <div className="card h-fit space-y-5 p-5">
          <DocSelect docs={docs} loading={loading} value={docId} onChange={setDocId} />
          <div>
            <p className="label">Format</p>
            <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Report format">
              {FORMATS.map((f) => <button key={f.id} role="radio" aria-checked={format === f.id} onClick={() => setFormat(f.id)} className={`rounded-xl border px-3 py-2 text-left ${format === f.id ? "border-brand-500 bg-brand-50 dark:border-brand-500/60 dark:bg-brand-900/20" : "border-slate-200 hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-ink-700"}`}><span className="block text-sm font-medium">{f.label}</span><span className="block text-xs text-slate-500">{f.desc}</span></button>)}
            </div>
          </div>
          <button className="btn-primary w-full" disabled={!docId || busy} onClick={generate}>{busy ? <Spinner className="h-4 w-4" /> : <FileDown className="h-4 w-4" />}{busy ? "Generating…" : "Generate & download"}</button>
          <InfoNote>Reports state which engines produced each section. AI output may be incomplete — verify against the source.</InfoNote>
        </div>
        <section className="card overflow-hidden" aria-label="Generated reports">
          <h2 className="border-b border-slate-200 px-5 py-3 text-sm font-semibold dark:border-slate-700/60">Generated reports</h2>
          {error && <div className="p-4"><ErrorNote message={error} /></div>}
          {!reports ? <Spinner className="mx-auto my-10" /> : reports.length === 0 ? <EmptyState icon={FileDown} title="No reports yet" description="Generated reports are saved here so you can download them again." /> : (
            <ul className="divide-y divide-slate-100 dark:divide-slate-700/60">
              {reports.map((r) => (
                <li key={r.id} className="flex items-center gap-3 px-5 py-3">
                  <span className="badge bg-brand-50 uppercase text-brand-800 dark:bg-brand-900/30 dark:text-brand-200">{r.format}</span>
                  <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{r.title}</p><p className="text-xs text-slate-500">{formatBytes(r.file_size)} · {formatDateTime(r.created_at)}</p></div>
                  <button className="btn-ghost !p-2" aria-label={`Download ${r.title}`} onClick={() => download(r)}><Download className="h-4 w-4" /></button>
                  <button className="btn-ghost !p-2 text-red-600" aria-label={`Delete ${r.title}`} onClick={() => remove(r)}><Trash2 className="h-4 w-4" /></button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </>
  );
}

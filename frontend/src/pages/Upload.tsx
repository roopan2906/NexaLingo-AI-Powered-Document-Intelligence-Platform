import { CheckCircle2, FileText, Trash2, UploadCloud, XCircle } from "lucide-react";
import { DragEvent, useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorNote, PageHeader, Spinner, StatusBadge } from "../components/ui";
import { useToast } from "../context/ToastContext";
import { api, errorMessage } from "../services/api";
import type { DocumentItem } from "../types";
import { formatBytes } from "../utils/format";

const ALLOWED = ["pdf", "docx", "txt", "png", "jpg", "jpeg"];
const MAX_MB = 25;

export function validateFile(f: File): string | null {
  const ext = f.name.split(".").pop()?.toLowerCase() ?? "";
  if (!ALLOWED.includes(ext)) return `Unsupported type .${ext}. Allowed: ${ALLOWED.join(", ")}.`;
  if (f.size === 0) return "The file is empty.";
  if (f.size > MAX_MB * 1024 * 1024) return `Larger than the ${MAX_MB} MB limit.`;
  return null;
}

export default function Upload() {
  const { notify } = useToast();
  const [queue, setQueue] = useState<{ file: File; error: string | null }[]>([]);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [uploaded, setUploaded] = useState<DocumentItem[]>([]);
  const [serverErrors, setServerErrors] = useState<{ filename: string; detail: string }[]>([]);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const add = (files: FileList | File[]) => {
    const next = Array.from(files).map((file) => ({ file, error: validateFile(file) }));
    setQueue((q) => [...q, ...next]);
  };
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDragging(false); add(e.dataTransfer.files); };

  const valid = queue.filter((q) => !q.error);
  const submit = async () => {
    setError(null); setServerErrors([]); setProgress(0);
    try {
      const res = await api.uploadDocuments(valid.map((v) => v.file), setProgress);
      setUploaded((u) => [...res.documents, ...u]);
      setServerErrors(res.errors);
      setQueue([]);
      if (res.documents.length) notify("success", `${res.documents.length} document(s) uploaded — processing started.`);
    } catch (e) {
      setError(errorMessage(e));
    } finally { setProgress(null); }
  };

  // poll processing status of uploaded docs
  const pending = uploaded.some((d) => d.status === "uploaded" || d.status === "processing");
  const refresh = useCallback(async () => {
    const fresh = await Promise.all(uploaded.map((d) => (d.status === "processed" || d.status === "failed" ? d : api.getDocument(d.id).catch(() => d))));
    setUploaded(fresh);
  }, [uploaded]);
  useEffect(() => {
    if (!pending) return;
    const t = window.setTimeout(() => void refresh(), 1500);
    return () => window.clearTimeout(t);
  }, [pending, refresh]);

  return (
    <>
      <PageHeader title="Upload documents" description={`PDF, DOCX, TXT, PNG and JPG files up to ${MAX_MB} MB. Scanned pages and images are read with OCR automatically.`} />
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}
        className={`card flex flex-col items-center justify-center border-2 border-dashed px-6 py-14 text-center transition ${dragging ? "border-brand-500 bg-brand-50 dark:bg-brand-900/20" : "border-slate-300 dark:border-slate-600"}`}
        data-testid="dropzone"
      >
        <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-900/30 dark:text-brand-300"><UploadCloud className="h-7 w-7" /></div>
        <p className="text-base font-medium text-slate-900 dark:text-white">Drag & drop files here</p>
        <p className="mt-1 text-sm text-slate-500">or</p>
        <button className="btn-secondary mt-3" onClick={() => inputRef.current?.click()}>Browse files</button>
        <input ref={inputRef} data-testid="file-input" type="file" multiple hidden accept=".pdf,.docx,.txt,.png,.jpg,.jpeg" onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = ""; }} />
      </div>

      <div className="mt-4"><ErrorNote message={error} /></div>

      {queue.length > 0 && (
        <section className="card mt-4 divide-y divide-slate-100 dark:divide-slate-700/60" aria-label="Files ready to upload">
          {queue.map((q, i) => (
            <div key={i} className="flex items-center gap-3 px-4 py-3">
              <FileText className="h-5 w-5 shrink-0 text-slate-400" />
              <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{q.file.name}</p><p className={`text-xs ${q.error ? "text-red-600" : "text-slate-500"}`}>{q.error ?? formatBytes(q.file.size)}</p></div>
              <button className="btn-ghost !p-2" aria-label={`Remove ${q.file.name}`} onClick={() => setQueue((x) => x.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button>
            </div>
          ))}
          <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
            {progress !== null ? (
              <div className="flex-1" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
                <div className="mb-1 flex justify-between text-xs text-slate-500"><span>Uploading…</span><span>{progress}%</span></div>
                <div className="h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700"><div className="h-full rounded-full bg-brand-600 transition-all" style={{ width: `${progress}%` }} /></div>
              </div>
            ) : <p className="flex-1 text-sm text-slate-500">{valid.length} of {queue.length} file(s) valid</p>}
            <button className="btn-primary" disabled={!valid.length || progress !== null} onClick={submit}>{progress !== null && <Spinner className="h-4 w-4" />}Upload {valid.length || ""} file{valid.length === 1 ? "" : "s"}</button>
          </div>
        </section>
      )}

      {serverErrors.length > 0 && (
        <div className="mt-4 space-y-2">{serverErrors.map((e, i) => <ErrorNote key={i} message={`${e.filename}: ${e.detail}`} />)}</div>
      )}

      {uploaded.length > 0 && (
        <section className="card mt-4 divide-y divide-slate-100 dark:divide-slate-700/60" aria-label="Processing status">
          <h2 className="px-4 py-3 text-sm font-semibold">Processing status</h2>
          {uploaded.map((d) => (
            <div key={d.id} className="flex items-center gap-3 px-4 py-3">
              {d.status === "processed" ? <CheckCircle2 className="h-5 w-5 text-emerald-500" /> : d.status === "failed" ? <XCircle className="h-5 w-5 text-red-500" /> : <Spinner className="h-5 w-5 text-brand-600" />}
              <div className="min-w-0 flex-1">
                <Link to={`/documents/${d.id}`} className="truncate text-sm font-medium hover:underline">{d.filename}</Link>
                {d.status === "failed" && <p className="text-xs text-red-600">{d.error_message}</p>}
                {d.status === "processed" && <p className="text-xs text-slate-500">{d.page_count} page(s) · {d.word_count.toLocaleString()} words{d.ocr_used ? " · OCR used" : ""}{d.category ? ` · ${d.category.category}` : ""}</p>}
              </div>
              <StatusBadge status={d.status} />
            </div>
          ))}
        </section>
      )}
    </>
  );
}

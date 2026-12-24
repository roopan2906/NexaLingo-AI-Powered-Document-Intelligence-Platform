import { FileText } from "lucide-react";
import { Link } from "react-router-dom";
import type { DocumentItem } from "../types";

interface Props {
  docs: DocumentItem[];
  loading?: boolean;
  label?: string;
  value: number | null;
  onChange: (id: number | null) => void;
  exclude?: number | null;
  id?: string;
}

export function DocSelect({ docs, loading, label = "Document", value, onChange, exclude, id = "doc-select" }: Props) {
  const options = docs.filter((d) => d.id !== exclude);
  return (
    <div>
      <label htmlFor={id} className="label">{label}</label>
      <select id={id} className="input" value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)} disabled={loading}>
        <option value="">{loading ? "Loading documents…" : options.length ? "Select a document" : "No processed documents"}</option>
        {options.map((d) => <option key={d.id} value={d.id}>{d.filename}{d.page_count ? ` · ${d.page_count} p.` : ""}</option>)}
      </select>
      {!loading && docs.length === 0 && (
        <p className="mt-1.5 text-xs text-slate-500">Nothing here yet — <Link to="/upload" className="font-medium text-brand-700 underline dark:text-brand-300">upload a document</Link> first.</p>
      )}
    </div>
  );
}

export function DocMultiSelect({ docs, selected, onChange }: { docs: DocumentItem[]; selected: number[]; onChange: (ids: number[]) => void }) {
  const toggle = (id: number) => onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);
  if (!docs.length) return <p className="text-sm text-slate-500">No processed documents. <Link to="/upload" className="font-medium text-brand-700 underline dark:text-brand-300">Upload one</Link>.</p>;
  return (
    <ul className="space-y-1" aria-label="Documents">
      {docs.map((d) => (
        <li key={d.id}>
          <label className={`flex cursor-pointer items-center gap-2.5 rounded-xl border px-3 py-2 text-sm transition ${selected.includes(d.id) ? "border-brand-500 bg-brand-50 dark:border-brand-500/60 dark:bg-brand-900/20" : "border-slate-200 hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-ink-700"}`}>
            <input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-700 focus:ring-brand-500" checked={selected.includes(d.id)} onChange={() => toggle(d.id)} />
            <FileText className="h-4 w-4 shrink-0 text-slate-400" />
            <span className="truncate">{d.filename}</span>
          </label>
        </li>
      ))}
    </ul>
  );
}

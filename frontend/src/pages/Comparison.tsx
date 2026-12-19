import { GitCompare } from "lucide-react";
import { useState } from "react";
import { DocSelect } from "../components/DocPicker";
import { EmptyState, ErrorNote, InfoNote, PageHeader, Spinner } from "../components/ui";
import { useProcessedDocuments } from "../hooks/useDocuments";
import { api, errorMessage } from "../services/api";
import type { CompareResult, CompareRow, DiffToken } from "../types";
import { pct } from "../utils/format";

const ROW_STYLE: Record<string, { label: string; cls: string; badge: string }> = {
  same: { label: "Similar", cls: "", badge: "bg-slate-100 text-slate-600 dark:bg-ink-700 dark:text-slate-300" },
  modified: { label: "Modified", cls: "bg-amber-50/60 dark:bg-amber-500/5", badge: "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300" },
  added: { label: "Added", cls: "bg-emerald-50/60 dark:bg-emerald-500/5", badge: "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300" },
  removed: { label: "Removed", cls: "bg-red-50/60 dark:bg-red-500/5", badge: "bg-red-100 text-red-800 dark:bg-red-500/15 dark:text-red-300" },
};

function Tokens({ tokens }: { tokens: DiffToken[] }) {
  return <>{tokens.map((t, i) => <span key={i} className={t.k === "added" ? "rounded bg-emerald-200/80 px-0.5 dark:bg-emerald-500/30" : t.k === "removed" ? "rounded bg-red-200/80 px-0.5 line-through dark:bg-red-500/30" : ""}>{t.t} </span>)}</>;
}

function Row({ r }: { r: CompareRow }) {
  const st = ROW_STYLE[r.type];
  return (
    <div className={`grid grid-cols-1 gap-px md:grid-cols-2 ${st.cls}`} data-testid={`row-${r.type}`}>
      <div className="p-3 text-sm leading-relaxed">{r.left != null ? <>{r.diff ? <Tokens tokens={r.diff.left} /> : r.left}<span className="ml-2 text-[11px] text-slate-400">p.{r.left_page}</span></> : <span className="text-slate-300 dark:text-slate-600">—</span>}</div>
      <div className="relative p-3 text-sm leading-relaxed md:border-l md:border-slate-200 md:dark:border-slate-700">
        <span className={`badge absolute right-2 top-2 text-[10px] ${st.badge}`}>{st.label}</span>
        {r.right != null ? <>{r.diff ? <Tokens tokens={r.diff.right} /> : r.right}<span className="ml-2 text-[11px] text-slate-400">p.{r.right_page}</span></> : <span className="text-slate-300 dark:text-slate-600">—</span>}
      </div>
    </div>
  );
}

export default function Comparison() {
  const { docs, loading } = useProcessedDocuments();
  const [a, setA] = useState<number | null>(null);
  const [b, setB] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<CompareResult | null>(null);
  const [filter, setFilter] = useState<string>("changes");

  const run = async () => {
    if (!a || !b) return;
    setBusy(true); setError(null);
    try { setRes(await api.compare(a, b)); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
  const rows = res ? res.rows.filter((r) => (filter === "all" ? true : filter === "changes" ? r.type !== "same" : r.type === filter)) : [];

  return (
    <>
      <PageHeader title="Document comparison" description="Deterministic sentence-level alignment (difflib) plus TF-IDF similarity, numeric and entity differences. No generative model decides what changed." />
      <div className="card mb-4 grid gap-4 p-5 md:grid-cols-[1fr_1fr_auto] md:items-end">
        <DocSelect id="doc-a" label="Document A (original)" docs={docs} loading={loading} value={a} onChange={setA} exclude={b} />
        <DocSelect id="doc-b" label="Document B (revised)" docs={docs} loading={loading} value={b} onChange={setB} exclude={a} />
        <button className="btn-primary" disabled={!a || !b || busy} onClick={run}>{busy ? <Spinner className="h-4 w-4" /> : <GitCompare className="h-4 w-4" />}Compare</button>
      </div>
      <ErrorNote message={error} />
      {!res && !busy && !error && <div className="card"><EmptyState icon={GitCompare} title="Pick two documents" description="You'll see added, removed, modified and similar statements side by side." /></div>}
      {res && (
        <div className="space-y-4">
          <section className="card p-5" aria-label="Comparison summary">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              <div className="rounded-xl bg-brand-50 p-3 dark:bg-brand-900/20"><p className="text-xs text-slate-500">Similarity</p><p className="text-2xl font-semibold text-brand-800 dark:text-brand-200" data-testid="similarity">{pct(res.similarity)}</p></div>
              {(["same", "modified", "added", "removed"] as const).map((k) => <div key={k} className="rounded-xl bg-slate-50 p-3 dark:bg-ink-700/50"><p className="text-xs capitalize text-slate-500">{ROW_STYLE[k].label}</p><p className="text-2xl font-semibold">{res.counts[k]}</p></div>)}
            </div>
            <p className="mt-4 text-sm leading-relaxed">{res.summary}</p>
            <p className="mt-2 text-xs text-slate-400">Method: {res.method}</p>
          </section>

          <section className="card overflow-hidden" aria-label="Side-by-side comparison">
            <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 p-3 dark:border-slate-700/60">
              {[["changes", "Changes only"], ["all", "All"], ["modified", "Modified"], ["added", "Added"], ["removed", "Removed"], ["same", "Similar"]].map(([id, label]) => (
                <button key={id} onClick={() => setFilter(id)} className={`rounded-full px-3 py-1 text-xs font-medium ${filter === id ? "bg-brand-700 text-white" : "bg-slate-100 text-slate-600 dark:bg-ink-700 dark:text-slate-300"}`}>{label}</button>
              ))}
            </div>
            <div className="hidden grid-cols-2 border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:border-slate-700/60 dark:bg-ink-700/40 md:grid"><div className="px-3 py-2">A · {res.document_a.name}</div><div className="px-3 py-2">B · {res.document_b.name}</div></div>
            <div className="max-h-[560px] divide-y divide-slate-100 overflow-y-auto dark:divide-slate-700/60">
              {rows.length ? rows.map((r, i) => <Row key={i} r={r} />) : <p className="p-6 text-center text-sm text-slate-500">No rows in this view.</p>}
            </div>
            {res.rows_truncated && <div className="p-3"><InfoNote tone="warn">Showing the first {res.rows.length} differences of {res.total_rows} aligned statements; unchanged statements were omitted.</InfoNote></div>}
          </section>

          <div className="grid gap-4 lg:grid-cols-2">
            <section className="card p-5" aria-label="Numerical differences">
              <h3 className="mb-3 text-sm font-semibold">Numerical differences</h3>
              {res.numeric_differences.length === 0 ? <p className="text-sm text-slate-500">No differing amounts or percentages detected.</p> : (
                <ul className="space-y-3 text-sm">{res.numeric_differences.map((n, i) => <li key={i}><p className="font-medium capitalize">{n.label}</p><p className="text-xs"><span className="text-red-600">A: {n.a_values.join(", ") || "—"}</span> <span className="mx-1 text-slate-300">→</span> <span className="text-emerald-600">B: {n.b_values.join(", ") || "—"}</span></p></li>)}</ul>
              )}
            </section>
            <section className="card p-5" aria-label="Sections and entities">
              <h3 className="mb-3 text-sm font-semibold">Sections</h3>
              {res.common_sections.length === 0 ? <p className="text-sm text-slate-500">No section headings detected.</p> : (
                <ul className="mb-4 flex flex-wrap gap-1.5">{res.common_sections.map((s, i) => <li key={i} className={`badge ${s.status === "common" ? "bg-slate-100 text-slate-700 dark:bg-ink-700 dark:text-slate-300" : s.status === "only_in_a" ? ROW_STYLE.removed.badge : ROW_STYLE.added.badge}`}>{s.title}{s.status === "only_in_a" ? " (A only)" : s.status === "only_in_b" ? " (B only)" : ""}</li>)}</ul>
              )}
              <h3 className="mb-2 text-sm font-semibold">Dates &amp; entities</h3>
              <ul className="space-y-1 text-xs text-slate-600 dark:text-slate-300">
                {Object.entries(res.entity_differences).filter(([, v]) => v.only_in_a.length || v.only_in_b.length).map(([cat, v]) => (
                  <li key={cat}><span className="font-semibold">{cat}</span>: {v.only_in_a.length > 0 && <span className="text-red-600">only A: {v.only_in_a.slice(0, 5).join(", ")} </span>}{v.only_in_b.length > 0 && <span className="text-emerald-600">only B: {v.only_in_b.slice(0, 5).join(", ")}</span>}</li>
                ))}
              </ul>
            </section>
          </div>
        </div>
      )}
    </>
  );
}

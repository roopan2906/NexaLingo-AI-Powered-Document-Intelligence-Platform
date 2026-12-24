import { Download, Languages, ListChecks, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DocSelect } from "../components/DocPicker";
import { ConfidenceBar, CopyButton, EmptyState, ErrorNote, InfoNote, PageHeader, Spinner, Tabs } from "../components/ui";
import { useProcessedDocuments } from "../hooks/useDocuments";
import { api, errorMessage } from "../services/api";
import type { ActionResponse, ClassificationResponse, EntityResponse, KeywordResponse, TranslationLanguages, TranslationResult } from "../types";
import { saveBlob } from "../utils/download";
import { LANGUAGE_NAMES } from "../utils/format";

type Tab = "entities" | "keywords" | "actions" | "classification" | "translate";
const CAT_LABEL: Record<string, string> = { PERSON: "People", ORGANIZATION: "Organizations", LOCATION: "Locations", DATE: "Dates", EMAIL: "Emails", PHONE: "Phone numbers", MONEY: "Financial values", PERCENT: "Percentages", PRODUCT: "Products", TECHNICAL_TERM: "Technical terms" };

function EntitiesTab({ docId }: { docId: number }) {
  const [data, setData] = useState<EntityResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cat, setCat] = useState("all");
  const [q, setQ] = useState("");
  useEffect(() => { setData(null); setError(null); api.entities(docId).then(setData).catch((e) => setError(errorMessage(e))); }, [docId]);
  const rows = useMemo(() => (data?.entities ?? []).filter((e) => (cat === "all" || e.category === cat) && e.text.toLowerCase().includes(q.toLowerCase())), [data, cat, q]);
  const exp = async (f: "csv" | "json") => { try { saveBlob((await api.exportEntities(docId, f)).data, `entities.${f}`); } catch (e) { setError(errorMessage(e)); } };
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Spinner className="mx-auto my-10" />;
  return (
    <div className="space-y-4">
      <InfoNote tone="warn">{data.disclaimer} NER engine: <code>{data.ner_engine ?? "n/a"}</code>.</InfoNote>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Entity categories">
        <button onClick={() => setCat("all")} className={`rounded-full px-3 py-1 text-xs font-medium ${cat === "all" ? "bg-brand-700 text-white" : "bg-slate-100 text-slate-600 dark:bg-ink-700 dark:text-slate-300"}`}>All ({data.total})</button>
        {Object.entries(data.counts).map(([c, n]) => <button key={c} onClick={() => setCat(c)} className={`rounded-full px-3 py-1 text-xs font-medium ${cat === c ? "bg-brand-700 text-white" : "bg-slate-100 text-slate-600 dark:bg-ink-700 dark:text-slate-300"}`}>{CAT_LABEL[c] ?? c} ({n})</button>)}
      </div>
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="relative flex-1"><Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" /><input aria-label="Filter entities" className="input pl-9" placeholder="Filter entities…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <button className="btn-secondary" onClick={() => exp("csv")}><Download className="h-4 w-4" />CSV</button>
        <button className="btn-secondary" onClick={() => exp("json")}><Download className="h-4 w-4" />JSON</button>
      </div>
      <div className="card overflow-x-auto">
        {rows.length === 0 ? <EmptyState icon={ListChecks} title="No entities" description="Nothing matched this filter, or none were detected." /> : (
          <table className="w-full min-w-[640px]"><thead className="border-b border-slate-200 dark:border-slate-700/60"><tr><th className="th">Category</th><th className="th">Entity</th><th className="th">Count</th><th className="th">Pages</th><th className="th">Confidence</th><th className="th">Method</th></tr></thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">{rows.map((e, i) => (
              <tr key={i}><td className="td"><span className="badge bg-slate-100 text-slate-700 dark:bg-ink-700 dark:text-slate-300">{CAT_LABEL[e.category] ?? e.category}</span></td><td className="td font-medium" title={e.context ?? ""}>{e.text}</td><td className="td tabular-nums">{e.occurrences}</td><td className="td text-xs">{e.pages.slice(0, 6).join(", ")}</td><td className="td"><ConfidenceBar value={e.confidence} /></td><td className="td text-xs text-slate-500">{e.method}</td></tr>
            ))}</tbody></table>
        )}
      </div>
    </div>
  );
}

function KeywordsTab({ docId }: { docId: number }) {
  const [data, setData] = useState<KeywordResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setData(null); setError(null); api.keywords(docId).then(setData).catch((e) => setError(errorMessage(e))); }, [docId]);
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Spinner className="mx-auto my-10" />;
  const Cloud = ({ items, title }: { items: { term: string; score?: number; count?: number }[]; title: string }) => (
    <section className="card p-5" aria-label={title}><h3 className="mb-3 text-sm font-semibold">{title}</h3>
      {items.length === 0 ? <p className="text-sm text-slate-500">None found.</p> : <div className="flex flex-wrap gap-2">{items.map((k) => {
        const w = k.score ?? Math.min(1, (k.count ?? 1) / (items[0].count || 1));
        return <span key={k.term} className="rounded-lg bg-brand-50 px-2.5 py-1 font-medium text-brand-900 dark:bg-brand-900/30 dark:text-brand-100" style={{ fontSize: `${0.75 + w * 0.5}rem`, opacity: 0.55 + w * 0.45 }} title={k.count ? `${k.count} occurrences` : `relevance ${(k.score ?? 0).toFixed(2)}`}>{k.term}{k.count ? <sup className="ml-1 text-[10px] text-slate-400">{k.count}</sup> : null}</span>;
      })}</div>}
    </section>
  );
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Cloud items={data.keywords} title="Keywords" /><Cloud items={data.keyphrases} title="Key phrases" />
      <Cloud items={data.frequent_terms} title="Frequent terms" /><Cloud items={data.technical_terms} title="Technical terms & acronyms" />
      <section className="card p-5 lg:col-span-2" aria-label="Topics"><h3 className="mb-3 text-sm font-semibold">Topics</h3>
        {data.topics.length === 0 ? <p className="text-sm text-slate-500">Not enough text to identify distinct topics.</p> : <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{data.topics.map((t, i) => (
          <div key={i} className="rounded-xl border border-slate-200 p-3 dark:border-slate-700"><div className="mb-1 flex items-center justify-between text-xs text-slate-500"><span>Topic {i + 1}</span><span>{Math.round(t.weight * 100)}% of text</span></div><div className="mb-2 h-1.5 rounded-full bg-slate-100 dark:bg-slate-700"><div className="h-full rounded-full bg-brand-600" style={{ width: `${t.weight * 100}%` }} /></div><p className="text-sm">{t.terms.join(" · ")}</p></div>
        ))}</div>}
      </section>
      <p className="text-xs text-slate-400 lg:col-span-2">Method: {data.method}</p>
    </div>
  );
}

function ActionsTab({ docId }: { docId: number }) {
  const [data, setData] = useState<ActionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setData(null); setError(null); api.actionItems(docId).then(setData).catch((e) => setError(errorMessage(e))); }, [docId]);
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Spinner className="mx-auto my-10" />;
  return (
    <div className="space-y-4">
      <InfoNote>{data.note}</InfoNote>
      <div className="card overflow-x-auto">
        {data.items.length === 0 ? <EmptyState icon={ListChecks} title="No action items found" description="No sentences with task, deadline or responsibility wording were detected." /> : (
          <table className="w-full min-w-[720px]"><thead className="border-b border-slate-200 dark:border-slate-700/60"><tr><th className="th">Task</th><th className="th">Type</th><th className="th">Assigned to</th><th className="th">Deadline</th><th className="th">Source</th><th className="th">Basis</th></tr></thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">{data.items.map((a, i) => (
              <tr key={i}><td className="td max-w-sm">{a.task}</td><td className="td"><span className="badge bg-slate-100 capitalize text-slate-700 dark:bg-ink-700 dark:text-slate-300">{a.type.replace("_", " ")}</span></td>
                <td className="td">{a.assignee ?? <span className="text-slate-400">not stated</span>}</td><td className="td whitespace-nowrap">{a.deadline ?? <span className="text-slate-400">not stated</span>}</td><td className="td">Page {a.page}</td>
                <td className="td"><span className={`badge ${a.basis === "extracted" ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300" : "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300"}`} title={a.notes.join(" ")}>{a.basis}</span></td></tr>
            ))}</tbody></table>
        )}
      </div>
      {data.important_dates.length > 0 && <section className="card p-5"><h3 className="mb-3 text-sm font-semibold">Important dates</h3><ul className="grid gap-2 sm:grid-cols-2">{data.important_dates.map((d, i) => <li key={i} className="rounded-xl bg-slate-50 p-3 text-sm dark:bg-ink-700/40"><p className="font-medium">{d.date} <span className="text-xs font-normal text-slate-400">· p. {d.pages.join(", ")}</span></p><p className="mt-0.5 text-xs text-slate-500">{d.context}</p></li>)}</ul></section>}
    </div>
  );
}

function ClassificationTab({ docId }: { docId: number }) {
  const [data, setData] = useState<ClassificationResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setData(null); setError(null); api.classify(docId).then(setData).catch((e) => setError(errorMessage(e))); }, [docId]);
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Spinner className="mx-auto my-10" />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <section className="card p-5" aria-label="Predicted category">
        <p className="text-xs uppercase tracking-wide text-slate-500">Predicted category</p>
        <p className="mt-1 text-2xl font-semibold" data-testid="category">{data.category}</p>
        <div className="mt-2"><ConfidenceBar value={data.confidence} uncertain={data.uncertain} /></div>
        {data.uncertain && <div className="mt-3"><InfoNote tone="warn">{data.note ?? "The classifier is uncertain about this document."}</InfoNote></div>}
        {data.candidates.length > 0 && <div className="mt-4"><p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Closest candidates</p><ul className="space-y-1 text-sm">{data.candidates.map((c) => <li key={c.category} className="flex items-center justify-between"><span>{c.category}</span><ConfidenceBar value={c.confidence} /></li>)}</ul></div>}
        <p className="mt-4 text-xs text-slate-400">Method: {data.method}</p>
      </section>
      <section className="card p-5" aria-label="Document overview">
        <h3 className="mb-3 text-sm font-semibold">Overview</h3>
        <dl className="grid grid-cols-2 gap-3 text-sm"><div><dt className="text-xs text-slate-500">Pages</dt><dd className="font-medium">{data.overview.pages}</dd></div><div><dt className="text-xs text-slate-500">Words</dt><dd className="font-medium">{data.overview.words.toLocaleString()}</dd></div><div><dt className="text-xs text-slate-500">Language</dt><dd className="font-medium">{data.overview.language ? LANGUAGE_NAMES[data.overview.language] ?? data.overview.language : "unknown"}</dd></div><div><dt className="text-xs text-slate-500">Type</dt><dd className="font-medium uppercase">{data.overview.file_type}</dd></div></dl>
        {data.overview.opening_text && <p className="mt-4 rounded-xl bg-slate-50 p-3 text-sm italic text-slate-600 dark:bg-ink-700/40 dark:text-slate-300">“{data.overview.opening_text}”</p>}
        <div className="mt-4 flex flex-wrap gap-1.5">{data.keywords.map((k) => <span key={k} className="badge bg-brand-50 text-brand-800 dark:bg-brand-900/30 dark:text-brand-200">{k}</span>)}</div>
      </section>
    </div>
  );
}

function TranslateTab({ docId }: { docId: number }) {
  const [langs, setLangs] = useState<TranslationLanguages | null>(null);
  const [target, setTarget] = useState("fr");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<TranslationResult | null>(null);
  useEffect(() => { api.translationLanguages().then(setLangs).catch(() => undefined); }, []);
  const run = async () => { setBusy(true); setError(null); setRes(null); try { setRes(await api.translate({ document_id: docId, target_language: target })); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); } };
  return (
    <div className="space-y-4">
      <InfoNote>Translation uses a single multilingual model ({langs?.model ?? "NLLB-200"}) loaded on first use. Supported: {langs?.languages.map((l) => l.name).join(", ") ?? "English, Tamil, Hindi, French, German, Japanese"}.</InfoNote>
      <div className="card flex flex-col gap-3 p-4 sm:flex-row sm:items-end">
        <div className="flex-1"><label htmlFor="target" className="label">Translate document to</label><select id="target" className="input" value={target} onChange={(e) => setTarget(e.target.value)}>{Object.entries(LANGUAGE_NAMES).map(([c, n]) => <option key={c} value={c}>{n}</option>)}</select></div>
        <button className="btn-primary" disabled={busy} onClick={run}>{busy ? <Spinner className="h-4 w-4" /> : <Languages className="h-4 w-4" />}Translate</button>
      </div>
      <ErrorNote message={error} />
      {res && <section className="card p-5" aria-label="Translation"><div className="mb-3 flex items-center gap-2 text-xs text-slate-500"><span>{LANGUAGE_NAMES[res.source]} → {LANGUAGE_NAMES[res.target]} · {res.engine}</span><span className="ml-auto flex gap-1"><CopyButton text={res.text} /><button className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={() => saveBlob(res.text, `translation-${res.target}.txt`)}><Download className="h-3.5 w-3.5" />Download</button></span></div><p className="whitespace-pre-wrap text-sm leading-relaxed">{res.text}</p></section>}
    </div>
  );
}

export default function Extraction() {
  const [params] = useSearchParams();
  const { docs, loading } = useProcessedDocuments();
  const [docId, setDocId] = useState<number | null>(params.get("doc") ? Number(params.get("doc")) : null);
  const [tab, setTab] = useState<Tab>("entities");
  return (
    <>
      <PageHeader title="Information extraction" description="Entities, keywords, action items, classification and translation for a single document." />
      <div className="card mb-5 p-4"><DocSelect docs={docs} loading={loading} value={docId} onChange={setDocId} /></div>
      {docId ? (
        <>
          <Tabs value={tab} onChange={setTab} tabs={[{ id: "entities", label: "Entities" }, { id: "keywords", label: "Keywords & topics" }, { id: "actions", label: "Action items" }, { id: "classification", label: "Classification" }, { id: "translate", label: "Translation" }]} />
          {tab === "entities" && <EntitiesTab docId={docId} />}
          {tab === "keywords" && <KeywordsTab docId={docId} />}
          {tab === "actions" && <ActionsTab docId={docId} />}
          {tab === "classification" && <ClassificationTab docId={docId} />}
          {tab === "translate" && <TranslateTab docId={docId} />}
        </>
      ) : <div className="card"><EmptyState icon={ListChecks} title="Select a document" description="Choose a processed document to explore what NexaLingo extracted from it." /></div>}
    </>
  );
}

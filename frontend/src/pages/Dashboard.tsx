import { CheckCircle2, FileText, GitCompare, ListChecks, MessageSquareText, Sparkles, UploadCloud } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ChartCard, DonutChart, UploadsChart } from "../components/charts";
import { EmptyState, ErrorNote, PageHeader, Skeleton, StatCard, StatusBadge } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { api, errorMessage } from "../services/api";
import type { Analytics, Overview } from "../types";
import { formatDate } from "../utils/format";

export default function Dashboard() {
  const { user } = useAuth();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [analytics, setAnalytics] = useState<Analytics | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setError(null);
    Promise.all([api.overview(), api.analytics()]).then(([o, a]) => { setOverview(o); setAnalytics(a); }).catch((e) => setError(errorMessage(e)));
  };
  useEffect(load, []);

  const cards = overview ? [
    { label: "Uploaded documents", value: overview.total_documents, icon: UploadCloud },
    { label: "Processed documents", value: overview.processed_documents, icon: CheckCircle2 },
    { label: "Summaries generated", value: overview.total_summaries, icon: Sparkles },
    { label: "Questions asked", value: overview.total_questions, icon: MessageSquareText },
    { label: "Documents compared", value: overview.total_comparisons, icon: GitCompare },
    { label: "Extracted entities", value: overview.total_entities, icon: ListChecks },
  ] : [];

  return (
    <>
      <PageHeader
        title={`Welcome${user ? `, ${user.full_name.split(" ")[0]}` : ""}`}
        description="A live overview of your documents and AI analysis."
        actions={<Link to="/upload" className="btn-primary"><UploadCloud className="h-4 w-4" />Upload documents</Link>}
      />
      <ErrorNote message={error} onRetry={load} />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {overview ? cards.map((c) => <StatCard key={c.label} {...c} />) : Array.from({ length: 6 }).map((_, i) => <div key={i} className="card p-5"><Skeleton className="h-4 w-1/2" /><Skeleton className="mt-4 h-8 w-1/3" /></div>)}
      </div>

      {overview && overview.total_documents === 0 ? (
        <div className="card mt-6">
          <EmptyState icon={FileText} title="Your workspace is empty" description="Upload a PDF, Word document, text file or scanned image. NexaLingo extracts the text, classifies it and prepares it for chat and search."
            action={<Link to="/upload" className="btn-primary"><UploadCloud className="h-4 w-4" />Upload your first document</Link>} />
        </div>
      ) : analytics && (
        <>
          <div className="mt-6 grid gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2"><ChartCard title="Documents uploaded" subtitle="Last 30 days" empty={analytics.uploads_over_time.every((d) => d.uploads === 0)}><UploadsChart data={analytics.uploads_over_time} /></ChartCard></div>
            <ChartCard title="Document types" empty={!analytics.type_distribution.length}><DonutChart data={analytics.type_distribution} /></ChartCard>
          </div>
          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <ChartCard title="Categories" empty={!analytics.category_distribution.length}><DonutChart data={analytics.category_distribution} /></ChartCard>
            <section className="card p-5 lg:col-span-2" aria-label="Recent documents">
              <div className="mb-3 flex items-center justify-between"><h3 className="text-sm font-semibold text-slate-900 dark:text-white">Recent documents</h3><Link to="/documents" className="text-xs font-medium text-brand-700 hover:underline dark:text-brand-300">View all</Link></div>
              <ul className="divide-y divide-slate-100 dark:divide-slate-700/60">
                {analytics.recent_documents.map((d) => (
                  <li key={d.id} className="flex items-center gap-3 py-2.5">
                    <FileText className="h-4 w-4 shrink-0 text-slate-400" />
                    <Link to={`/documents/${d.id}`} className="min-w-0 flex-1 truncate text-sm font-medium hover:text-brand-700 dark:hover:text-brand-300">{d.filename}</Link>
                    <span className="hidden text-xs text-slate-400 sm:block">{formatDate(d.created_at)}</span>
                    <StatusBadge status={d.status} />
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </>
      )}
    </>
  );
}

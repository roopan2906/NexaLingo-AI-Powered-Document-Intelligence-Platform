import { BarChart3 } from "lucide-react";
import { useEffect, useState } from "react";
import { ChartCard, DonutChart, HBarChart, UploadsChart } from "../components/charts";
import { EmptyState, ErrorNote, PageHeader, Spinner } from "../components/ui";
import { api, errorMessage } from "../services/api";
import type { Analytics } from "../types";
import { formatBytes } from "../utils/format";

export default function AnalyticsPage() {
  const [data, setData] = useState<Analytics | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.analytics().then(setData).catch((e) => setError(errorMessage(e))); }, []);

  if (error) return <ErrorNote message={error} />;
  if (!data) return <div className="flex justify-center py-20"><Spinner className="h-8 w-8 text-brand-600" /></div>;
  const s = data.processing_stats;
  const empty = data.type_distribution.length === 0;

  return (
    <>
      <PageHeader title="Insights & Analytics" description="Real usage and processing statistics computed from your account's data." />
      {empty ? (
        <div className="card"><EmptyState icon={BarChart3} title="No analytics yet" description="Charts appear as soon as you upload and analyse documents." /></div>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
            {[["Pages", s.total_pages], ["Words", s.total_words.toLocaleString()], ["Chunks indexed", s.total_chunks], ["OCR pages", s.ocr_pages], ["Storage", formatBytes(s.total_storage_bytes)]].map(([k, v]) => (
              <div key={k as string} className="card p-4"><p className="text-xs text-slate-500">{k}</p><p className="mt-1 text-xl font-semibold text-slate-900 dark:text-white">{v}</p></div>
            ))}
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <ChartCard title="Documents uploaded over time" subtitle="Last 30 days" empty={data.uploads_over_time.every((d) => d.uploads === 0)}><UploadsChart data={data.uploads_over_time} /></ChartCard>
            <ChartCard title="Most used features" empty={!data.feature_usage.length} emptyText="Use a feature to see it here"><HBarChart data={data.feature_usage} /></ChartCard>
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <ChartCard title="Document types"><DonutChart data={data.type_distribution} /></ChartCard>
            <ChartCard title="Document categories" empty={!data.category_distribution.length}><DonutChart data={data.category_distribution} /></ChartCard>
            <ChartCard title="Processing status"><DonutChart data={data.status_distribution} /></ChartCard>
          </div>
          <ChartCard title="Average processing time per stage" subtitle="Milliseconds, completed runs" empty={!s.stage_avg_ms.length}>
            <HBarChart data={s.stage_avg_ms.map((x) => ({ name: x.stage, value: x.avg_ms }))} color="#6366f1" unit=" ms" />
          </ChartCard>
        </div>
      )}
    </>
  );
}

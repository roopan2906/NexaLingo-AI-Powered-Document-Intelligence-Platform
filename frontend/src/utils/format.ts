export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
export function formatDate(iso: string): string {
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
export function formatDateTime(iso: string): string {
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  return d.toLocaleString(undefined, { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
export const pct = (v: number) => `${Math.round(v * 100)}%`;
export const SUMMARY_LABELS: Record<string, string> = {
  short: "Short summary", detailed: "Detailed summary", executive: "Executive summary",
  bullets: "Bullet points", chapter_wise: "Chapter-wise", key_findings: "Key findings",
};
export const LANGUAGE_NAMES: Record<string, string> = { en: "English", ta: "Tamil", hi: "Hindi", fr: "French", de: "German", ja: "Japanese" };

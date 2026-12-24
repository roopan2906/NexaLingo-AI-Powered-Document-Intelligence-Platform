export function LogoMark({ className = "h-9 w-9" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden>
      <rect width="64" height="64" rx="16" fill="#0e7490" />
      <path d="M18 46V18h6l16 20V18h6v28h-6L24 26v20z" fill="#fff" />
      <circle cx="48" cy="16" r="5" fill="#67e8f9" />
    </svg>
  );
}
export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <LogoMark />
      {!compact && (
        <div className="leading-tight">
          <div className="text-lg font-semibold tracking-tight text-slate-900 dark:text-white">Nexa<span className="text-brand-600 dark:text-brand-400">Lingo</span></div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400">Document intelligence</div>
        </div>
      )}
    </div>
  );
}

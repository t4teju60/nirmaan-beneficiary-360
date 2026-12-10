import { useEffect, useState, type ReactNode } from "react";

export function Card({ title, actions, icon, children, className = "" }: { title?: ReactNode; actions?: ReactNode; icon?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 px-5 py-3.5 border-b border-slate-100/90">
          <div className="flex items-center gap-2 min-w-0">
            {icon && <span className="text-slate-500 shrink-0">{icon}</span>}
            <h2 className="h2 truncate">{title}</h2>
          </div>
          <div className="flex flex-wrap gap-2">{actions}</div>
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function Spinner({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="flex items-center gap-2.5 text-sm text-slate-500 py-6" role="status">
      <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-blue-600 border-t-transparent" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <div className="rounded-xl border border-rose-200 bg-rose-50/90 px-3.5 py-2.5 text-sm text-rose-700 flex flex-wrap items-center justify-between gap-2 shadow-2xs" role="alert">
      <span>{(error as Error).message || String(error)}</span>
      {onRetry && <button className="btn-secondary" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="text-sm text-slate-400 py-8 text-center">{children}</div>;
}

const TONES: Record<string, string> = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  red: "bg-rose-50 text-rose-700 ring-rose-600/20",
  amber: "bg-amber-50 text-amber-800 ring-amber-600/20",
  blue: "bg-sky-50 text-sky-700 ring-sky-600/20",
  indigo: "bg-indigo-50 text-indigo-700 ring-indigo-600/20",
  gray: "bg-slate-100 text-slate-700 ring-slate-500/20",
  purple: "bg-violet-50 text-violet-700 ring-violet-600/20",
};

const DOT_TONES: Record<string, string> = {
  green: "bg-emerald-500",
  red: "bg-rose-500",
  amber: "bg-amber-500",
  blue: "bg-sky-500",
  indigo: "bg-indigo-500",
  gray: "bg-slate-400",
  purple: "bg-violet-500",
};

export function Badge({ tone = "gray", children, title }: { tone?: keyof typeof TONES | string; children: ReactNode; title?: string }) {
  return <span title={title} className={`badge ${TONES[tone] || TONES.gray}`}>{children}</span>;
}

const STATUS_TONE: Record<string, string> = {
  active: "blue", completed: "green", dropped_out: "red", on_hold: "amber", terminated: "red",
  open: "indigo", contacted: "blue", enrolled: "green", declined: "gray", dismissed: "gray",
  pending: "amber", confirmed: "green", rejected: "gray",
  auto_linked: "green", new_master: "blue", pending_review: "amber", linked_manual: "purple", unmatched: "gray",
  queued: "gray", running: "blue", done: "green", failed: "red", sent: "green", dry_run: "blue",
  skipped_no_consent: "amber", skipped_no_contact: "amber", skipped_opted_out: "amber", skipped_duplicate: "gray",
  pending_review_ocr: "amber", verified: "green",
};

export function StatusBadge({ status }: { status?: string | null }) {
  if (!status) return null;
  const tone = STATUS_TONE[status] || "gray";
  return (
    <Badge tone={tone}>
      <span className={`h-1.5 w-1.5 rounded-full ${DOT_TONES[tone] || DOT_TONES.gray}`} />
      {status.replace(/_/g, " ")}
    </Badge>
  );
}

// Validated categorical slots (dataviz reference palette 1-3): CVD-safe as a set. Orange and aqua sit below
// 3:1 on white, so a program colour is always shown next to its name, never alone.
export const PROGRAM_COLORS: Record<string, string> = { SA: "#257de0", SD: "#f47230", IH: "#00b894" };
export const PROGRAM_NAMES: Record<string, string> = { SA: "School Adoption", SD: "Skill Development", IH: "Impact Hiring" };

export function ProgramChip({ code }: { code: string }) {
  const color = PROGRAM_COLORS[code] || "#64748b";
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-slate-200/90 bg-white px-2.5 py-0.5 text-xs font-medium text-slate-700 shadow-2xs transition-colors hover:border-slate-300"
      title={PROGRAM_NAMES[code]}
    >
      <span className="h-2 w-2 rounded-full ring-2 ring-white" style={{ background: color, boxShadow: `0 0 0 1px ${color}33` }} />
      {code}
    </span>
  );
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-600 pt-4 border-t border-slate-100 mt-3">
      <span className="text-xs font-medium text-slate-500">
        {total === 0 ? "No results" : `${(page - 1) * pageSize + 1}-${Math.min(page * pageSize, total)} of ${total.toLocaleString()}`}
      </span>
      <div className="flex gap-1.5 items-center">
        <button className="btn-secondary text-xs" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        <span className="px-2.5 text-xs font-medium text-slate-600">Page {page} / {pages}</span>
        <button className="btn-secondary text-xs" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
      </div>
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 bg-slate-950/45 backdrop-blur-xs flex items-start justify-center overflow-y-auto p-3 md:p-6" onClick={onClose}>
      <div className={`card animate-page-in w-full ${wide ? "max-w-4xl" : "max-w-lg"} mt-4 md:mt-10 shadow-2xl`} onClick={(e) => e.stopPropagation()} role="dialog">
        <header className="flex items-center justify-between px-5 py-3.5 border-b border-slate-100">
          <h2 className="h2">{title}</h2>
          <button className="h-7 w-7 rounded-lg inline-flex items-center justify-center text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition" onClick={onClose} aria-label="Close">x</button>
        </header>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export type StatTone = "emerald" | "blue" | "violet" | "amber" | "rose" | "indigo" | "teal";

const STAT_TONE: Record<StatTone, { badge: string; hint: string; glow: string }> = {
  emerald: { badge: "bg-gradient-to-br from-emerald-500 to-teal-600 text-white shadow-emerald-500/25", hint: "text-emerald-600", glow: "from-emerald-500/10" },
  blue: { badge: "bg-gradient-to-br from-blue-500 to-sky-600 text-white shadow-blue-500/25", hint: "text-blue-600", glow: "from-blue-500/10" },
  violet: { badge: "bg-gradient-to-br from-violet-500 to-purple-600 text-white shadow-violet-500/25", hint: "text-violet-600", glow: "from-violet-500/10" },
  amber: { badge: "bg-gradient-to-br from-amber-500 to-orange-500 text-white shadow-amber-500/25", hint: "text-amber-600", glow: "from-amber-500/10" },
  rose: { badge: "bg-gradient-to-br from-rose-500 to-pink-600 text-white shadow-rose-500/25", hint: "text-rose-600", glow: "from-rose-500/10" },
  indigo: { badge: "bg-gradient-to-br from-indigo-500 to-blue-600 text-white shadow-indigo-500/25", hint: "text-indigo-600", glow: "from-indigo-500/10" },
  teal: { badge: "bg-gradient-to-br from-teal-500 to-cyan-600 text-white shadow-teal-500/25", hint: "text-teal-600", glow: "from-teal-500/10" },
};

export function Stat({
  label,
  value,
  hint,
  icon,
  tone = "blue",
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon?: ReactNode;
  tone?: StatTone;
}) {
  const t = STAT_TONE[tone] || STAT_TONE.blue;
  return (
    <div className="card relative overflow-hidden px-4 py-3.5 transition-all duration-200 hover:-translate-y-0.5 hover:border-slate-300/80">
      <div className={`pointer-events-none absolute -right-6 -top-6 h-20 w-20 rounded-full bg-gradient-to-br ${t.glow} to-transparent blur-xl`} />
      <div className="relative flex items-center gap-3.5">
        {icon && (
          <div className={`h-11 w-11 shrink-0 rounded-full flex items-center justify-center shadow-md ${t.badge}`}>
            {icon}
          </div>
        )}
        <div className="min-w-0 flex-1">
          <div className="text-xs font-medium text-slate-500 truncate">{label}</div>
          <div className="text-2xl font-bold tracking-tight text-slate-900 mt-0.5 tabular-nums">{value}</div>
          {hint && <div className={`text-xs font-medium mt-0.5 truncate ${t.hint}`}>{hint}</div>}
        </div>
      </div>
    </div>
  );
}

const AVATAR_GRADIENTS = [
  "from-blue-500 to-indigo-600",
  "from-emerald-500 to-teal-600",
  "from-violet-500 to-purple-600",
  "from-amber-500 to-orange-500",
  "from-rose-500 to-pink-600",
  "from-cyan-500 to-sky-600",
];

export function Avatar({ name, seed = 0, size = "sm" }: { name?: string | null; seed?: number; size?: "sm" | "md" }) {
  const src = (name || "?").trim();
  const parts = src.split(/\s+/);
  const initials = parts.length >= 2 ? (parts[0][0] + parts[1][0]).toUpperCase() : src.slice(0, 2).toUpperCase();
  const hash = src.split("").reduce((acc, ch) => acc + ch.charCodeAt(0), seed);
  const grad = AVATAR_GRADIENTS[Math.abs(hash) % AVATAR_GRADIENTS.length];
  const dims = size === "md" ? "h-9 w-9 text-xs" : "h-7 w-7 text-[11px]";
  return (
    <span className={`inline-flex shrink-0 items-center justify-center rounded-full bg-gradient-to-br ${grad} font-semibold text-white shadow-2xs ${dims}`}>
      {initials}
    </span>
  );
}

export function fmtDate(s?: string | null) {
  if (!s) return "-";
  const d = new Date(s.length === 10 ? s + "T00:00:00" : s);
  if (isNaN(d.getTime())) return s;
  return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

export function fmtDateTime(s?: string | null) {
  if (!s) return "-";
  const d = new Date(s);
  return isNaN(d.getTime()) ? s : d.toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

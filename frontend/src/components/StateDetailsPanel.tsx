import { useState } from "react";
import { Badge, Empty, PROGRAM_COLORS, ProgramChip, StatusBadge } from "./ui";
import type { GeoStateDetail, GeoStateSummary, PlanningMode } from "../lib/geo";

type TabKey = "overview" | "districts" | "projects";

type Props = {
  detail: GeoStateDetail | undefined;
  selectedState: string | null;
  mode: PlanningMode;
  loading: boolean;
  compareMode: boolean;
  compareState: string | null;
  compareDetail: GeoStateSummary | undefined;
  onCloseSelection: () => void;
  onClearCompare: () => void;
};

const fmt = (n: number | null | undefined) => (n ?? 0).toLocaleString("en-IN");

function StatCard({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="rounded-xl border border-slate-200/80 bg-slate-50/60 p-3.5 transition-all duration-200 hover:bg-white hover:border-emerald-200">
      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{label}</div>
      <div className="text-2xl font-bold tracking-tight text-slate-900 mt-1">{value}</div>
      {hint && <div className="text-[11px] text-slate-500 mt-0.5">{hint}</div>}
    </div>
  );
}

function CompareMiniCard({ item, accent }: { item: GeoStateSummary; accent: string }) {
  return (
    <div className={`rounded-xl border p-3.5 bg-white ${accent}`}>
      <div className="text-sm font-bold text-slate-900 truncate">{item.state}</div>
      <div className="grid grid-cols-2 gap-2 mt-2.5 text-xs">
        <div>
          <div className="text-[10px] uppercase text-slate-400 font-semibold">Beneficiaries</div>
          <div className="text-base font-bold text-slate-900">{fmt(item.total_beneficiaries)}</div>
        </div>
        <div>
          <div className="text-[10px] uppercase text-slate-400 font-semibold">Active Projects</div>
          <div className="text-base font-bold text-slate-900">{fmt(item.active_projects)}</div>
        </div>
        <div>
          <div className="text-[10px] uppercase text-slate-400 font-semibold">Schools Adopted</div>
          <div className="text-sm font-semibold text-slate-800">{fmt(item.schools_adopted)}</div>
        </div>
        <div>
          <div className="text-[10px] uppercase text-slate-400 font-semibold">Milestones</div>
          <div className="text-sm font-semibold text-slate-800">{fmt(item.milestones_completed)}</div>
        </div>
        <div>
          <div className="text-[10px] uppercase text-slate-400 font-semibold">Transition Rate</div>
          <div className="text-sm font-semibold text-emerald-700">{item.transition_rate}%</div>
        </div>
        <div>
          <div className="text-[10px] uppercase text-slate-400 font-semibold">Districts</div>
          <div className="text-sm font-semibold text-slate-800">{fmt(item.districts_covered)}</div>
        </div>
      </div>
      <div className="mt-2.5 pt-2 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
        <span>SA: {fmt(item.by_program.school_adoption)}</span>
        <span>SD: {fmt(item.by_program.skill_development)}</span>
        <span>IH: {fmt(item.by_program.impact_hiring)}</span>
      </div>
    </div>
  );
}

export default function StateDetailsPanel({
  detail,
  selectedState,
  mode,
  loading,
  compareMode,
  compareState,
  compareDetail,
  onCloseSelection,
  onClearCompare,
}: Props) {
  const [tab, setTab] = useState<TabKey>("overview");

  if (loading && !detail) {
    return (
      <div className="card p-5 space-y-4 animate-pulse" aria-label="Loading state details">
        <div className="h-6 w-44 rounded bg-slate-200" />
        <div className="h-4 w-60 rounded bg-slate-100" />
        <div className="grid grid-cols-2 gap-3">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="h-20 rounded-xl bg-slate-100" />
          ))}
        </div>
        <div className="h-28 rounded-xl bg-slate-100" />
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="card p-5">
        <Empty>Select a state or adjust filters to inspect geographical metrics.</Empty>
      </div>
    );
  }

  const programBars = [
    { code: "SA", label: "School Adoption", count: detail.by_program.school_adoption, color: PROGRAM_COLORS.SA },
    { code: "SD", label: "Skill Development", count: detail.by_program.skill_development, color: PROGRAM_COLORS.SD },
    { code: "IH", label: "Impact Hiring", count: detail.by_program.impact_hiring, color: PROGRAM_COLORS.IH },
  ];
  const maxProg = Math.max(1, ...programBars.map((p) => p.count));
  const maxDist = Math.max(1, ...(detail.top_districts || []).map((d) => d.beneficiaries));

  return (
    <div key={`${selectedState || "India"}-${mode}`} className="card p-5 space-y-4 animate-page-in">
      {/* Header */}
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-emerald-700">
            {selectedState ? "Selected State" : "National Summary"}
          </div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900 truncate mt-0.5">
            {selectedState ? detail.state : "India Totals"}
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            {selectedState
              ? `Aggregated metrics for ${detail.state}`
              : `${detail.states_covered ?? 0} states with active beneficiary records`}
          </p>
        </div>
        {selectedState && (
          <button
            type="button"
            className="h-8 w-8 shrink-0 rounded-lg inline-flex items-center justify-center border border-slate-200 bg-white text-slate-500 hover:text-slate-900 hover:bg-slate-50 active:scale-95 focus:outline-none focus:ring-2 focus:ring-emerald-500/40 transition-all duration-200 cursor-pointer"
            onClick={onCloseSelection}
            aria-label="Close state details"
            title="Return to India totals"
          >
            ×
          </button>
        )}
      </div>

      {/* Compare Mode side-by-side mini cards */}
      {compareMode && selectedState && compareState && compareDetail && (
        <div className="rounded-xl bg-slate-50/90 border border-slate-200/80 p-3 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-600">State Comparison</span>
            <button
              type="button"
              className="text-xs font-medium text-slate-500 hover:text-slate-800 transition-colors duration-200 cursor-pointer"
              onClick={onClearCompare}
            >
              Clear compare
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <CompareMiniCard item={detail} accent="border-slate-900/30" />
            <CompareMiniCard item={compareDetail} accent="border-sky-500/40" />
          </div>
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 rounded-xl bg-slate-100/90 p-1" role="tablist" aria-label="State details tabs">
        {([
          ["overview", "Overview"],
          ["districts", "Districts"],
          ["projects", "Projects"],
        ] as [TabKey, string][]).map(([key, label]) => {
          const active = tab === key;
          return (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(key)}
              className={`flex-1 rounded-lg px-3 py-1.5 text-xs font-semibold transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-emerald-500/40 cursor-pointer ${
                active
                  ? "bg-emerald-600 text-white shadow-xs"
                  : "text-slate-600 hover:text-slate-900 hover:bg-white/60"
              }`}
            >
              {label}
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      {tab === "overview" && (
        <div className="space-y-4">
          {detail.total_beneficiaries === 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-800">
              No beneficiary records found for {detail.state} under the current filters.
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <StatCard label="Total Beneficiaries" value={fmt(detail.total_beneficiaries)} />
            <StatCard label="Active Projects" value={fmt(detail.active_projects)} />
            <StatCard label="Schools Adopted" value={fmt(detail.schools_adopted)} />
            <StatCard label="Milestones Completed" value={fmt(detail.milestones_completed)} />
            <StatCard label="Transition Rate" value={`${detail.transition_rate}%`} hint="2+ programs" />
            <StatCard label="Districts Covered" value={fmt(detail.districts_covered)} />
          </div>

          {/* Program split bars */}
          <div className="rounded-xl border border-slate-200/80 p-3.5 space-y-2.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Beneficiaries by Program
            </div>
            {programBars.map((p) => {
              const pct = detail.total_beneficiaries > 0 ? Math.round((100 * p.count) / maxProg) : 0;
              const share = detail.total_beneficiaries > 0 ? Math.round((100 * p.count) / detail.total_beneficiaries) : 0;
              return (
                <div key={p.code} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-700">{p.label}</span>
                    <span className="font-semibold text-slate-900">
                      {fmt(p.count)} <span className="text-slate-400 font-normal">({share}%)</span>
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full rounded-full transition-all duration-300"
                      style={{ width: `${pct}%`, backgroundColor: p.color }}
                    />
                  </div>
                </div>
              );
            })}
          </div>

          {/* Gap mode planning insights */}
          {mode === "gap" && (
            <div className="space-y-3 pt-1">
              <div className="rounded-xl border border-amber-200/90 bg-amber-50/40 p-3.5 space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-amber-800">
                  Top Gaps — {detail.state}
                </div>
                {detail.gaps.length === 0 ? (
                  <p className="text-xs text-slate-600">No major gaps flagged under current filters.</p>
                ) : (
                  <ul className="space-y-2">
                    {detail.gaps.map((g, idx) => (
                      <li key={idx} className="rounded-lg bg-white border border-amber-100 p-2.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-800">{g.title}</span>
                          <Badge tone={g.severity === "high" ? "red" : "amber"}>{g.severity}</Badge>
                        </div>
                        <p className="text-slate-600 mt-0.5">{g.detail}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-xl border border-slate-200/80 bg-white p-3.5 space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-600">
                  Suggested Next Districts
                </div>
                {detail.suggested_next_districts.length === 0 ? (
                  <p className="text-xs text-slate-500">Select a state to view district expansion suggestions.</p>
                ) : (
                  <ul className="divide-y divide-slate-100">
                    {detail.suggested_next_districts.map((s) => (
                      <li key={s.district} className="py-2 first:pt-0 last:pb-0 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-800">{s.district}</span>
                          <span className="text-slate-500">{s.active_projects} active projects</span>
                        </div>
                        <div className="text-slate-500 mt-0.5">{s.reason}</div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {tab === "districts" && (
        <div className="space-y-4">
          {!detail.has_district_data ? (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600 text-center">
              District data is missing for this selection — district drill down is disabled.
            </div>
          ) : (
            <>
              <div className="space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Top 5 Districts by Beneficiaries
                </div>
                {detail.top_districts.map((d) => (
                  <div key={`top-${d.district}`} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium text-slate-800 truncate">{d.district}</span>
                      <span className="font-semibold text-slate-900">{fmt(d.beneficiaries)}</span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-emerald-600 transition-all duration-300"
                        style={{ width: `${Math.round((100 * d.beneficiaries) / maxDist)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>

              <div className="space-y-2 pt-2 border-t border-slate-100">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Bottom 5 Districts by Beneficiaries
                </div>
                {detail.bottom_districts.map((d) => (
                  <div key={`bot-${d.district}`} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium text-slate-800 truncate">{d.district}</span>
                      <span className="font-semibold text-slate-900">{fmt(d.beneficiaries)}</span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-amber-500 transition-all duration-300"
                        style={{ width: `${Math.max(4, Math.round((100 * d.beneficiaries) / maxDist))}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      )}

      {tab === "projects" && (
        <div className="space-y-2.5">
          {detail.projects.length === 0 ? (
            <Empty>No active projects found in {detail.state} for the selected filters.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100 max-h-[420px] overflow-y-auto pr-1">
              {detail.projects.map((p, idx) => (
                <li key={`${p.name}-${p.program}-${idx}`} className="py-2.5 first:pt-0 last:pb-0 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-slate-800 truncate">{p.name}</div>
                    <div className="flex items-center gap-2 mt-1">
                      <ProgramChip code={p.program} />
                      <StatusBadge status={p.status} />
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-sm font-bold text-slate-900">{fmt(p.beneficiaries)}</div>
                    <div className="text-[11px] text-slate-400">beneficiaries</div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}


import { useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { ErrorBox } from "../components/ui";
import IndiaChoroplethMap from "../components/IndiaChoroplethMap";
import StateDetailsPanel from "../components/StateDetailsPanel";
import {
  GAP_METRICS,
  METRICS,
  PROGRAM_FILTERS,
  TIME_RANGES,
  type GapMetricKey,
  type GeoStateDetail,
  type GeoStatesResponse,
  type MetricKey,
  type PlanningMode,
  type ProgramFilter,
  type TimeRangeFilter,
} from "../lib/geo";

export default function Geography() {
  const [metric, setMetric] = useState<MetricKey>("total_beneficiaries");
  const [program, setProgram] = useState<ProgramFilter>("");
  const [timeRange, setTimeRange] = useState<TimeRangeFilter>("all");
  const [mode, setMode] = useState<PlanningMode>("reach");
  const [gapMetric, setGapMetric] = useState<GapMetricKey>("zero_projects");
  const [selectedState, setSelectedState] = useState<string | null>(null);
  const [compareMode, setCompareMode] = useState(false);
  const [compareState, setCompareState] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [resetTick, setResetTick] = useState(0);

  const statesQuery = useQuery({
    queryKey: ["geo-states", program, timeRange],
    queryFn: () =>
      api<GeoStatesResponse>("/api/geo/states", {
        query: { program: program || undefined, time_range: timeRange },
      }),
    placeholderData: keepPreviousData,
  });

  const detailQuery = useQuery({
    queryKey: ["geo-state-detail", selectedState, program, timeRange],
    enabled: selectedState !== null,
    queryFn: () =>
      api<GeoStateDetail>(`/api/geo/states/${encodeURIComponent(selectedState!)}`, {
        query: { program: program || undefined, time_range: timeRange },
      }),
    placeholderData: keepPreviousData,
  });

  const allStates = statesQuery.data?.states || [];
  const aliases = statesQuery.data?.aliases || {};
  const activeDetail = selectedState ? detailQuery.data : statesQuery.data?.india_totals;

  const compareDetail = useMemo(
    () => (compareState ? allStates.find((s) => s.state === compareState) : undefined),
    [allStates, compareState],
  );

  const availableStateNames = useMemo(() => {
    const names = new Set<string>(allStates.map((s) => s.state));
    Object.values(aliases).forEach((c) => names.add(c));
    return [...names].sort();
  }, [allStates, aliases]);

  const searchMatches = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    return availableStateNames.filter((n) => n.toLowerCase().includes(q)).slice(0, 6);
  }, [searchQuery, availableStateNames]);

  const handleSelectState = (stateName: string, shiftKey: boolean) => {
    if (shiftKey || (compareMode && selectedState && stateName !== selectedState)) {
      if (!selectedState) {
        setSelectedState(stateName);
      } else if (stateName === selectedState) {
        setSelectedState(null);
        setCompareState(null);
      } else {
        setCompareMode(true);
        setCompareState(stateName);
      }
      return;
    }

    if (selectedState === stateName) {
      setSelectedState(null);
      setCompareState(null);
    } else {
      setSelectedState(stateName);
      if (compareState === stateName) setCompareState(null);
    }
  };

  const handleResetView = () => {
    setSelectedState(null);
    setCompareMode(false);
    setCompareState(null);
    setSearchQuery("");
    setResetTick((t) => t + 1);
  };

  const emptyFilterResult = !statesQuery.isLoading && (statesQuery.data?.india_totals?.total_beneficiaries ?? 0) === 0;

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="h1">Geographical Analysis</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            State and district reach, program distribution, and expansion gap planning across India
          </p>
        </div>
        <button
          type="button"
          className="btn-secondary transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-emerald-500/40"
          onClick={handleResetView}
        >
          Reset View
        </button>
      </div>

      {/* Filter Bar */}
      <div className="card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Metric Switcher (segmented control) */}
          <div className="space-y-1">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Metric</div>
            <div
              className="inline-flex flex-wrap rounded-xl bg-slate-100 p-1 gap-1"
              role="group"
              aria-label="Metric switcher"
            >
              {METRICS.map((m) => {
                const active = metric === m.key;
                return (
                  <button
                    key={m.key}
                    type="button"
                    disabled={mode === "gap"}
                    aria-pressed={active}
                    onClick={() => setMetric(m.key)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-emerald-500/40 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer ${
                      active
                        ? "bg-white text-emerald-700 shadow-xs"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    {m.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Time Range Dropdown */}
          <div className="w-full sm:w-48 space-y-1">
            <label htmlFor="geo-time-range" className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 block">
              Time Range
            </label>
            <select
              id="geo-time-range"
              className="input transition-all duration-200"
              value={timeRange}
              onChange={(e) => setTimeRange(e.target.value as TimeRangeFilter)}
            >
              {TIME_RANGES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Program Filter Pills */}
        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 mr-1">Program</span>
          {PROGRAM_FILTERS.map((p) => {
            const active = program === p.value;
            return (
              <button
                key={p.label}
                type="button"
                aria-pressed={active}
                onClick={() => setProgram(p.value)}
                className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-emerald-500/40 active:scale-[0.98] cursor-pointer ${
                  active
                    ? "bg-emerald-600 text-white shadow-xs hover:bg-emerald-700"
                    : "bg-emerald-50/80 text-emerald-900 hover:bg-emerald-100"
                }`}
              >
                {p.label}
              </button>
            );
          })}
        </div>
      </div>

      <ErrorBox error={statesQuery.error || detailQuery.error} onRetry={() => statesQuery.refetch()} />

      {/* Main 2-column grid (65% map / 35% details on desktop, stacked on mobile) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Left Column (~65% -> 8 of 12 cols on lg) */}
        <div className="lg:col-span-8 card p-4 md:p-5 space-y-3">
          {/* Controls above the map: Reach/Gap toggle, Gap sub-selector, State Search, Compare toggle */}
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-xl bg-slate-100 p-1" role="group" aria-label="Planning mode">
                <button
                  type="button"
                  aria-pressed={mode === "reach"}
                  onClick={() => setMode("reach")}
                  className={`rounded-lg px-3 py-1 text-xs font-semibold transition-all duration-200 cursor-pointer ${
                    mode === "reach" ? "bg-emerald-600 text-white shadow-xs" : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  Reach
                </button>
                <button
                  type="button"
                  aria-pressed={mode === "gap"}
                  onClick={() => setMode("gap")}
                  className={`rounded-lg px-3 py-1 text-xs font-semibold transition-all duration-200 cursor-pointer ${
                    mode === "gap" ? "bg-amber-600 text-white shadow-xs" : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  Gap
                </button>
              </div>

              {mode === "gap" && (
                <select
                  aria-label="Gap indicator"
                  className="input w-auto text-xs py-1.5 transition-all duration-200"
                  value={gapMetric}
                  onChange={(e) => setGapMetric(e.target.value as GapMetricKey)}
                >
                  {GAP_METRICS.map((g) => (
                    <option key={g.key} value={g.key}>
                      {g.label}
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {/* Search state input */}
              <div className="relative">
                <input
                  type="search"
                  className="input w-48 text-xs py-1.5"
                  placeholder="Find a state..."
                  aria-label="Find a state by name"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && searchMatches.length > 0) {
                      setSelectedState(searchMatches[0]);
                    }
                  }}
                />
                {searchMatches.length > 0 && (
                  <div className="absolute left-0 right-0 mt-1 z-30 rounded-xl border border-slate-200 bg-white shadow-lg overflow-hidden">
                    {searchMatches.map((st) => (
                      <button
                        key={st}
                        type="button"
                        className="w-full text-left px-3 py-1.5 text-xs text-slate-700 hover:bg-emerald-50 hover:text-emerald-800 transition-colors cursor-pointer"
                        onClick={() => {
                          setSelectedState(st);
                          setSearchQuery(st);
                        }}
                      >
                        {st}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Compare toggle & second state selector */}
              <button
                type="button"
                aria-pressed={compareMode}
                disabled={!selectedState}
                onClick={() => {
                  if (compareMode) {
                    setCompareMode(false);
                    setCompareState(null);
                  } else {
                    setCompareMode(true);
                  }
                }}
                title={selectedState ? "Compare with a second state (or Shift+Click a state on the map)" : "Select a state first to compare"}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold border transition-all duration-200 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer ${
                  compareMode
                    ? "bg-sky-600 text-white border-sky-600"
                    : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                }`}
              >
                Compare
              </button>

              {compareMode && selectedState && (
                <select
                  aria-label="Second state to compare"
                  className="input w-44 text-xs py-1.5"
                  value={compareState || ""}
                  onChange={(e) => setCompareState(e.target.value || null)}
                >
                  <option value="">Pick 2nd state (or Shift+Click)</option>
                  {allStates
                    .filter((s) => s.state !== selectedState)
                    .map((s) => (
                      <option key={s.state} value={s.state}>
                        {s.state}
                      </option>
                    ))}
                </select>
              )}
            </div>
          </div>

          <IndiaChoroplethMap
            key={resetTick}
            states={allStates}
            aliases={aliases}
            metric={metric}
            mode={mode}
            gapMetric={gapMetric}
            selectedState={selectedState}
            compareState={compareState}
            searchQuery={searchQuery}
            loading={statesQuery.isLoading}
            emptyFilterResult={emptyFilterResult}
            onSelectState={handleSelectState}
            onResetView={handleResetView}
          />
        </div>

        {/* Right Column (~35% -> 4 of 12 cols on lg) */}
        <div className="lg:col-span-4">
          <StateDetailsPanel
            detail={activeDetail}
            selectedState={selectedState}
            mode={mode}
            loading={statesQuery.isLoading || (selectedState !== null && detailQuery.isLoading)}
            compareMode={compareMode}
            compareState={compareState}
            compareDetail={compareDetail}
            onCloseSelection={() => {
              setSelectedState(null);
              setCompareState(null);
              setCompareMode(false);
            }}
            onClearCompare={() => {
              setCompareMode(false);
              setCompareState(null);
            }}
          />
        </div>
      </div>
    </div>
  );
}


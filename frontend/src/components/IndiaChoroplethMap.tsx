import { useEffect, useMemo, useRef, useState } from "react";
import geojsonRaw from "../assets/india_states.geojson?raw";
import {
  GAP_METRICS,
  METRICS,
  choroplethColor,
  formatMetricValue,
  gapValue,
  metricValue,
  projectIndiaGeoJson,
  type GapMetricKey,
  type GeoFeatureCollection,
  type GeoStateSummary,
  type MetricKey,
  type PlanningMode,
} from "../lib/geo";

const INDIA_FC = JSON.parse(geojsonRaw) as GeoFeatureCollection;

type Props = {
  states: GeoStateSummary[];
  aliases: Record<string, string>;
  metric: MetricKey;
  mode: PlanningMode;
  gapMetric: GapMetricKey;
  selectedState: string | null;
  compareState: string | null;
  searchQuery: string;
  loading: boolean;
  emptyFilterResult: boolean;
  onSelectState: (state: string, shiftKey: boolean) => void;
  onResetView: () => void;
};

type HoverInfo = {
  state: string;
  valueLabel: string;
  rankLabel: string;
  x: number;
  y: number;
};

export default function IndiaChoroplethMap({
  states,
  aliases,
  metric,
  mode,
  gapMetric,
  selectedState,
  compareState,
  searchQuery,
  loading,
  emptyFilterResult,
  onSelectState,
  onResetView,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState<[number, number]>([0, 0]);
  const [dragging, setDragging] = useState(false);
  const dragStart = useRef<{ x: number; y: number; px: number; py: number } | null>(null);
  const [hover, setHover] = useState<HoverInfo | null>(null);
  const [hoveredState, setHoveredState] = useState<string | null>(null);
  const [focusedState, setFocusedState] = useState<string | null>(null);
  const warnedRef = useRef<Set<string>>(new Set());

  const projected = useMemo(() => projectIndiaGeoJson(INDIA_FC, aliases), [aliases]);

  useEffect(() => {
    if (!import.meta.env.DEV || projected.unmatched.length === 0) return;
    for (const name of projected.unmatched) {
      if (!warnedRef.current.has(name)) {
        warnedRef.current.add(name);
        console.warn(`[Geography] Unmatched GeoJSON state name: "${name}"`);
      }
    }
  }, [projected.unmatched]);

  const byState = useMemo(() => {
    const m = new Map<string, GeoStateSummary>();
    for (const s of states) m.set(s.state, s);
    return m;
  }, [states]);

  const { minVal, maxVal, ranks } = useMemo(() => {
    const vals: { state: string; v: number }[] = [];
    for (const s of states) {
      const v = mode === "reach" ? metricValue(s, metric) : gapValue(s, gapMetric);
      vals.push({ state: s.state, v });
    }
    vals.sort((a, b) => b.v - a.v || a.state.localeCompare(b.state));
    const rankMap = new Map<string, number>();
    vals.forEach((item, idx) => {
      if (item.v > 0) rankMap.set(item.state, idx + 1);
    });
    const positives = vals.map((x) => x.v).filter((v) => v > 0);
    return {
      minVal: positives.length ? Math.min(...positives) : 0,
      maxVal: positives.length ? Math.max(...positives) : 0,
      ranks: rankMap,
    };
  }, [states, metric, mode, gapMetric]);

  const activeMetricLabel =
    mode === "reach"
      ? METRICS.find((m) => m.key === metric)?.label || "Total Beneficiaries"
      : GAP_METRICS.find((g) => g.key === gapMetric)?.label || "Gap Need";

  const activeCount = ranks.size;
  const searchNorm = searchQuery.trim().toLowerCase();

  // Paint hovered/selected states last so their border and subtle zoom sit cleanly above neighbors.
  const orderedShapes = useMemo(() => {
    const rank = (st: string) => {
      if (selectedState === st) return 4;
      if (compareState === st) return 3;
      if (hoveredState === st || focusedState === st) return 2;
      if (searchNorm && st.toLowerCase().includes(searchNorm)) return 1;
      return 0;
    };
    return [...projected.shapes].sort((a, b) => rank(a.canonicalState) - rank(b.canonicalState));
  }, [projected.shapes, selectedState, compareState, hoveredState, focusedState, searchNorm]);

  const handleMouseMove = (e: React.MouseEvent, canonicalState: string) => {
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    if (dragging && dragStart.current) {
      setPan([dragStart.current.px + (e.clientX - dragStart.current.x), dragStart.current.py + (e.clientY - dragStart.current.y)]);
      return;
    }
    const row = byState.get(canonicalState);
    const val = mode === "reach" ? metricValue(row, metric) : gapValue(row, gapMetric);
    const rank = ranks.get(canonicalState);
    const rankLabel = rank ? `Rank #${rank} of ${activeCount}` : "No active records";
    setHover({
      state: canonicalState,
      valueLabel: formatMetricValue(val, mode, gapMetric),
      rankLabel,
      x: e.clientX - rect.left,
      y: e.clientY - rect.top,
    });
  };

  const handleResetMap = () => {
    setZoom(1);
    setPan([0, 0]);
    onResetView();
  };

  if (loading && states.length === 0) {
    return (
      <div className="relative h-[460px] md:h-[580px] rounded-2xl bg-slate-100/80 animate-pulse flex items-center justify-center border border-slate-200/70" aria-label="Loading map">
        <div className="text-center space-y-2">
          <div className="h-10 w-10 rounded-full border-3 border-emerald-500 border-t-transparent animate-spin mx-auto" />
          <div className="text-xs font-medium text-slate-500">Loading India map & state metrics...</div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col rounded-2xl bg-gradient-to-b from-slate-50/90 to-emerald-50/20 border border-slate-200/80 overflow-hidden select-none">
      <div
        ref={containerRef}
        className="relative h-[420px] md:h-[520px] overflow-hidden"
        onMouseMove={(e) => {
          if (dragging && dragStart.current) {
            setPan([dragStart.current.px + (e.clientX - dragStart.current.x), dragStart.current.py + (e.clientY - dragStart.current.y)]);
          }
        }}
        onMouseUp={() => {
          setDragging(false);
          dragStart.current = null;
        }}
        onMouseLeave={() => {
          setDragging(false);
          dragStart.current = null;
          setHover(null);
          setHoveredState(null);
        }}
      >
        {/* Zoom controls */}
        <div className="absolute top-3 right-3 z-20 flex flex-col gap-1.5 bg-white/95 backdrop-blur-xs rounded-xl border border-slate-200/90 p-1.5 shadow-sm">
          <button
            type="button"
            className="h-8 w-8 rounded-lg flex items-center justify-center text-slate-700 hover:bg-emerald-50 hover:text-emerald-700 active:scale-95 focus:outline-none focus:ring-2 focus:ring-emerald-500/40 disabled:opacity-40 transition-all duration-200 cursor-pointer font-semibold"
            onClick={() => setZoom((z) => Math.min(3, +(z + 0.35).toFixed(2)))}
            disabled={zoom >= 3}
            aria-label="Zoom in"
            title="Zoom in"
          >
            +
          </button>
          <button
            type="button"
            className="h-8 w-8 rounded-lg flex items-center justify-center text-slate-700 hover:bg-emerald-50 hover:text-emerald-700 active:scale-95 focus:outline-none focus:ring-2 focus:ring-emerald-500/40 disabled:opacity-40 transition-all duration-200 cursor-pointer font-semibold"
            onClick={() => setZoom((z) => Math.max(0.85, +(z - 0.35).toFixed(2)))}
            disabled={zoom <= 0.85}
            aria-label="Zoom out"
            title="Zoom out"
          >
            −
          </button>
          <button
            type="button"
            className="h-8 w-8 rounded-lg flex items-center justify-center text-slate-600 hover:bg-emerald-50 hover:text-emerald-700 active:scale-95 focus:outline-none focus:ring-2 focus:ring-emerald-500/40 transition-all duration-200 cursor-pointer text-xs font-medium"
            onClick={handleResetMap}
            aria-label="Reset map zoom"
            title="Reset map zoom & selection"
          >
            1×
          </button>
        </div>

        {/* SVG Choropleth */}
        <svg
          viewBox={`0 0 ${projected.width} ${projected.height}`}
          className={`w-full h-full ${dragging ? "cursor-grabbing" : "cursor-grab"}`}
          role="img"
          aria-label="India states choropleth map"
          onMouseDown={(e) => {
            if (e.button !== 0) return;
            dragStart.current = { x: e.clientX, y: e.clientY, px: pan[0], py: pan[1] };
          }}
          onMouseMove={(e) => {
            if (dragStart.current && Math.hypot(e.clientX - dragStart.current.x, e.clientY - dragStart.current.y) > 4) {
              setDragging(true);
            }
          }}
        >
          <g
            style={{
              transform: `translate(${pan[0]}px, ${pan[1]}px) scale(${zoom})`,
              transformOrigin: "center center",
              transition: dragging ? "none" : "transform 200ms ease-out",
            }}
          >
            {orderedShapes.map((shape) => {
              const st = shape.canonicalState;
              const row = byState.get(st);
              const val = mode === "reach" ? metricValue(row, metric) : gapValue(row, gapMetric);
              const isSelected = selectedState === st;
              const isCompare = compareState === st;
              const isHovered = hoveredState === st;
              const isFocused = focusedState === st;
              const isSearchHit = searchNorm.length > 0 && st.toLowerCase().includes(searchNorm);
              const dimmedBySearch = searchNorm.length > 0 && !isSearchHit && !isSelected && !isCompare;
              const fill = choroplethColor(val, minVal, maxVal, mode);
              const scaleVal = isSelected ? 1.04 : isCompare ? 1.025 : isHovered || isFocused ? 1.02 : 1;

              return (
                <path
                  key={shape.rawName}
                  d={shape.path}
                  data-state={st}
                  tabIndex={0}
                  role="button"
                  aria-label={`${st}: ${formatMetricValue(val, mode, gapMetric)}`}
                  aria-pressed={isSelected}
                  className="outline-none focus:outline-none focus-visible:outline-none"
                  fill={fill}
                  fillOpacity={dimmedBySearch ? 0.35 : 1}
                  stroke={isSelected ? "#0f172a" : isCompare ? "#0284c7" : isSearchHit ? "#059669" : isHovered || isFocused ? "#1e293b" : "#94a3b8"}
                  strokeWidth={isSelected ? 2.4 : isCompare ? 2.1 : isHovered || isFocused || isSearchHit ? 1.8 : 0.75}
                  style={{
                    cursor: "pointer",
                    outline: "none",
                    transform: scaleVal !== 1 ? `scale(${scaleVal})` : undefined,
                    transformOrigin: `${shape.centroid[0]}px ${shape.centroid[1]}px`,
                    transition: "transform 150ms ease, fill 150ms ease, fill-opacity 150ms ease, stroke 150ms ease, stroke-width 150ms ease, filter 150ms ease",
                    filter: isSelected
                      ? "drop-shadow(0 3px 6px rgba(15, 23, 42, 0.25)) brightness(1.04)"
                      : isHovered || isFocused
                        ? "drop-shadow(0 2px 4px rgba(15, 23, 42, 0.16)) brightness(1.08)"
                        : undefined,
                  }}
                  onMouseEnter={(e) => {
                    setHoveredState(st);
                    handleMouseMove(e, st);
                  }}
                  onMouseMove={(e) => handleMouseMove(e, st)}
                  onMouseLeave={() => {
                    setHoveredState(null);
                    setHover(null);
                  }}
                  onFocus={() => setFocusedState(st)}
                  onBlur={() => setFocusedState((cur) => (cur === st ? null : cur))}
                  onClick={(e) => {
                    if (dragging) return;
                    e.stopPropagation();
                    onSelectState(st, e.shiftKey);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onSelectState(st, e.shiftKey);
                    }
                  }}
                />
              );
            })}
          </g>
        </svg>

        {/* Empty filter overlay */}
        {emptyFilterResult && (
          <div className="absolute top-3 left-3 z-20 rounded-xl bg-white/95 border border-amber-200 px-3.5 py-2 text-xs text-amber-800 shadow-sm">
            No records match the selected filters. Try widening the time range or program filter.
          </div>
        )}

        {/* Cursor Tooltip */}
        {hover && !dragging && (
          <div
            className="pointer-events-none absolute z-30 rounded-xl bg-slate-900/95 text-white px-3 py-2 shadow-lg text-xs whitespace-nowrap"
            style={{
              left: Math.min(hover.x + 14, (containerRef.current?.clientWidth || 500) - 180),
              top: Math.max(8, hover.y - 54),
            }}
            role="tooltip"
          >
            <div className="font-semibold text-white">{hover.state}</div>
            <div className="text-emerald-300 font-medium mt-0.5">
              {activeMetricLabel}: {hover.valueLabel}
            </div>
            <div className="text-slate-300 text-[11px]">{hover.rankLabel}</div>
          </div>
        )}
      </div>

      {/* Docked Legend footer (never overlaps the map) */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white/95 border-t border-slate-200/80 px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            {activeMetricLabel}
          </span>
          <div className="flex items-center gap-2 text-[11px] font-medium text-slate-600">
            <span>Low ({formatMetricValue(minVal, mode, gapMetric)})</span>
            <div
              className="h-2.5 w-32 sm:w-40 rounded-full border border-slate-200/80"
              style={{
                background:
                  mode === "reach"
                    ? "linear-gradient(90deg, #dcfce7 0%, #22c55e 50%, #14532d 100%)"
                    : "linear-gradient(90deg, #fef3c7 0%, #f59e0b 50%, #b91c1c 100%)",
              }}
            />
            <span>High ({formatMetricValue(maxVal, mode, gapMetric)})</span>
          </div>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-slate-500">
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-xs bg-slate-100 border border-slate-300" /> No data
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-xs border-2 border-slate-900" /> Selected
          </span>
        </div>
      </div>
    </div>
  );
}


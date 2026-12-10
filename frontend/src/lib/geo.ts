/** Types, color scales, alias resolution, and Mercator SVG projection for /geography. */

export type MetricKey =
  | "total_beneficiaries"
  | "active_projects"
  | "milestones_completed"
  | "districts_covered";

export type GapMetricKey = "zero_projects" | "low_milestones" | "low_coverage";
export type PlanningMode = "reach" | "gap";
export type ProgramFilter = "" | "SA" | "SD" | "IH";
export type TimeRangeFilter = "all" | "12m" | "6m" | "3m";

export type GeoProgramBreakdown = {
  school_adoption: number;
  skill_development: number;
  impact_hiring: number;
};

export type GeoGapMetrics = {
  zero_project_districts: number;
  low_milestone_pct: number;
  low_coverage_pct: number;
};

export type GeoStateSummary = {
  state: string;
  total_beneficiaries: number;
  by_program: GeoProgramBreakdown;
  active_projects: number;
  schools_adopted: number;
  milestones_completed: number;
  districts_covered: number;
  transition_rate: number;
  gap_metrics: GeoGapMetrics;
};

export type GeoDistrictRow = {
  district: string;
  beneficiaries: number;
  active_projects: number;
  milestones_completed: number;
};

export type GeoProjectRow = {
  name: string;
  program: string;
  program_name: string;
  status: string;
  beneficiaries: number;
  centre?: string;
  cohort?: string;
};

export type GeoGapItem = {
  title: string;
  detail: string;
  severity: "high" | "medium" | "low";
  metric: string;
  value: number;
};

export type GeoNextDistrict = {
  district: string;
  reason: string;
  beneficiaries: number;
  active_projects: number;
};

export type GeoStateDetail = GeoStateSummary & {
  states_covered?: number;
  has_district_data: boolean;
  top_districts: GeoDistrictRow[];
  bottom_districts: GeoDistrictRow[];
  projects: GeoProjectRow[];
  gaps: GeoGapItem[];
  suggested_next_districts: GeoNextDistrict[];
};

export type GeoStatesResponse = {
  states: GeoStateSummary[];
  india_totals: GeoStateDetail;
  aliases: Record<string, string>;
  filters: { program: string | null; time_range: string };
};

export const METRICS: { key: MetricKey; label: string }[] = [
  { key: "total_beneficiaries", label: "Total Beneficiaries" },
  { key: "active_projects", label: "Active Projects" },
  { key: "milestones_completed", label: "Milestones Completed" },
  { key: "districts_covered", label: "Districts Covered" },
];

export const GAP_METRICS: { key: GapMetricKey; label: string; unit: string }[] = [
  { key: "zero_projects", label: "Districts with Zero Projects", unit: "" },
  { key: "low_milestones", label: "Low Milestone Completion", unit: "%" },
  { key: "low_coverage", label: "Low Coverage", unit: "%" },
];

export const PROGRAM_FILTERS: { value: ProgramFilter; label: string }[] = [
  { value: "", label: "All" },
  { value: "SA", label: "School Adoption" },
  { value: "SD", label: "Skill Development" },
  { value: "IH", label: "Impact Hiring" },
];

export const TIME_RANGES: { value: TimeRangeFilter; label: string }[] = [
  { value: "all", label: "All Time" },
  { value: "12m", label: "Last 12 Months" },
  { value: "6m", label: "Last 6 Months" },
  { value: "3m", label: "Last 3 Months" },
];

export function metricValue(row: GeoStateSummary | undefined, metric: MetricKey): number {
  if (!row) return 0;
  return row[metric] ?? 0;
}

export function gapValue(row: GeoStateSummary | undefined, gapMetric: GapMetricKey): number {
  if (!row) return gapMetric === "zero_projects" ? 0 : 100;
  if (gapMetric === "zero_projects") return row.gap_metrics.zero_project_districts;
  if (gapMetric === "low_milestones") return row.gap_metrics.low_milestone_pct;
  return row.gap_metrics.low_coverage_pct;
}

export function formatMetricValue(val: number, mode: PlanningMode, gapMetric: GapMetricKey): string {
  if (mode === "gap" && gapMetric !== "zero_projects") {
    return `${val.toFixed(1)}%`;
  }
  return Math.round(val).toLocaleString("en-IN");
}

function lerpChannel(a: number, b: number, t: number): number {
  return Math.round(a + (b - a) * t);
}

function lerpHex(hexA: string, hexB: string, t: number): string {
  const clamp = Math.max(0, Math.min(1, t));
  const a = [parseInt(hexA.slice(1, 3), 16), parseInt(hexA.slice(3, 5), 16), parseInt(hexA.slice(5, 7), 16)];
  const b = [parseInt(hexB.slice(1, 3), 16), parseInt(hexB.slice(3, 5), 16), parseInt(hexB.slice(5, 7), 16)];
  return `rgb(${lerpChannel(a[0], b[0], clamp)}, ${lerpChannel(a[1], b[1], clamp)}, ${lerpChannel(a[2], b[2], clamp)})`;
}

/** Single-hue green gradient for Reach; amber-to-red gradient for Gap. */
export function choroplethColor(val: number, min: number, max: number, mode: PlanningMode): string {
  if (mode === "reach") {
    if (val <= 0 || max <= 0) return "#f1f5f9";
    // Use sqrt normalization so smaller active states remain clearly distinguishable from 0 while Karnataka stays deepest green.
    const ratio = max === min ? 1 : Math.sqrt(Math.max(0, val - min) / Math.max(1, max - min));
    return ratio < 0.5
      ? lerpHex("#dcfce7", "#22c55e", ratio * 2)
      : lerpHex("#22c55e", "#14532d", (ratio - 0.5) * 2);
  }
  if (val <= 0 || max <= 0) return "#fef9c3";
  const ratio = max === min ? 0.65 : Math.max(0, Math.min(1, (val - min) / Math.max(0.001, max - min)));
  return ratio < 0.5
    ? lerpHex("#fef3c7", "#f59e0b", ratio * 2)
    : lerpHex("#f59e0b", "#b91c1c", (ratio - 0.5) * 2);
}

// ------------------------------------------------------------------ GeoJSON projection

export type GeoFeature = {
  type: "Feature";
  properties: { code?: string; name?: string; ST_NM?: string };
  geometry:
    | { type: "Polygon"; coordinates: number[][][] }
    | { type: "MultiPolygon"; coordinates: number[][][][] };
};

export type GeoFeatureCollection = {
  type: "FeatureCollection";
  features: GeoFeature[];
};

export type ProjectedStateShape = {
  rawName: string;
  canonicalState: string;
  matched: boolean;
  path: string;
  centroid: [number, number];
};

const SVG_W = 680;
const SVG_H = 740;
const PAD = 24;

function mercatorY(latDeg: number): number {
  const rad = (Math.max(-85, Math.min(85, latDeg)) * Math.PI) / 180;
  return Math.log(Math.tan(Math.PI / 4 + rad / 2));
}

export function resolveGeoName(rawName: string, aliases: Record<string, string>): { canonical: string; matched: boolean } {
  const clean = rawName.trim();
  const key = clean.toLowerCase();
  if (aliases[key]) return { canonical: aliases[key], matched: true };
  // Also allow direct canonical match if aliases table uses canonical values
  const vals = Object.values(aliases);
  const direct = vals.find((v) => v.toLowerCase() === key);
  if (direct) return { canonical: direct, matched: true };
  return { canonical: clean, matched: false };
}

export function projectIndiaGeoJson(
  fc: GeoFeatureCollection,
  aliases: Record<string, string>,
): { shapes: ProjectedStateShape[]; width: number; height: number; unmatched: string[] } {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;

  const ringsList: number[][][][] = [];
  for (const f of fc.features) {
    const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    ringsList.push(polys.flat());
    for (const poly of polys) {
      for (const ring of poly) {
        for (const [lon, lat] of ring) {
          const mx = (lon * Math.PI) / 180;
          const my = -mercatorY(lat);
          if (mx < minX) minX = mx;
          if (mx > maxX) maxX = mx;
          if (my < minY) minY = my;
          if (my > maxY) maxY = my;
        }
      }
    }
  }

  const spanX = maxX - minX || 1;
  const spanY = maxY - minY || 1;
  const scale = Math.min((SVG_W - PAD * 2) / spanX, (SVG_H - PAD * 2) / spanY);
  const offX = (SVG_W - spanX * scale) / 2;
  const offY = (SVG_H - spanY * scale) / 2;

  const projectPt = (lon: number, lat: number): [number, number] => {
    const x = offX + ((lon * Math.PI) / 180 - minX) * scale;
    const y = offY + (-mercatorY(lat) - minY) * scale;
    return [Math.round(x * 10) / 10, Math.round(y * 10) / 10];
  };

  const unmatched: string[] = [];
  const hasAliases = Object.keys(aliases).length > 0;

  const shapes: ProjectedStateShape[] = fc.features.map((f, idx) => {
    const rawName = (f.properties.name || f.properties.ST_NM || f.properties.code || `Feature ${idx}`).trim();
    const res = resolveGeoName(rawName, aliases);
    if (hasAliases && !res.matched) {
      unmatched.push(rawName);
    }

    const rings = ringsList[idx];
    let sumX = 0;
    let sumY = 0;
    let ptCount = 0;
    const pathParts: string[] = [];

    for (const ring of rings) {
      if (ring.length < 2) continue;
      const pts = ring.map(([lon, lat]) => projectPt(lon, lat));
      for (const [x, y] of pts) {
        sumX += x;
        sumY += y;
        ptCount += 1;
      }
      const seg = pts.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x},${y}`).join("");
      pathParts.push(`${seg}Z`);
    }

    return {
      rawName,
      canonicalState: res.canonical,
      matched: res.matched,
      path: pathParts.join(" "),
      centroid: ptCount ? [sumX / ptCount, sumY / ptCount] : [SVG_W / 2, SVG_H / 2],
    };
  });

  return { shapes, width: SVG_W, height: SVG_H, unmatched };
}


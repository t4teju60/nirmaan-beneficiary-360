import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Sankey, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { AddPersonButton, BulkUploadButton } from "../components/AddData";
import { ErrorBox, PROGRAM_COLORS, PROGRAM_NAMES, Spinner, fmtDateTime } from "../components/ui";

const CODES = ["SA", "SD", "IH"];
// Status colours are reserved for state and always shown with a label.
const STATUS = [
  { key: "completed", label: "Completed", color: "#0aac23" },
  { key: "active", label: "Active", color: "#94a3b8" },
  { key: "on_hold", label: "On hold", color: "#fbb315" },
  { key: "dropped_out", label: "Dropped out", color: "#dc3c3d" },
];
const JOURNEY_NODE_COLORS: Record<string, { color: string; light: string }> = {
  "School Adoption": { color: "#257de0", light: "#83bcff" },
  "Skill Development": { color: "#f47230", light: "#ffc078" },
  "Impact Hiring": { color: "#00a884", light: "#5eead4" },
  "Left school": { color: "#e11d48", light: "#fda4af" },
  "Still in school": { color: "#0284c7", light: "#7dd3fc" },
  "Finished school, not yet skilling": { color: "#7c3aed", light: "#c4b5fd" },
  "Left training": { color: "#e11d48", light: "#fda4af" },
  "Trained, not yet hired": { color: "#059669", light: "#6ee7b7" },
};
const fmt = (n: number | null | undefined) => (n ?? 0).toLocaleString("en-IN");
const pct = (a: number, b: number) => (b ? Math.round((100 * a) / b) : 0);

export default function Dashboard() {
  const [program, setProgram] = useState("");
  const [district, setDistrict] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [year, setYear] = useState("");
  const [years, setYears] = useState<string[]>([]);
  const q = useQuery({
    queryKey: ["dashboard", program, district, stateFilter, year],
    queryFn: () => api<any>("/api/dashboard", {
      query: { program, district, state: stateFilter, date_from: year ? `${year}-01-01` : "", date_to: year ? `${year}-12-31` : "" },
    }),
    placeholderData: keepPreviousData,
    refetchInterval: 15000,
  });
  // keep the year list stable while filtering
  useEffect(() => {
    const ys = [...new Set<string>((q.data?.trend || []).map((r: any) => r.month.slice(0, 4)))];
    if (ys.length) setYears((old) => [...new Set([...old, ...ys])].sort().reverse());
  }, [q.data]);

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  const k = d.kpis;
  const filtered = !!(program || district || stateFilter || year);

  return (
    <div className={`mx-auto max-w-7xl space-y-6 transition-opacity ${q.isFetching ? "opacity-80" : ""}`}>
      {/* header */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">Overview</h1>
            <p className="text-sm text-slate-500 mt-0.5">
              {fmt(k.beneficiaries)} people from {fmt(k.source_records)} records across {Object.values(k.records_per_portal).filter((n: any) => n > 0).length} sources
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <BulkUploadButton />
            <AddPersonButton />
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200/80 bg-white/80 px-3.5 py-2.5 shadow-2xs">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 mr-1">Filters</span>
          <Select value={program} onChange={setProgram} label="Program"
            options={[["", "All programs"], ...d.programs.map((p: any) => [p.code, p.name])]} />
          <Select value={district} onChange={setDistrict} label="District"
            options={[["", "All districts"], ...(d.districts || []).map((x: string) => [x, x])]} />
          <Select value={stateFilter} onChange={setStateFilter} label="State"
            options={[["", "All states"], ...(d.states || []).map((x: string) => [x, x])]} />
          <Select value={year} onChange={setYear} label="Enrollment year"
            options={[["", "All years"], ...years.map((y) => [y, y])]} />
          {filtered && (
            <button className="text-xs font-medium text-rose-600 hover:text-rose-700 hover:bg-rose-50 rounded-lg px-2.5 py-1.5 transition cursor-pointer" onClick={() => { setProgram(""); setDistrict(""); setStateFilter(""); setYear(""); }}>
              Clear
            </button>
          )}
        </div>
      </div>

      {/* headline numbers */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Tile
          label="People"
          value={fmt(k.beneficiaries)}
          tone="emerald"
          icon={
            <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z" />
            </svg>
          }
        />
        <Tile
          label="In more than one program"
          value={fmt(k.multi_program)}
          tone="blue"
          icon={
            <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1" />
            </svg>
          }
        />
        <Tile
          label="Ready for the next stage"
          value={fmt(k.open_suggestions)}
          hint="Review suggestions"
          to="/suggestions"
          tone="violet"
          icon={
            <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z" />
            </svg>
          }
        />
        <Tile
          label="Possible duplicates"
          value={fmt(k.review_queue)}
          hint="Open review queue"
          to="/review"
          tone="amber"
          icon={
            <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2" />
            </svg>
          }
        />
      </div>

      {/* journey */}
      <Panel title="The journey" subtitle="How people move from school, to skilling, to a job">
        <Journey funnel={d.funnel} />
      </Panel>

      {/* trend + status */}
      <div className="grid grid-cols-1 lg:grid-cols-6 gap-4">
        <Panel title="New enrollments per year" className="lg:col-span-3" right={<Legend items={CODES.map((c) => [PROGRAM_NAMES[c], PROGRAM_COLORS[c]])} />}>
          <YearTrend rows={d.trend} />
        </Panel>
        <Panel title="Where people are in each program" className="lg:col-span-3" right={<Legend items={STATUS.map((s) => [s.label, s.color])} />}>
          <div className="grid gap-3 md:grid-cols-[minmax(150px,1fr)_minmax(0,1.2fr)] items-center">
            <StatusPie status={d.status} />
            <StatusList status={d.status} />
          </div>
        </Panel>
      </div>

      {/* districts, data health, activity */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Panel title="Top districts">
          <Districts rows={d.geography} />
        </Panel>
        <Panel title="Data health" subtitle="Share of portal records">
          <DataHealth q={d.quality} />
        </Panel>
        <Panel title="Recent activity" right={<Link to="/audit" className="text-xs text-slate-500 hover:text-slate-800">Audit log →</Link>}>
          <Activity items={d.activity} />
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ building blocks

function Select({ value, onChange, options, label }: { value: string; onChange: (v: string) => void; options: string[][]; label: string }) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}
      className={`w-full sm:w-auto rounded-lg border px-3 py-1.5 text-sm bg-white transition-all focus:outline-none focus:ring-4 focus:ring-blue-500/10 ${value ? "border-blue-300 text-blue-700 bg-blue-50/50 font-medium" : "border-slate-200 text-slate-600 hover:border-slate-300"}`}>
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
}

function Panel({ title, subtitle, right, children, className = "" }: { title: string; subtitle?: string; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card p-5 ${className}`}>
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4 pb-3 border-b border-slate-100">
        <div>
          <h2 className="text-sm font-semibold text-slate-800 tracking-tight">{title}</h2>
          {subtitle && <p className="text-xs text-slate-500 mt-0.5">{subtitle}</p>}
        </div>
        {right}
      </div>
      {children}
    </section>
  );
}

const TILE_TONE: Record<string, { badge: string; hint: string; glow: string }> = {
  emerald: { badge: "bg-gradient-to-br from-emerald-500 to-teal-600 text-white shadow-emerald-500/25", hint: "text-emerald-600", glow: "from-emerald-500/12" },
  blue: { badge: "bg-gradient-to-br from-blue-500 to-sky-600 text-white shadow-blue-500/25", hint: "text-blue-600", glow: "from-blue-500/12" },
  violet: { badge: "bg-gradient-to-br from-violet-500 to-purple-600 text-white shadow-violet-500/25", hint: "text-violet-600", glow: "from-violet-500/12" },
  amber: { badge: "bg-gradient-to-br from-amber-500 to-orange-500 text-white shadow-amber-500/25", hint: "text-amber-600", glow: "from-amber-500/12" },
};

function Tile({ label, value, hint, to, icon, tone = "emerald" }: { label: string; value: string; hint?: string; to?: string; icon?: ReactNode; tone?: string }) {
  const t = TILE_TONE[tone] || TILE_TONE.emerald;
  const body = (
    <div className={`card relative overflow-hidden px-5 py-4 h-full transition-all duration-200 hover:-translate-y-0.5 ${to ? "hover:border-blue-300/80" : ""}`}>
      <div className={`pointer-events-none absolute -right-6 -top-6 h-24 w-24 rounded-full bg-gradient-to-br ${t.glow} to-transparent blur-xl`} />
      <div className="relative flex items-center gap-4">
        {icon && (
          <div className={`h-12 w-12 shrink-0 rounded-full flex items-center justify-center shadow-md ${t.badge}`}>
            {icon}
          </div>
        )}
        <div className="min-w-0 flex-1">
          <div className="text-xs font-medium text-slate-500">{label}</div>
          <div className="text-2xl font-bold tracking-tight text-slate-900 mt-0.5 tabular-nums">{value}</div>
          {hint && <div className={`text-xs font-medium mt-0.5 ${t.hint}`}>{hint}{to && " →"}</div>}
        </div>
      </div>
    </div>
  );
  return to ? <Link to={to} className="block">{body}</Link> : body;
}

function Legend({ items }: { items: string[][] }) {
  return (
    <div className="flex flex-wrap justify-end gap-x-3 gap-y-1">
      {items.map(([name, color]) => (
        <span key={name} className="flex items-center gap-1.5 text-xs text-slate-600">
          <span className="h-2 w-2 rounded-full" style={{ background: color }} />{name}
        </span>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ journey

function Journey({ funnel }: { funnel: any }) {
  const [hoveredNode, setHoveredNode] = useState<string | null>(null);
  const f = funnel.flows;
  const waiting = funnel.eligible_not_enrolled || {};
  const people: Record<string, number> = Object.fromEntries(funnel.stages.map((s: any) => [s.code, s.people]));
  // Keep branch nodes in the same order as their links to avoid crossed flows.
  const nodes = [
    { name: PROGRAM_NAMES.SA }, { name: PROGRAM_NAMES.SD },
    { name: "Still in school" }, { name: "Finished school, not yet skilling" },
    { name: PROGRAM_NAMES.IH }, { name: "Left school" }, { name: "Left training" },
    { name: "Trained, not yet hired" },
  ];
  const links = [
    { source: 0, target: 1, value: f["SA->SD"] }, { source: 0, target: 4, value: f["SA->IH (direct)"] },
    { source: 0, target: 5, value: f["SA dropped out"] }, { source: 0, target: 2, value: f["SA still active"] },
    { source: 0, target: 3, value: f["SA completed, not yet in SD"] },
    { source: 1, target: 4, value: f["SD->IH"] }, { source: 1, target: 6, value: f["SD dropped out"] },
    { source: 1, target: 7, value: f["SD active / completed, not yet in IH"] },
  ].filter((l) => l.value > 0);
  const used = new Set(links.flatMap((l) => [l.source, l.target]));
  const keep = nodes.map((_, i) => i).filter((i) => used.has(i));
  const idx = new Map(keep.map((i, j) => [i, j]));
  const data = { nodes: keep.map((i) => nodes[i]), links: links.map((l) => ({ ...l, source: idx.get(l.source)!, target: idx.get(l.target)! })) };

  return (
    <div>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 mb-4">
        {CODES.map((c) => (
          <div
            key={c}
            className="rounded-xl border px-3.5 py-2.5 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md motion-reduce:transition-none"
            style={{ borderColor: `${PROGRAM_COLORS[c]}35`, background: `linear-gradient(135deg, ${PROGRAM_COLORS[c]}14, #ffffff 78%)` }}
          >
            <div className="flex items-center gap-2 text-xs font-medium text-slate-600">
              <span className="h-2.5 w-2.5 rounded-full ring-4 ring-white/80" style={{ background: PROGRAM_COLORS[c], boxShadow: `0 0 0 1px ${PROGRAM_COLORS[c]}33` }} />
              {PROGRAM_NAMES[c]}
            </div>
            <div className="mt-1 text-xl font-bold tracking-tight text-slate-900 tabular-nums">
              {fmt(people[c])}<span className="ml-1.5 text-xs font-medium text-slate-500">people</span>
            </div>
          </div>
        ))}
      </div>
      {data.links.length === 0 ? (
        <div className="h-64 flex items-center justify-center text-sm text-slate-400">No movement between programs for this filter.</div>
      ) : (
        <div className="overflow-x-auto rounded-2xl border border-slate-200/80 bg-gradient-to-br from-slate-50 via-white to-sky-50/70 p-2 shadow-inner">
          <div className="min-w-[560px] md:min-w-0">
            <ResponsiveContainer width="100%" height={300}>
              <Sankey
                data={data}
                nodeWidth={14}
                nodePadding={30}
                iterations={64}
                sort={false}
                margin={{ top: 12, right: 250, bottom: 12, left: 12 }}
                title="Beneficiary journey through program stages"
                desc="Flow width represents the number of people moving through each program stage. Hover a stage or flow to highlight its connections."
                link={(props) => {
                  const sourceName = props.payload.source.name;
                  const targetName = props.payload.target.name;
                  const color = JOURNEY_NODE_COLORS[sourceName]?.color || "#64748b";
                  const emphasized = !hoveredNode || hoveredNode === sourceName || hoveredNode === targetName;
                  return (
                    <path
                      d={`M${props.sourceX},${props.sourceY}C${props.sourceControlX},${props.sourceY} ${props.targetControlX},${props.targetY} ${props.targetX},${props.targetY}`}
                      fill="none"
                      stroke={color}
                      strokeWidth={props.linkWidth}
                      strokeOpacity={emphasized ? 0.34 : 0.06}
                      strokeLinecap="round"
                      className="transition-all duration-200 motion-reduce:transition-none"
                      style={{ filter: emphasized ? `drop-shadow(0 1px 4px ${color}35)` : undefined }}
                      onMouseEnter={() => setHoveredNode(sourceName)}
                      onMouseLeave={() => setHoveredNode(null)}
                    />
                  );
                }}
                node={({ x, y, width, height, index, payload }) => {
                  const palette = JOURNEY_NODE_COLORS[payload.name] || { color: "#64748b", light: "#cbd5e1" };
                  const nodeHeight = Math.max(height, 8);
                  const nodeY = y - (nodeHeight - height) / 2;
                  const connected = !hoveredNode || payload.name === hoveredNode || data.links.some((link) => {
                    const sourceName = data.nodes[link.source].name;
                    const targetName = data.nodes[link.target].name;
                    return (sourceName === payload.name && targetName === hoveredNode)
                      || (targetName === payload.name && sourceName === hoveredNode);
                  });
                  const gradientId = `journey-node-gradient-${index}`;
                  return (
                    <g
                      opacity={connected ? 1 : 0.28}
                      className="transition-opacity duration-200 motion-reduce:transition-none"
                      onMouseEnter={() => setHoveredNode(payload.name)}
                      onMouseLeave={() => setHoveredNode(null)}
                    >
                      <defs>
                        <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="0">
                          <stop offset="0%" stopColor={palette.color} />
                          <stop offset="100%" stopColor={palette.light} />
                        </linearGradient>
                      </defs>
                      <rect
                        x={x - 1}
                        y={nodeY}
                        width={width + 2}
                        height={nodeHeight}
                        rx={6}
                        fill={`url(#${gradientId})`}
                        stroke={palette.color}
                        strokeOpacity={hoveredNode === payload.name ? 0.9 : 0.35}
                        strokeWidth={hoveredNode === payload.name ? 2 : 1}
                        style={{ filter: `drop-shadow(0 3px 7px ${palette.color}55)` }}
                      />
                      <text x={x + width + 10} y={y + height / 2 - 3} fontSize={12} fontWeight={650} fill="#0f172a" stroke="#fff" strokeWidth={4} strokeLinejoin="round" paintOrder="stroke" dominantBaseline="middle">
                        {payload.name}
                      </text>
                      <text x={x + width + 10} y={y + height / 2 + 13} fontSize={11} fill="#64748b" stroke="#fff" strokeWidth={4} strokeLinejoin="round" paintOrder="stroke" dominantBaseline="middle">
                        {fmt(payload.value)} people
                      </text>
                    </g>
                  );
                }}
              >
                <Tooltip
                  contentStyle={{ borderRadius: 12, border: "1px solid #cbd5e1", background: "rgba(15, 23, 42, 0.96)", color: "#f8fafc", boxShadow: "0 12px 30px -8px rgba(15, 23, 42, 0.35)", fontSize: 12 }}
                  labelStyle={{ color: "#ffffff", fontWeight: 600 }}
                  itemStyle={{ color: "#e2e8f0" }}
                />
              </Sankey>
            </ResponsiveContainer>
          </div>
        </div>
      )}
      {Object.keys(waiting).length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-2 rounded-2xl border border-indigo-100 bg-gradient-to-r from-indigo-50 via-white to-cyan-50 px-4 py-3 text-sm text-slate-600 shadow-sm">
          <span className="font-medium">Eligible but not yet enrolled:</span>
          {Object.entries(waiting).map(([c, n]: any) => (
            <Link key={c} to="/suggestions" className="group rounded-full border border-indigo-100 bg-white/90 px-3 py-1 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-indigo-300 hover:shadow-md motion-reduce:transition-none">
              <span className="font-semibold text-indigo-700">{fmt(n)}</span> for {PROGRAM_NAMES[c] || c}
              <span className="ml-1 inline-block text-indigo-400 transition-transform duration-200 group-hover:translate-x-0.5 motion-reduce:transition-none">→</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ charts and lists

function YearTrend({ rows }: { rows: any[] }) {
  const byYear: Record<string, any> = {};
  for (const r of rows) {
    const y = r.month.slice(0, 4);
    byYear[y] = byYear[y] || { year: y, SA: 0, SD: 0, IH: 0 };
    for (const c of CODES) byYear[y][c] += r[c] || 0;
  }
  const data = Object.values(byYear).sort((a: any, b: any) => a.year.localeCompare(b.year));
  if (data.length === 0) return <div className="h-60 flex items-center justify-center text-sm text-slate-400">No enrollments for this filter.</div>;
  return (
    <ResponsiveContainer width="100%" height={240}>
      <LineChart data={data} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="#e7e7e7" />
        <XAxis dataKey="year" tick={{ fontSize: 12, fill: "#666666" }} axisLine={{ stroke: "#c2c2c2" }} tickLine={false} />
        <YAxis tick={{ fontSize: 12, fill: "#666666" }} axisLine={false} tickLine={false} allowDecimals={false} width={48} />
        <Tooltip cursor={{ stroke: "#cbd5e1", strokeDasharray: "4 4" }} contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", boxShadow: "0 10px 25px -5px rgba(15,23,42,0.08)", fontSize: 12 }}
          formatter={(v: any, name: any) => [fmt(v), PROGRAM_NAMES[name] || name]} />
        {CODES.map((c) => (
          <Line key={c} type="monotone" dataKey={c} stroke={PROGRAM_COLORS[c]} strokeWidth={2.5} dot={false}
            activeDot={{ r: 5, strokeWidth: 2, stroke: "#ffffff" }} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

function StatusList({ status }: { status: Record<string, Record<string, number>> }) {
  const rows = CODES.map((c) => ({ c, s: status[c] || {}, total: Object.values(status[c] || {}).reduce((a, b) => a + b, 0) })).filter((r) => r.total > 0);
  if (rows.length === 0) return <div className="text-sm text-slate-400">No enrollments for this filter.</div>;
  return (
    <div className="space-y-5">
      {rows.map(({ c, s, total }) => (
        <div key={c}>
          <div className="flex justify-between text-sm mb-1.5">
            <span className="flex items-center gap-2 text-slate-700">
              <span className="h-2 w-2 rounded-full" style={{ background: PROGRAM_COLORS[c] }} />{PROGRAM_NAMES[c]}
            </span>
            <span className="text-slate-500 tabular-nums">{fmt(total)}</span>
          </div>
          <div className="flex h-2.5 gap-[2px] overflow-hidden rounded-full">
            {STATUS.filter((st) => s[st.key]).map((st) => (
              <div key={st.key} style={{ width: `${(100 * s[st.key]) / total}%`, background: st.color }}
                title={`${st.label}: ${fmt(s[st.key])} (${pct(s[st.key], total)}%)`} />
            ))}
          </div>
          <div className="flex gap-3 mt-1 text-xs text-slate-500">
            <span>{pct(s.completed || 0, total)}% completed</span>
            <span>{pct(s.active || 0, total)}% active</span>
            <span>{pct(s.dropped_out || 0, total)}% dropped out</span>
          </div>
        </div>
      ))}
    </div>
  );
}

function StatusPie({ status }: { status: Record<string, Record<string, number>> }) {
  const data = STATUS.map((s) => ({
    name: s.label,
    value: CODES.reduce((total, code) => total + (status[code]?.[s.key] || 0), 0),
    color: s.color,
  })).filter((s) => s.value > 0);

  if (data.length === 0) return <div className="h-48 flex items-center justify-center text-sm text-slate-400">No enrollments for this filter.</div>;

  return (
    <div role="img" aria-label={`Enrollment status distribution: ${data.map((s) => `${s.name} ${fmt(s.value)}`).join(", ")}`}>
      <ResponsiveContainer width="100%" height={192}>
        <PieChart>
          <Pie data={data} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={76} stroke="#fff" strokeWidth={2}>
            {data.map((entry) => <Cell key={entry.name} fill={entry.color} />)}
          </Pie>
          <Tooltip formatter={(value) => fmt(Number(value ?? 0))} />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}

function Districts({ rows }: { rows: any[] }) {
  const top = rows.slice(0, 6);
  const max = Math.max(1, ...top.map((r) => r.total));
  if (top.length === 0) return <div className="text-sm text-slate-400">No data.</div>;
  return (
    <div className="space-y-2.5">
      {top.map((r) => (
        <div key={r.district} title={`${r.district}: ${fmt(r.total)} people`}>
          <div className="flex justify-between text-sm">
            <span className="text-slate-700 font-medium truncate">{r.district}</span>
            <span className="text-slate-600 font-semibold tabular-nums">{fmt(r.total)}</span>
          </div>
          <div className="mt-1.5 h-2 rounded-full bg-slate-100 overflow-hidden">
            <div className="h-2 rounded-full bg-gradient-to-r from-blue-500 to-indigo-500 transition-all duration-500" style={{ width: `${(100 * r.total) / max}%` }} />
          </div>
        </div>
      ))}
      {rows.length > 6 && <div className="text-xs text-slate-400 pt-1">+ {rows.length - 6} more districts</div>}
    </div>
  );
}

function DataHealth({ q }: { q: any }) {
  const portals = Object.values(q.per_portal) as any[];
  const total = portals.reduce((a, p) => a + p.records, 0);
  const share = (key: string) => (total ? Math.round(portals.reduce((a, p) => a + (100 - p[key]) * p.records, 0) / total) : 0);
  const exact = total ? Math.round(portals.reduce((a, p) => a + p.exact_dob_pct * p.records, 0) / total) : 0;
  const ms = q.match_status || {};
  const recs = Object.values(ms).reduce((a: number, b: any) => a + b, 0) as number;
  const rows: [string, number][] = [
    ["Has a phone number", share("missing_phone_pct")],
    ["Has a guardian name", share("missing_guardian_pct")],
    ["Exact date of birth", exact],
    ["Linked without review", pct((ms.auto_linked || 0) + (ms.new_master || 0), recs)],
  ];
  return (
    <div>
      <div className="space-y-3">
        {rows.map(([label, v]) => (
          <div key={label}>
            <div className="flex justify-between text-sm">
              <span className="text-slate-700">{label}</span>
              <span className="font-semibold text-slate-800 tabular-nums">{v}%</span>
            </div>
            <div className="mt-1.5 h-2 rounded-full bg-slate-100 overflow-hidden">
              <div className="h-2 rounded-full bg-gradient-to-r from-emerald-500 to-teal-500 transition-all duration-500" style={{ width: `${v}%` }} />
            </div>
          </div>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
        <span>{fmt(q.invalid_phone_total)} invalid phones</span>
        {q.ocr?.approval_rate != null && <span>{q.ocr.approval_rate}% of scans approved</span>}
        {(ms.pending_review || 0) > 0 && <Link to="/review" className="text-indigo-600 hover:underline">{fmt(ms.pending_review)} records await review</Link>}
      </div>
      <details className="mt-3 text-xs">
        <summary className="cursor-pointer text-slate-500 hover:text-slate-800">By portal</summary>
        <table className="w-full mt-2">
          <thead><tr className="text-slate-400"><th className="text-left font-medium py-1">Portal</th><th className="text-right font-medium">No phone</th><th className="text-right font-medium">No DOB</th><th className="text-right font-medium">No guardian</th></tr></thead>
          <tbody className="tabular-nums text-slate-600">
            {Object.entries(q.per_portal).filter(([, v]: any) => v.records > 0).map(([p, v]: any) => (
              <tr key={p} className="border-t border-slate-100"><td className="py-1">{p}</td><td className="text-right">{v.missing_phone_pct}%</td><td className="text-right">{v.missing_dob_pct}%</td><td className="text-right">{v.missing_guardian_pct}%</td></tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

function Activity({ items }: { items: any[] }) {
  if (items.length === 0) return <div className="text-sm text-slate-400">Nothing yet.</div>;
  return (
    <ol className="relative space-y-3.5 before:absolute before:left-[5px] before:top-2 before:bottom-2 before:w-px before:bg-slate-200">
      {items.slice(0, 6).map((a, idx) => (
        <li key={a.id} className="relative flex gap-3 pl-4">
          <span className={`absolute left-0 top-1.5 h-2.5 w-2.5 shrink-0 rounded-full ring-4 ring-white ${idx === 0 ? "bg-emerald-500" : "bg-blue-400"}`} />
          <div className="min-w-0">
            <div className="text-sm text-slate-700 leading-snug">{a.summary}</div>
            <div className="text-xs text-slate-400 mt-0.5">{fmtDateTime(a.ts)}</div>
          </div>
        </li>
      ))}
    </ol>
  );
}

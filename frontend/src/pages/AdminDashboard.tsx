import { useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Sankey,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../lib/api";
import { Badge, Card, Empty, ErrorBox, PROGRAM_COLORS, ProgramChip, Spinner, Stat, fmtDateTime } from "../components/ui";

const STATUS_COLORS: Record<string, string> = {
  active: "#0ea5e9",
  completed: "#10b981",
  dropped_out: "#f43f5e",
  on_hold: "#f59e0b",
};
const NAMES: Record<string, string> = {
  SA: "School Adoption",
  SD: "Skill Development",
  IH: "Impact Hiring",
};

export default function AdminDashboard() {
  const [program, setProgram] = useState("");
  const [district, setDistrict] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const q = useQuery({
    queryKey: ["dashboard-admin", program, district, stateFilter, from, to],
    queryFn: () =>
      api<any>("/api/dashboard/admin", {
        query: { program, district, state: stateFilter, date_from: from, date_to: to },
      }),
    placeholderData: keepPreviousData,
    refetchInterval: 15000,
  });

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;

  const d = q.data;
  const k = d.kpis;
  const sum = d.summary;
  const roles = sum.users_by_role || {};

  return (
    <div className={`space-y-4 ${q.isFetching ? "opacity-90" : ""}`}>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="h1">Admin Dashboard</h1>
          <p className="text-xs text-slate-500 mt-0.5">System-wide overview, user governance, merge approvals, and audit trail</p>
        </div>
        <div className="flex flex-wrap gap-2 items-end">
          <Link to="/users" className="btn-primary">Manage Users</Link>
          <Link to="/merge-requests" className="btn-secondary">Merge Approvals ({sum.pending_merge_requests})</Link>
          <select className="input w-full md:w-40" value={program} onChange={(e) => setProgram(e.target.value)} aria-label="Program filter">
            <option value="">All programs</option>
            {d.programs.map((p: any) => <option key={p.code} value={p.code}>{p.name}</option>)}
          </select>
          <select className="input w-full md:w-40" value={district} onChange={(e) => setDistrict(e.target.value)} aria-label="District filter">
            <option value="">All districts</option>
            {(d.districts || []).map((x: string) => <option key={x}>{x}</option>)}
          </select>
          <select className="input w-full md:w-40" value={stateFilter} onChange={(e) => setStateFilter(e.target.value)} aria-label="State filter">
            <option value="">All states</option>
            {(d.states || []).map((x: string) => <option key={x}>{x}</option>)}
          </select>
          <label className="text-xs text-slate-500 w-full sm:w-auto">From<input type="date" className="input" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label className="text-xs text-slate-500 w-full sm:w-auto">To<input type="date" className="input" value={to} onChange={(e) => setTo(e.target.value)} /></label>
          {(program || district || stateFilter || from || to) && (
            <button className="btn-secondary" onClick={() => { setProgram(""); setDistrict(""); setStateFilter(""); setFrom(""); setTo(""); }}>Clear</button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <Stat
          label="Total beneficiaries"
          value={sum.total_beneficiaries.toLocaleString()}
          hint="deduplicated active profiles"
          tone="emerald"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z" /></svg>}
        />
        <Link to="/projects">
          <Stat
            label="Total projects"
            value={sum.total_projects.toLocaleString()}
            hint="manage cohorts & centres →"
            tone="blue"
            icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z" /></svg>}
          />
        </Link>
        <Link to="/users">
          <Stat
            label="Users by role"
            value={sum.total_users.toLocaleString()}
            hint={`Admin ${roles.admin ?? 0} · PM ${roles.project_manager ?? 0} · Field ${roles.field_operator ?? 0}`}
            tone="violet"
            icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197" /></svg>}
          />
        </Link>
        <Link to="/merge-requests">
          <Stat
            label="Pending merge requests"
            value={sum.pending_merge_requests.toLocaleString()}
            hint={`+ ${sum.pending_review_queue ?? 0} batch review queue →`}
            tone="amber"
            icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M7 16V4m0 0L3 8m4-4l4 4m6 0v12m0 0l4-4m-4 4l-4-4" /></svg>}
          />
        </Link>
        <Stat
          label="Dropout rate"
          value={`${sum.dropout_rate}%`}
          hint={`${sum.dropped_out_beneficiaries} unique beneficiaries`}
          tone="rose"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M13 17h8m0 0V9m0 8l-8-8-4 4-6-6" /></svg>}
        />
        <Stat
          label="In 2+ programs"
          value={k.multi_program.toLocaleString()}
          hint="linked across programs"
          tone="teal"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1" /></svg>}
        />
        <Link to="/suggestions">
          <Stat
            label="Open suggestions"
            value={k.open_suggestions.toLocaleString()}
            hint="next-stage eligibility →"
            tone="indigo"
            icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z" /></svg>}
          />
        </Link>
        <Link to="/audit">
          <Stat
            label="Recent app logs"
            value={(d.recent_app_logs?.length ?? 0).toLocaleString()}
            hint="audit & change log →"
            tone="blue"
            icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>}
          />
        </Link>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <Card title="Funnel across all programs" className="xl:col-span-2">
          <div className="overflow-x-auto mb-4">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <th className="th">Program</th>
                  <th className="th">Unique Beneficiaries</th>
                  <th className="th">Completed</th>
                  <th className="th">Dropped Out</th>
                  <th className="th">Dropout Rate</th>
                </tr>
              </thead>
              <tbody>
                {(d.program_funnel || []).map((pf: any) => (
                  <tr key={pf.code}>
                    <td className="td"><ProgramChip code={pf.code} /> <span className="ml-1 font-medium">{pf.name}</span></td>
                    <td className="td font-semibold">{pf.beneficiaries.toLocaleString()}</td>
                    <td className="td text-emerald-700">{pf.completed.toLocaleString()}</td>
                    <td className="td text-rose-700">{pf.dropped_out.toLocaleString()}</td>
                    <td className="td">{pf.dropout_rate}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Journey funnel={d.funnel} />
        </Card>

        <Card title="Recent app_logs" actions={<Link to="/audit" className="text-xs text-indigo-600 hover:underline">Full logs</Link>}>
          {(d.recent_app_logs || []).length === 0 ? (
            <Empty>No application logs yet.</Empty>
          ) : (
            <ul className="space-y-2 text-xs max-h-96 overflow-y-auto">
              {d.recent_app_logs.map((l: any) => (
                <li key={l.id} className="border-b border-slate-100 pb-1.5 last:border-0">
                  <div className="flex items-center justify-between gap-2">
                    <Badge tone={l.action.includes("unmerge") ? "amber" : l.action.includes("merge") ? "indigo" : "gray"}>{l.action}</Badge>
                    <span className="text-slate-400">{fmtDateTime(l.created_at)}</span>
                  </div>
                  <div className="text-slate-700 mt-0.5">{l.table_name} {l.record_id ? `#${l.record_id}` : ""}</div>
                  <div className="text-slate-400 truncate">actor: {l.actor || "system"}</div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <Card title="Enrollments started per month">
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={d.trend} margin={{ left: -10, right: 10 }}>
              <CartesianGrid stroke="#f1f5f9" />
              <XAxis dataKey="month" tick={{ fontSize: 11 }} minTickGap={24} />
              <YAxis tick={{ fontSize: 11 }} allowDecimals={false} />
              <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", boxShadow: "0 10px 25px -5px rgba(15,23,42,0.08)", fontSize: 12 }} />
              <Legend />
              {["SA", "SD", "IH"].map((c) => (
                <Line key={c} type="monotone" dataKey={c} name={NAMES[c]} stroke={PROGRAM_COLORS[c]} dot={false} strokeWidth={2.5} activeDot={{ r: 5, strokeWidth: 2, stroke: "#ffffff" }} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Enrollment status by program">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={Object.entries(d.status).map(([c, s]: any) => ({ program: NAMES[c] || c, ...s }))} margin={{ left: -10 }}>
              <CartesianGrid stroke="#f1f5f9" />
              <XAxis dataKey="program" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} allowDecimals={false} />
              <Tooltip />
              <Legend />
              {Object.keys(STATUS_COLORS).map((s) => (
                <Bar key={s} dataKey={s} name={s.replace("_", " ")} stackId="a" fill={STATUS_COLORS[s]} />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </div>
    </div>
  );
}

function Journey({ funnel }: { funnel: any }) {
  const f = funnel.flows;
  const nodes = [
    { name: "School Adoption" },
    { name: "Skill Development" },
    { name: "Impact Hiring" },
    { name: "Dropped out (school)" },
    { name: "Still in school" },
    { name: "Completed, not yet in SD" },
    { name: "Dropped out (skilling)" },
    { name: "Skilled, not yet hired" },
  ];
  const links = [
    { source: 0, target: 1, value: f["SA->SD"] },
    { source: 0, target: 2, value: f["SA->IH (direct)"] },
    { source: 0, target: 3, value: f["SA dropped out"] },
    { source: 0, target: 4, value: f["SA still active"] },
    { source: 0, target: 5, value: f["SA completed, not yet in SD"] },
    { source: 1, target: 2, value: f["SD->IH"] },
    { source: 1, target: 6, value: f["SD dropped out"] },
    { source: 1, target: 7, value: f["SD active / completed, not yet in IH"] },
  ].filter((l) => l.value > 0);
  const used = new Set(links.flatMap((l) => [l.source, l.target]));
  const keep = nodes.map((_, i) => i).filter((i) => used.has(i));
  const idx = new Map(keep.map((i, j) => [i, j]));
  const data = {
    nodes: keep.map((i) => nodes[i]),
    links: links.map((l) => ({ ...l, source: idx.get(l.source)!, target: idx.get(l.target)! })),
  };
  const nodeColor = (name: string) =>
    name === "School Adoption"
      ? PROGRAM_COLORS.SA
      : name === "Skill Development"
        ? PROGRAM_COLORS.SD
        : name === "Impact Hiring"
          ? PROGRAM_COLORS.IH
          : name.startsWith("Dropped")
            ? "#f43f5e"
            : "#94a3b8";
  return (
    <div>
      {data.links.length === 0 ? (
        <div className="text-sm text-slate-400 py-6 text-center">No cross-stage flows for this filter.</div>
      ) : (
        <div className="overflow-x-auto">
          <div className="min-w-[540px] md:min-w-0">
            <ResponsiveContainer width="100%" height={240}>
              <Sankey
                data={data}
                nodePadding={20}
                margin={{ left: 10, right: 180, top: 10, bottom: 10 }}
                link={{ stroke: "#cbd5e1" }}
                node={({ x, y, width, height, payload }: any) => (
                  <g>
                    <rect x={x} y={y} width={width} height={height} fill={nodeColor(payload.name)} rx={2} />
                    <text x={x + width + 6} y={y + height / 2} dy={4} fontSize={11} fill="#334155">
                      {payload.name} ({payload.value.toLocaleString()})
                    </text>
                  </g>
                )}
              >
                <Tooltip />
              </Sankey>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
}


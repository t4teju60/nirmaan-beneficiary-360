import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { AddPersonButton, BulkUploadButton } from "../components/AddData";
import { Badge, Card, Empty, ErrorBox, ProgramChip, Spinner, Stat, fmtDate, fmtDateTime } from "../components/ui";

export default function PmDashboard() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["dashboard-pm"],
    queryFn: () => api<any>("/api/dashboard/pm"),
    refetchInterval: 15000,
  });

  const decideMr = useMutation({
    mutationFn: ({ id, action }: { id: number; action: "accept" | "reject" }) =>
      api(`/api/merge-requests/${id}/${action}`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["dashboard-pm"] });
      qc.invalidateQueries({ queryKey: ["merge-requests"] });
    },
  });

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;

  const d = q.data;
  const k = d.kpis;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="h1">Project Manager Dashboard</h1>
          <p className="text-xs text-slate-500">Managed projects, pending merge approvals, project funnels, dropouts, and eligibility alerts</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <BulkUploadButton />
          <AddPersonButton className="btn-secondary" />
          <Link to="/projects" className="btn-primary">Create / Manage Projects</Link>
          <Link to="/merge-requests" className="btn-secondary">All Merge Requests</Link>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <Stat
          label="Managed projects"
          value={k.managed_projects}
          hint="projects created or assigned"
          tone="blue"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z" /></svg>}
        />
        <Stat
          label="Beneficiaries added this week"
          value={k.beneficiaries_added_this_week}
          hint="in managed projects"
          tone="emerald"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M18 9v3m0 0v3m0-3h3m-3 0h-3m-2-5a4 4 0 11-8 0 4 4 0 018 0zM3 20a6 6 0 0112 0v1H3v-1z" /></svg>}
        />
        <Stat
          label="Pending merge approvals"
          value={k.pending_merge_approvals}
          hint="awaiting PM review"
          tone="amber"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M7 16V4m0 0L3 8m4-4l4 4m6 0v12m0 0l4-4m-4 4l-4-4" /></svg>}
        />
        <Stat
          label="Assigned field operators"
          value={k.assigned_field_operators}
          hint="across your projects"
          tone="violet"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z" /></svg>}
        />
        <Stat
          label="Unique beneficiaries"
          value={k.total_beneficiaries}
          hint="no double counting"
          tone="teal"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>}
        />
        <Stat
          label="Dropout alerts"
          value={k.dropout_alerts}
          hint="dropped out enrollments"
          tone="rose"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" /></svg>}
        />
        <Stat
          label="Eligibility alerts"
          value={k.eligibility_alerts}
          hint="ready for next program"
          tone="indigo"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z" /></svg>}
        />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <Card title="Pending merge approvals" actions={<Link to="/merge-requests" className="text-xs text-indigo-600 hover:underline">Open queue</Link>}>
          <ErrorBox error={decideMr.error} />
          {d.pending_merge_approvals.length === 0 ? (
            <Empty>No pending merge requests for your projects.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100">
              {d.pending_merge_approvals.map((mr: any) => (
                <li key={mr.id} className="py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-sm">
                  <div>
                    <div className="font-medium">
                      <Link className="text-indigo-700 hover:underline" to={`/beneficiaries/${mr.primary_id}`}>{mr.primary_name}</Link>
                      {" "}↔{" "}
                      <Link className="text-indigo-700 hover:underline" to={`/beneficiaries/${mr.duplicate_id}`}>{mr.duplicate_name}</Link>
                    </div>
                    <div className="text-xs text-slate-500">
                      Score: <Badge tone="amber">{(mr.match_score * 100).toFixed(0)}%</Badge> · {mr.reason} · {fmtDateTime(mr.created_at)}
                    </div>
                  </div>
                  <div className="flex gap-1.5 shrink-0">
                    <button className="btn-success text-xs" disabled={decideMr.isPending} onClick={() => decideMr.mutate({ id: mr.id, action: "accept" })}>Accept</button>
                    <button className="btn-danger text-xs" disabled={decideMr.isPending} onClick={() => decideMr.mutate({ id: mr.id, action: "reject" })}>Reject</button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Funnel per project">
          {d.funnel_per_project.length === 0 ? (
            <Empty>No project funnel data yet.</Empty>
          ) : (
            <div className="space-y-3">
              <ResponsiveContainer width="100%" height={200}>
                <BarChart data={d.funnel_per_project} margin={{ left: -10 }}>
                  <CartesianGrid stroke="#f1f5f9" />
                  <XAxis dataKey="project_name" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 11 }} allowDecimals={false} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="active" name="Active" stackId="p" fill="#0ea5e9" />
                  <Bar dataKey="completed" name="Completed" stackId="p" fill="#10b981" />
                  <Bar dataKey="dropped_out" name="Dropped out" stackId="p" fill="#f43f5e" />
                </BarChart>
              </ResponsiveContainer>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr><th className="th">Project</th><th className="th">Total</th><th className="th">Active</th><th className="th">Completed</th><th className="th">Dropout %</th></tr>
                  </thead>
                  <tbody>
                    {d.funnel_per_project.map((p: any) => (
                      <tr key={p.project_id}>
                        <td className="td font-medium">{p.project_name}</td>
                        <td className="td">{p.total_beneficiaries}</td>
                        <td className="td">{p.active}</td>
                        <td className="td">{p.completed}</td>
                        <td className="td text-rose-700">{p.dropout_rate}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <Card title="Projects created / managed" actions={<Link to="/projects" className="text-xs text-indigo-600 hover:underline">Manage</Link>}>
          {d.projects.length === 0 ? (
            <Empty>No projects yet.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {d.projects.map((p: any) => (
                <li key={p.id} className="py-2">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{p.name}</span>
                    {p.program_code && <ProgramChip code={p.program_code} />}
                  </div>
                  <div className="text-xs text-slate-500">
                    {p.centre || "-"} · Cohort {p.cohort || "-"} · <b>{p.beneficiaries}</b> beneficiaries
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Dropout alerts">
          {d.dropout_alerts.length === 0 ? (
            <Empty>No dropout alerts.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm max-h-72 overflow-y-auto">
              {d.dropout_alerts.map((a: any, i: number) => (
                <li key={i} className="py-2 flex items-center justify-between">
                  <div>
                    <Link className="text-indigo-700 hover:underline font-medium" to={`/beneficiaries/${a.beneficiary_id}`}>{a.full_name}</Link>
                    <div className="text-xs text-slate-500">{a.project_name} · Exit: {fmtDate(a.exit_date)}</div>
                  </div>
                  <Badge tone="red">dropped out</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Eligibility alerts (next program)" actions={<Link to="/suggestions" className="text-xs text-indigo-600 hover:underline">View all</Link>}>
          {d.eligibility_alerts.length === 0 ? (
            <Empty>No pending next-stage eligibility alerts.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm max-h-72 overflow-y-auto">
              {d.eligibility_alerts.map((e: any) => (
                <li key={e.id} className="py-2">
                  <div className="flex items-center justify-between">
                    <Link className="text-indigo-700 hover:underline font-medium" to={`/beneficiaries/${e.beneficiary_id}`}>{e.full_name}</Link>
                    <ProgramChip code={e.to_program} />
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5">{(e.reasons || []).slice(0, 2).join(" · ")}</div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card title="Field Operators assigned">
        {d.assigned_field_operators.length === 0 ? (
          <Empty>No Field Operators assigned yet. Assign them from Projects.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr><th className="th">Name</th><th className="th">Email</th><th className="th">Assigned Project</th></tr>
              </thead>
              <tbody>
                {d.assigned_field_operators.map((f: any, idx: number) => (
                  <tr key={idx}>
                    <td className="td font-medium">{f.name}</td>
                    <td className="td text-slate-500">{f.email}</td>
                    <td className="td">{f.project_name}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}


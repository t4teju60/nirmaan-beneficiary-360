import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Badge, Card, Empty, ErrorBox, ProgramChip, Spinner, Stat, fmtDate, fmtDateTime, useDebounced } from "../components/ui";

export default function FieldDashboard() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["dashboard-field"],
    queryFn: () => api<any>("/api/dashboard/field"),
    refetchInterval: 15000,
  });

  const [projectId, setProjectId] = useState<string>("");
  const [fullName, setFullName] = useState("");
  const [gender, setGender] = useState("");
  const [dob, setDob] = useState("");
  const [phone, setPhone] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [saveNotice, setSaveNotice] = useState<any>(null);

  const [searchQ, setSearchQ] = useState("");
  const dq = useDebounced(searchQ, 300);

  useEffect(() => {
    if (!projectId && q.data?.assigned_projects?.length) {
      setProjectId(String(q.data.assigned_projects[0].id));
    }
  }, [q.data, projectId]);

  const search = useQuery({
    queryKey: ["field-search", dq],
    queryFn: () => api<any>("/api/beneficiaries", { query: { q: dq, page_size: 15 } }),
  });

  const addBeneficiary = useMutation({
    mutationFn: () =>
      api<any>(`/api/projects/${projectId}/beneficiaries`, {
        method: "POST",
        body: {
          full_name: fullName,
          gender: gender || undefined,
          dob: dob || undefined,
          phone: phone || undefined,
          source_id: sourceId || undefined,
        },
      }),
    onSuccess: (res) => {
      setSaveNotice(res);
      setFullName("");
      setGender("");
      setDob("");
      setPhone("");
      setSourceId("");
      qc.invalidateQueries({ queryKey: ["dashboard-field"] });
      qc.invalidateQueries({ queryKey: ["field-search"] });
    },
  });

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!projectId || !fullName.trim()) return;
    setSaveNotice(null);
    addBeneficiary.mutate();
  }

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;

  const d = q.data;
  const k = d.kpis;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="h1">Field Operator Dashboard</h1>
        <p className="text-xs text-slate-500">Quick beneficiary entry and profile updates for your assigned projects only</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <Stat
          label="Assigned projects"
          value={k.assigned_projects}
          tone="blue"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z" /></svg>}
        />
        <Stat
          label="Entered today"
          value={k.entered_today}
          tone="emerald"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M12 4v16m8-8H4" /></svg>}
        />
        <Stat
          label="Incomplete profiles"
          value={k.incomplete_profiles}
          hint="missing phone, DOB, or gender"
          tone="amber"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>}
        />
        <Stat
          label="Pending entries"
          value={k.pending_entries}
          hint="awaiting PM review or completion"
          tone="violet"
          icon={<svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>}
        />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <Card title="Quick add beneficiary (assigned projects)" className="xl:col-span-2">
          {d.assigned_projects.length === 0 ? (
            <Empty>No projects are assigned to your account yet. Ask a Project Manager to assign you.</Empty>
          ) : (
            <form onSubmit={onSubmit} className="space-y-3">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="label" htmlFor="fo-project">Assigned Project *</label>
                  <select id="fo-project" className="input" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                    {d.assigned_projects.map((p: any) => (
                      <option key={p.id} value={p.id}>{p.name} ({p.centre || p.program_code})</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="label" htmlFor="fo-name">Full Name *</label>
                  <input id="fo-name" className="input" required value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="e.g. Asha Kumari" />
                </div>
                <div>
                  <label className="label" htmlFor="fo-phone">Phone</label>
                  <input id="fo-phone" className="input" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="10-digit mobile" />
                </div>
                <div>
                  <label className="label" htmlFor="fo-dob">Date of Birth</label>
                  <input id="fo-dob" type="date" className="input" value={dob} onChange={(e) => setDob(e.target.value)} />
                </div>
                <div>
                  <label className="label" htmlFor="fo-gender">Gender</label>
                  <select id="fo-gender" className="input" value={gender} onChange={(e) => setGender(e.target.value)}>
                    <option value="">Select</option>
                    <option value="F">Female (F)</option>
                    <option value="M">Male (M)</option>
                    <option value="Other">Other</option>
                  </select>
                </div>
                <div>
                  <label className="label" htmlFor="fo-src">Source ID (optional)</label>
                  <input id="fo-src" className="input" value={sourceId} onChange={(e) => setSourceId(e.target.value)} placeholder="auto-generated if blank" />
                </div>
              </div>
              <ErrorBox error={addBeneficiary.error} />
              {saveNotice && (
                <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800 space-y-1">
                  <div>
                    Saved <Link className="underline font-medium" to={`/beneficiaries/${saveNotice.id}`}>{saveNotice.full_name} ({saveNotice.nirmaan_id})</Link>
                    {saveNotice.existing_via_identity_link && " (linked via existing source ID)"}.
                  </div>
                  {saveNotice.merge_requests_created?.length > 0 && (
                    <div className="text-amber-800">
                      Possible duplicate detected ({saveNotice.merge_requests_created[0].reason}). Sent to Project Manager for merge review — no auto-merge performed.
                    </div>
                  )}
                </div>
              )}
              <button className="btn-primary w-full sm:w-auto justify-center" disabled={addBeneficiary.isPending || !fullName.trim()}>
                {addBeneficiary.isPending ? "Saving..." : "Save Beneficiary"}
              </button>
            </form>
          )}
        </Card>

        <Card title="Assigned projects">
          {d.assigned_projects.length === 0 ? (
            <Empty>No assigned projects.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {d.assigned_projects.map((p: any) => (
                <li key={p.id} className="py-2">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{p.name}</span>
                    {p.program_code && <ProgramChip code={p.program_code} />}
                  </div>
                  <div className="text-xs text-slate-500">{p.centre || "-"} · Cohort {p.cohort || "-"}</div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card title="Search beneficiaries in assigned projects">
        <div className="mb-3">
          <input
            className="input max-w-md"
            placeholder="Search by name, phone, NOP-ID..."
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            aria-label="Search assigned beneficiaries"
          />
        </div>
        <ErrorBox error={search.error} />
        {search.isLoading ? (
          <Spinner />
        ) : !search.data?.items?.length ? (
          <Empty>No beneficiaries found in your assigned projects.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr><th className="th">Nirmaan ID</th><th className="th">Name</th><th className="th">DOB</th><th className="th">Gender</th><th className="th">Phone</th><th className="th">Programs</th></tr>
              </thead>
              <tbody>
                {search.data.items.map((b: any) => (
                  <tr key={b.id} className="hover:bg-slate-50">
                    <td className="td font-mono text-xs"><Link className="text-indigo-600 hover:underline" to={`/beneficiaries/${b.id}`}>{b.nirmaan_id}</Link></td>
                    <td className="td"><Link className="hover:underline font-medium" to={`/beneficiaries/${b.id}`}>{b.full_name}</Link></td>
                    <td className="td">{fmtDate(b.dob)}</td>
                    <td className="td">{b.gender || "-"}</td>
                    <td className="td font-mono text-xs">{b.phone || "-"}</td>
                    <td className="td"><div className="flex gap-1">{(b.programs || []).map((c: string) => <ProgramChip key={c} code={c} />)}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <Card title="Entered today">
          {d.entered_today.length === 0 ? (
            <Empty>No entries today.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {d.entered_today.map((b: any) => (
                <li key={b.id} className="py-1.5 flex justify-between">
                  <Link className="text-indigo-700 hover:underline" to={`/beneficiaries/${b.id}`}>{b.full_name}</Link>
                  <span className="text-xs text-slate-400">{fmtDateTime(b.created_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Incomplete profiles">
          {d.incomplete_profiles.length === 0 ? (
            <Empty>All profiles complete.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {d.incomplete_profiles.map((b: any) => (
                <li key={b.id} className="py-1.5 flex flex-wrap items-center justify-between gap-2">
                  <Link className="text-indigo-700 hover:underline" to={`/beneficiaries/${b.id}`}>{b.full_name}</Link>
                  <div className="flex gap-1">{b.missing.map((m: string) => <Badge key={m} tone="amber">no {m}</Badge>)}</div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Pending entries">
          {d.pending_entries.length === 0 ? (
            <Empty>No pending entries.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {d.pending_entries.map((p: any) => (
                <li key={p.id} className="py-1.5">
                  <Link className="text-indigo-700 hover:underline font-medium" to={`/beneficiaries/${p.id}`}>{p.full_name}</Link>
                  <div className="text-xs text-slate-500">{p.reason}</div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}


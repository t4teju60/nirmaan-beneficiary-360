import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { normalizeRole, useOptionalAuth } from "../lib/auth";
import { Card, Empty, ErrorBox, ProgramChip, Spinner, StatusBadge } from "../components/ui";

export default function Projects() {
  const qc = useQueryClient();
  const { user } = useOptionalAuth();
  const isAdmin = normalizeRole(user?.role) === "admin";
  const q = useQuery({ queryKey: ["projects"], queryFn: () => api<any>("/api/projects") });
  const [name, setName] = useState("");
  const [programCode, setProgramCode] = useState("SA");
  const [centre, setCentre] = useState("");
  const [cohort, setCohort] = useState("");
  const [assignSel, setAssignSel] = useState<Record<number, string>>({});
  const [confirmTerminateId, setConfirmTerminateId] = useState<number | null>(null);

  const create = useMutation({
    mutationFn: () =>
      api("/api/projects", {
        method: "POST",
        body: { program_code: programCode, name, centre, cohort },
      }),
    onSuccess: () => {
      setName("");
      setCentre("");
      setCohort("");
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["dashboard-pm"] });
      qc.invalidateQueries({ queryKey: ["dashboard-admin"] });
    },
  });

  const assign = useMutation({
    mutationFn: ({ projectId, userId }: { projectId: number; userId: number }) =>
      api(`/api/projects/${projectId}/assignments`, {
        method: "POST",
        body: { user_id: userId, role: "field_operator" },
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["dashboard-pm"] });
    },
  });

  const unassign = useMutation({
    mutationFn: ({ projectId, userId }: { projectId: number; userId: number }) =>
      api(`/api/projects/${projectId}/assignments/${userId}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["dashboard-pm"] });
    },
  });

  const terminate = useMutation({
    mutationFn: (projectId: number) => api(`/api/projects/${projectId}/terminate`, { method: "POST" }),
    onSuccess: () => {
      setConfirmTerminateId(null);
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["dashboard-pm"] });
      qc.invalidateQueries({ queryKey: ["dashboard-admin"] });
      qc.invalidateQueries({ queryKey: ["geo-states"] });
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    create.mutate();
  }

  return (
    <div className="space-y-4">
      <h1 className="h1">Projects & Field Assignments</h1>

      <Card title="Create New Project">
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-5 gap-3 items-end">
          <div>
            <label className="label">Program</label>
            <select className="input" value={programCode} onChange={(e) => setProgramCode(e.target.value)}>
              {(q.data?.programs || [{ code: "SA", name: "School Adoption" }, { code: "SD", name: "Skill Development" }, { code: "IH", name: "Impact Hiring" }]).map((p: any) => (
                <option key={p.code} value={p.code}>{p.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Project Name *</label>
            <input className="input" required value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Hubballi Skilling Cohort" />
          </div>
          <div>
            <label className="label">Centre</label>
            <input className="input" value={centre} onChange={(e) => setCentre(e.target.value)} placeholder="e.g. Hubballi" />
          </div>
          <div>
            <label className="label">Cohort</label>
            <input className="input" value={cohort} onChange={(e) => setCohort(e.target.value)} placeholder="e.g. 2025-B" />
          </div>
          <button className="btn-primary justify-center" disabled={create.isPending}>
            {create.isPending ? "Creating..." : "Create Project"}
          </button>
        </form>
        <div className="mt-2"><ErrorBox error={create.error || assign.error || unassign.error || terminate.error} /></div>
      </Card>

      <Card title="Managed Projects">
        {q.isLoading ? (
          <Spinner />
        ) : !q.data?.items?.length ? (
          <Empty>No projects available.</Empty>
        ) : (
          <div className="space-y-3">
            {q.data.items.map((p: any) => (
              <div key={p.id} className="rounded-xl border border-slate-200/90 bg-slate-50/40 p-4 space-y-2.5 transition-all hover:border-blue-200 hover:bg-white hover:shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <ProgramChip code={p.program_code} />
                    <span className="font-semibold text-slate-900">{p.name}</span>
                    <StatusBadge status={p.status} />
                  </div>
                  <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
                    <span>
                      Centre: <b>{p.centre || "-"}</b> · Cohort: <b>{p.cohort || "-"}</b> · Beneficiaries: <b>{p.beneficiary_count}</b>
                    </span>
                    {isAdmin && p.status !== "terminated" && (
                      confirmTerminateId === p.id ? (
                        <span className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            className="btn-danger text-xs py-1 px-2.5"
                            disabled={terminate.isPending}
                            onClick={() => terminate.mutate(p.id)}
                          >
                            {terminate.isPending ? "Terminating..." : "Confirm Terminate"}
                          </button>
                          <button
                            type="button"
                            className="btn-secondary text-xs py-1 px-2"
                            disabled={terminate.isPending}
                            onClick={() => setConfirmTerminateId(null)}
                          >
                            Cancel
                          </button>
                        </span>
                      ) : (
                        <button
                          type="button"
                          className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-100 transition-colors cursor-pointer"
                          onClick={() => setConfirmTerminateId(p.id)}
                        >
                          Terminate
                        </button>
                      )
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100 text-xs">
                  <span className="text-slate-500 font-medium">Assigned users:</span>
                  {p.assignments.length === 0 && <span className="text-slate-400">None</span>}
                  {p.assignments.map((a: any) => (
                    <span key={a.user_id} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5">
                      {a.name || a.email} ({a.role.replace("_", " ")})
                      {a.role === "field_operator" && (
                        <button
                          className="text-rose-600 hover:underline ml-1"
                          onClick={() => unassign.mutate({ projectId: p.id, userId: a.user_id })}
                          title="Unassign"
                        >
                          ×
                        </button>
                      )}
                    </span>
                  ))}
                  {q.data.field_operators?.length > 0 && p.status !== "terminated" && (
                    <div className="flex flex-wrap items-center gap-1 w-full md:w-auto md:ml-auto">
                      <select
                        className="input w-full sm:w-48 py-1 text-xs"
                        value={assignSel[p.id] || ""}
                        onChange={(e) => setAssignSel({ ...assignSel, [p.id]: e.target.value })}
                      >
                        <option value="">Assign Field Operator...</option>
                        {q.data.field_operators.map((fo: any) => (
                          <option key={fo.id} value={fo.id}>{fo.name} ({fo.email})</option>
                        ))}
                      </select>
                      <button
                        className="btn-secondary text-xs py-1"
                        disabled={!assignSel[p.id] || assign.isPending}
                        onClick={() => assign.mutate({ projectId: p.id, userId: Number(assignSel[p.id]) })}
                      >
                        Assign
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}


import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { normalizeRole, useOptionalAuth } from "../lib/auth";
import { Badge, Card, Empty, ErrorBox, Spinner, StatusBadge, fmtDateTime } from "../components/ui";

export default function MergeRequests() {
  const { user } = useOptionalAuth();
  const isAdmin = normalizeRole(user?.role) === "admin";
  const [status, setStatus] = useState("pending");
  const qc = useQueryClient();

  const q = useQuery({
    queryKey: ["merge-requests", status],
    queryFn: () => api<any>("/api/merge-requests", { query: { status } }),
  });

  const action = useMutation({
    mutationFn: ({ id, act }: { id: number; act: "accept" | "reject" | "unmerge" }) =>
      api(`/api/merge-requests/${id}/${act}`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["merge-requests"] });
      qc.invalidateQueries({ queryKey: ["dashboard-pm"] });
      qc.invalidateQueries({ queryKey: ["dashboard-admin"] });
      qc.invalidateQueries({ queryKey: ["beneficiaries"] });
    },
  });

  const counts = q.data?.counts || {};

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="h1">Merge Approvals</h1>
          <p className="text-xs text-slate-500">
            Review duplicate suggestions (phone + DOB, or name + DOB + centre). Unmerge is restricted to Admins.
          </p>
        </div>
        <div className="flex flex-wrap gap-1">
          {(["pending", "approved", "rejected"] as const).map((s) => (
            <button
              key={s}
              className={status === s ? "btn-primary" : "btn-secondary"}
              onClick={() => setStatus(s)}
            >
              {s} ({counts[s] ?? 0})
            </button>
          ))}
        </div>
      </div>

      <ErrorBox error={q.error || action.error} />

      <Card>
        {q.isLoading ? (
          <Spinner />
        ) : !q.data?.items?.length ? (
          <Empty>No {status} merge requests.</Empty>
        ) : (
          <div className="space-y-3">
            {q.data.items.map((mr: any) => (
              <div key={mr.id} className="rounded-lg border border-slate-200 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-sm">Request #{mr.id}</span>
                    <Badge tone="amber">Score {(mr.match_score * 100).toFixed(0)}%</Badge>
                    <StatusBadge status={mr.status} />
                    <span className="text-xs text-slate-500">{mr.reason}</span>
                  </div>
                  <div className="text-xs text-slate-400">Created {fmtDateTime(mr.created_at)}</div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-sm">
                  <ProfileBox label="Primary (Canonical Target)" ben={mr.primary} />
                  <ProfileBox label="Duplicate Candidate" ben={mr.duplicate} />
                </div>

                <div className="flex flex-wrap gap-2 justify-end">
                  {mr.status === "pending" && (
                    <>
                      <button
                        className="btn-success"
                        disabled={action.isPending}
                        onClick={() => action.mutate({ id: mr.id, act: "accept" })}
                      >
                        Accept & Merge
                      </button>
                      <button
                        className="btn-danger"
                        disabled={action.isPending}
                        onClick={() => action.mutate({ id: mr.id, act: "reject" })}
                      >
                        Reject
                      </button>
                    </>
                  )}
                  {mr.status === "approved" && isAdmin && (
                    <button
                      className="btn-secondary"
                      disabled={action.isPending}
                      onClick={() => action.mutate({ id: mr.id, act: "unmerge" })}
                    >
                      Unmerge (Admin)
                    </button>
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

function ProfileBox({ label, ben }: { label: string; ben: any }) {
  if (!ben) return <div className="rounded bg-slate-50 p-3 text-xs text-slate-400">Missing beneficiary</div>;
  return (
    <div className="rounded-md bg-slate-50 p-3 space-y-1">
      <div className="text-xs font-semibold uppercase text-slate-500">{label}</div>
      <div className="font-medium">
        <Link className="text-indigo-700 hover:underline" to={`/beneficiaries/${ben.id}`}>
          {ben.full_name}
        </Link>{" "}
        <span className="font-mono text-xs text-slate-500">({ben.nirmaan_id})</span>
      </div>
      <div className="text-xs text-slate-600">
        DOB: {ben.dob || "-"} · Gender: {ben.gender || "-"} · Phone: {ben.phone || "-"} · District: {ben.district || "-"} · State: {ben.state || "-"}
      </div>
      <div className="text-xs text-slate-500">
        Status: {ben.status} · Projects: {(ben.projects || []).map((p: any) => p.name).join(", ") || "-"}
      </div>
    </div>
  );
}


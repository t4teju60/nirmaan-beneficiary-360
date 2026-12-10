import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { normalizeRole, useOptionalAuth } from "../lib/auth";
import {
  Badge, Card, Empty, ErrorBox, Modal, PROGRAM_COLORS, ProgramChip, Spinner, StatusBadge, fmtDate, fmtDateTime,
} from "../components/ui";

type Profile = any;

const EVENT_ICON: Record<string, string> = {
  enrolled: "●", completed: "✓", dropped_out: "✕", certified: "★", placed: "◆", suggested: "→", contacted: "✉",
  merged: "⇄", unmerged: "⇆", note: "•",
};

export default function ProfilePage() {
  const { id } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const { user } = useOptionalAuth();
  const role = normalizeRole(user?.role);
  const isAdmin = !role || role === "admin";
  const isPmOrAdmin = !role || role === "admin" || role === "project_manager";
  const q = useQuery({ queryKey: ["profile", id], queryFn: () => api<Profile>(`/api/beneficiaries/${id}`) });
  const [revealed, setRevealed] = useState<any>(null);
  const [mergeOpen, setMergeOpen] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const invalidate = () => qc.invalidateQueries({ queryKey: ["profile"] });
  const reveal = useMutation({ mutationFn: () => api(`/api/beneficiaries/${id}/reveal`, { method: "POST" }), onSuccess: setRevealed });
  const patch = useMutation({
    mutationFn: (body: any) => api(`/api/beneficiaries/${id}`, { method: "PATCH", body }),
    onSuccess: invalidate,
  });
  const unlink = useMutation({
    mutationFn: (rid: number) => api<any>(`/api/source-records/${rid}/unlink`, { method: "POST" }),
    onSuccess: (r) => { setMsg(`Record moved to new beneficiary ${r.nirmaan_id}`); invalidate(); },
  });
  const undo = useMutation({
    mutationFn: (logId: number) => api<any>(`/api/merges/${logId}/undo`, { method: "POST" }),
    onSuccess: (r) => { setMsg(`Unmerged. Restored beneficiary #${r.restored_beneficiary_id}`); invalidate(); },
  });

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;

  return (
    <div className="space-y-4">
      <div className="flex flex-col md:flex-row md:items-start justify-between gap-4">
        <div>
          <div className="text-xs text-slate-500"><Link to="/beneficiaries" className="hover:underline">Beneficiaries</Link> / {p.nirmaan_id}</div>
          <h1 className="h1 flex flex-wrap items-center gap-2 mt-1">
            {p.full_name}
            {p.status !== "active" && <Badge tone="gray">merged</Badge>}
            {p.is_minor && <Badge tone="amber">minor</Badge>}
            {!p.consent_cross_program && <Badge tone="red">no cross-program consent</Badge>}
            {p.pending_review_ids.length > 0 && (
              <Link to={`/review?focus=${p.pending_review_ids[0]}`}><Badge tone="amber">possible duplicate in review</Badge></Link>
            )}
          </h1>
          <div className="text-sm text-slate-500 font-mono">{p.nirmaan_id}</div>
        </div>
        <div className="flex gap-2">
          {isPmOrAdmin && (
            <button className="btn-secondary" onClick={() => setMergeOpen(true)} disabled={p.status !== "active"}>Merge another record into this</button>
          )}
        </div>
      </div>
      {p.status !== "active" && p.merged_into_id && (
        <div className="rounded-md bg-amber-50 border border-amber-200 px-3 py-2 text-sm">
          This record was merged into <button className="text-indigo-600 underline" onClick={() => nav(`/beneficiaries/${p.merged_into_id}`)}>#{p.merged_into_id}</button>.
        </div>
      )}
      {msg && <div className="rounded-md bg-emerald-50 border border-emerald-200 px-3 py-2 text-sm text-emerald-800">{msg}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card title="Details" className="lg:col-span-1">
          <dl className="grid grid-cols-3 gap-y-2 text-sm">
            <Row k="Date of birth" v={p.dob_precision === "exact" ? fmtDate(p.dob) : p.dob ? `${p.dob.slice(0, 4)} (${p.dob_precision?.replace("_", " ")})` : "-"} />
            <Row k="Age" v={p.age ?? "-"} />
            <Row k="Gender" v={p.gender || "-"} />
            <Row k="Guardian" v={p.guardian_name || "-"} />
            <Row k="Phone" v={<span className="font-mono">{revealed ? revealed.phone || "-" : p.phone || "-"}</span>} />
            <Row k="Guardian phone" v={<span className="font-mono">{revealed ? revealed.guardian_phone || "-" : p.guardian_phone || "-"}</span>} />
            <Row k="Email" v={revealed ? revealed.email || "-" : p.email || "-"} />
            <Row k="Village" v={p.village || "-"} />
            <Row k="District" v={p.district || "-"} />
            <Row k="State" v={p.state || "-"} />
            <Row k="Education" v={p.education_level || "-"} />
          </dl>
          <div className="flex flex-wrap gap-2 mt-3">
            {isPmOrAdmin && !revealed && <button className="btn-secondary" onClick={() => reveal.mutate()}>Reveal contact (audited)</button>}
          </div>
          <div className="mt-4 space-y-2 text-sm border-t border-slate-100 pt-3">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={p.consent_cross_program} onChange={(e) => patch.mutate({ consent_cross_program: e.target.checked })} />
              Consent to use data across programs
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={p.consent_contact} onChange={(e) => patch.mutate({ consent_contact: e.target.checked })} />
              Consent to be contacted
            </label>
            <label className="flex items-center gap-2">
              Preferred language
              <select className="input w-32" value={p.preferred_language} onChange={(e) => patch.mutate({ preferred_language: e.target.value })}>
                <option value="en">English</option><option value="hi">Hindi</option><option value="kn">Kannada</option>
              </select>
            </label>
          </div>
        </Card>

        <Card title="Journey across programs" className="lg:col-span-2">
          <Journey enrollments={p.enrollments} />
          <h3 className="text-sm font-semibold text-slate-700 mt-5 mb-2">Timeline</h3>
          {p.timeline.length === 0 ? <Empty>No events.</Empty> : (
            <ol className="relative border-l-2 border-slate-200 ml-2 space-y-3">
              {p.timeline.map((e: any) => (
                <li key={e.id} className="ml-4">
                  <span className="absolute -left-[9px] flex h-4 w-4 items-center justify-center rounded-full text-[10px] text-white"
                    style={{ background: PROGRAM_COLORS[e.program] || "#94a3b8" }}>{EVENT_ICON[e.type] || "•"}</span>
                  <div className="text-xs text-slate-400">{fmtDate(e.date)} · {e.type.replace("_", " ")}</div>
                  <div className="text-sm text-slate-800">{e.description}</div>
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card title={`Linked source records (${p.source_records.length})`}>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead><tr><th className="th">Portal</th><th className="th">Portal ID</th><th className="th">Name as recorded</th><th className="th">Link</th><th className="th"></th></tr></thead>
              <tbody>
                {p.source_records.map((r: any) => (
                  <tr key={r.id}>
                    <td className="td"><Badge tone="indigo">{r.portal}</Badge> <span className="text-xs text-slate-400">{r.source_mode}</span></td>
                    <td className="td font-mono text-xs">{r.portal_record_id}</td>
                    <td className="td">{r.name}<div className="text-xs text-slate-400">{r.dob_precision === "exact" ? r.dob : r.dob_precision} · {r.district || "-"}{r.state ? `, ${r.state}` : ""}</div></td>
                    <td className="td"><StatusBadge status={r.match_status} /></td>
                    <td className="td">
                      {isAdmin && p.source_records.length > 1 && <ConfirmButton label="Unlink" onConfirm={() => unlink.mutate(r.id)} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title="Identifiers">
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead><tr><th className="th">Type</th><th className="th">Value</th><th className="th">Source</th><th className="th">Seen</th></tr></thead>
              <tbody>
                {p.identifiers.map((i: any, k: number) => (
                  <tr key={k}>
                    <td className="td">{i.type.replace("_", " ")} {i.is_primary && <Badge tone="green">primary</Badge>}</td>
                    <td className="td font-mono text-xs">{i.value}</td>
                    <td className="td">{i.portal || "-"}</td>
                    <td className="td text-xs text-slate-500">{fmtDate(i.first_seen)}{i.last_seen !== i.first_seen ? ` – ${fmtDate(i.last_seen)}` : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card title="Next-stage suggestions">
          {p.suggestions.length === 0 ? <Empty>None.</Empty> : p.suggestions.map((s: any) => (
            <div key={s.id} className="flex items-start justify-between border-b border-slate-100 py-2 last:border-0">
              <div>
                <div className="text-sm font-medium"><ProgramChip code={s.to_program} /> {s.to_program_name}</div>
                <ul className="text-xs text-slate-500 list-disc ml-4 mt-1">{s.reasons.map((r: string, i: number) => <li key={i}>{r}</li>)}</ul>
              </div>
              <StatusBadge status={s.status} />
            </div>
          ))}
        </Card>
        <Card title="Message history">
          {p.messages.length === 0 ? <Empty>No messages.</Empty> : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead><tr><th className="th">When</th><th className="th">Channel</th><th className="th">To</th><th className="th">Status</th></tr></thead>
                <tbody>
                  {p.messages.map((m: any) => (
                    <tr key={m.id} title={m.body}>
                      <td className="td text-xs">{fmtDateTime(m.sent_at || m.scheduled_at)}</td>
                      <td className="td">{m.channel} · {m.language}</td>
                      <td className="td">{m.recipient_type}</td>
                      <td className="td"><StatusBadge status={m.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card title="Merges into this record">
          {p.merges.length === 0 ? <Empty>No merges.</Empty> : p.merges.map((m: any) => (
            <div key={m.id} className="flex flex-wrap items-center justify-between gap-2 text-sm py-1">
              <span>{m.from_nirmaan_id} · {m.reason} · {fmtDateTime(m.created_at)}</span>
              {m.undone_at ? <Badge>undone</Badge> : isAdmin ? <button className="btn-secondary" onClick={() => undo.mutate(m.id)}>Unmerge</button> : <Badge tone="gray">merged</Badge>}
            </div>
          ))}
          <ErrorBox error={undo.error || unlink.error} />
        </Card>
        <Card title="Audit trail">
          {p.audit.length === 0 ? <Empty>No entries.</Empty> : (
            <ul className="text-xs space-y-1 max-h-60 overflow-y-auto">
              {p.audit.map((a: any) => <li key={a.id}><span className="text-slate-400">{fmtDateTime(a.ts)}</span> · {a.action}</li>)}
            </ul>
          )}
        </Card>
      </div>
      <MergeDialog open={mergeOpen} onClose={() => setMergeOpen(false)} intoId={p.id} onDone={(m) => { setMsg(m); invalidate(); }} />
    </div>
  );
}

function ConfirmButton({ label, onConfirm }: { label: string; onConfirm: () => void }) {
  const [armed, setArmed] = useState(false);
  return armed ? (
    <span className="text-xs whitespace-nowrap">
      <button className="text-rose-600 font-medium hover:underline" onClick={() => { setArmed(false); onConfirm(); }}>Confirm</button>
      {" · "}<button className="text-slate-500 hover:underline" onClick={() => setArmed(false)}>Cancel</button>
    </span>
  ) : (
    <button className="text-xs text-rose-600 hover:underline" title="Move this record into its own beneficiary; it will not be re-linked automatically" onClick={() => setArmed(true)}>{label}</button>
  );
}

function Row({ k, v }: { k: string; v: any }) {
  return (<><dt className="text-slate-500">{k}</dt><dd className="col-span-2 text-slate-800 break-words min-w-0">{v}</dd></>);
}

function Journey({ enrollments }: { enrollments: any[] }) {
  const stages = ["SA", "SD", "IH"];
  const names: Record<string, string> = { SA: "School Adoption", SD: "Skill Development", IH: "Impact Hiring" };
  return (
    <div className="flex flex-col md:flex-row items-stretch gap-2">
      {stages.map((code, i) => {
        const es = enrollments.filter((e) => e.program === code);
        return (
          <div key={code} className="flex items-center gap-2 flex-1">
            <div className={`flex-1 rounded-lg border p-3 ${es.length ? "border-slate-200 bg-white text-slate-700 border-t-4" : "border-dashed border-slate-300 text-slate-400"}`}
              style={es.length ? { borderTopColor: PROGRAM_COLORS[code] } : {}}>
              <div className="text-xs font-semibold uppercase">{names[code]}</div>
              {es.length === 0 ? <div className="text-xs mt-1">Not enrolled</div> : es.map((e) => (
                <div key={e.id} className="text-xs mt-1">
                  {e.status.replace("_", " ")} · {fmtDate(e.start_date)}{e.exit_date ? ` → ${fmtDate(e.exit_date)}` : ""}
                  {e.outcome && <div className="text-slate-500">{e.outcome}</div>}
                </div>
              ))}
            </div>
            {i < stages.length - 1 && <span className="text-slate-300 hidden md:inline">›</span>}
          </div>
        );
      })}
    </div>
  );
}

function MergeDialog({ open, onClose, intoId, onDone }: { open: boolean; onClose: () => void; intoId: number; onDone: (m: string) => void }) {
  const [q, setQ] = useState("");
  const [reason, setReason] = useState("");
  const res = useQuery({
    queryKey: ["merge-search", q], enabled: open && q.length >= 2,
    queryFn: () => api<any>("/api/beneficiaries", { query: { q, page_size: 10 } }),
  });
  const m = useMutation({
    mutationFn: (other: number) => api<any>(`/api/beneficiaries/${intoId}/merge`, { body: { other_id: other, reason } }),
    onSuccess: () => { onDone("Merged. You can undo this from 'Merges into this record'."); onClose(); },
  });
  return (
    <Modal open={open} onClose={onClose} title="Merge another beneficiary into this one">
      <input className="input mb-2" placeholder="Search by name, phone, ID" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
      <input className="input mb-2" placeholder="Reason (recorded in audit log)" value={reason} onChange={(e) => setReason(e.target.value)} />
      <ErrorBox error={m.error} />
      <ul className="divide-y divide-slate-100">
        {res.data?.items.filter((b: any) => b.id !== intoId).map((b: any) => (
          <li key={b.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span>{b.nirmaan_id} · {b.full_name} · {b.dob || "-"} · {b.district || "-"}{b.state ? `, ${b.state}` : ""}</span>
            <button className="btn-primary" onClick={() => m.mutate(b.id)}>Merge</button>
          </li>
        ))}
      </ul>
    </Modal>
  );
}

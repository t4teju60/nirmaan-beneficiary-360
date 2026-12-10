import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Badge, Card, Empty, ErrorBox, Pagination, Spinner, StatusBadge, fmtDateTime } from "../components/ui";

export default function Campaigns() {
  const [sp, setSp] = useSearchParams();
  const sel = sp.get("id") ? Number(sp.get("id")) : null;
  const [page, setPage] = useState(1);
  const list = useQuery({ queryKey: ["campaigns", page], queryFn: () => api<any>("/api/campaigns", { query: { page, page_size: 15 } }), refetchInterval: 3000 });
  return (
    <div className="space-y-4">
      <h1 className="h1">Messages & campaigns</h1>
      <div className="grid grid-cols-1 xl:grid-cols-5 gap-4">
        <Card title="Campaigns" className="xl:col-span-2">
          <ErrorBox error={list.error} />
          {list.isLoading ? <Spinner /> : list.data.items.length === 0 ? <Empty>No campaigns yet. Start one from Suggestions.</Empty> : (
            <ul className="divide-y divide-slate-100">
              {list.data.items.map((c: any) => (
                <li key={c.id}>
                  <button className={`w-full text-left px-2 py-2 rounded ${sel === c.id ? "bg-indigo-50" : "hover:bg-slate-50"}`} onClick={() => setSp({ id: String(c.id) })}>
                    <div className="flex justify-between text-sm"><span className="font-medium">{c.name}</span><StatusBadge status={c.status} /></div>
                    <div className="text-xs text-slate-500">{c.channel} · {c.language || "preferred language"} · {fmtDateTime(c.created_at)}</div>
                    <div className="flex flex-wrap gap-1 mt-1">{Object.entries(c.stats || {}).map(([k, v]: any) => <Badge key={k}>{k.replace(/_/g, " ")}: {v}</Badge>)}</div>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {list.data && <Pagination page={page} pageSize={15} total={list.data.total} onPage={setPage} />}
        </Card>
        <div className="xl:col-span-3 space-y-4">
          {sel ? <CampaignDetail id={sel} /> : <Card title="Delivery"><Empty>Select a campaign.</Empty></Card>}
          <OptOuts />
        </div>
      </div>
    </div>
  );
}

function CampaignDetail({ id }: { id: number }) {
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["campaign", id, status, page],
    queryFn: () => api<any>(`/api/campaigns/${id}`, { query: { status, page, page_size: 20 } }),
    refetchInterval: (qq) => (qq.state.data?.status === "done" ? false : 1500),
  });
  const retry = useMutation({
    mutationFn: (body: any) => api<any>("/api/notifications/retry", { body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["campaign", id] }),
  });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const c = q.data;
  return (
    <Card title={`${c.name} · ${c.template_code}`} actions={c.counts.failed ? <button className="btn-secondary" onClick={() => retry.mutate({ campaign_id: id })}>Retry {c.counts.failed} failed</button> : null}>
      <div className="flex flex-wrap gap-1 mb-3">
        <button className={!status ? "btn-primary" : "btn-secondary"} onClick={() => { setStatus(""); setPage(1); }}>all</button>
        {Object.entries(c.counts).map(([k, v]: any) => (
          <button key={k} className={status === k ? "btn-primary" : "btn-secondary"} onClick={() => { setStatus(k); setPage(1); }}>{k.replace(/_/g, " ")} ({v})</button>
        ))}
      </div>
      <ErrorBox error={retry.error} />
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr>{["Beneficiary", "To", "Lang", "Status", "Attempts", "Sent", ""].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
          <tbody>
            {c.notifications.items.map((n: any) => (
              <tr key={n.id} title={n.body}>
                <td className="td"><Link className="text-indigo-700 hover:underline" to={`/beneficiaries/${n.beneficiary_id}`}>{n.beneficiary_name}</Link></td>
                <td className="td text-xs">{n.recipient_type} <span className="font-mono">{n.recipient || "-"}</span></td>
                <td className="td">{n.language}</td>
                <td className="td"><StatusBadge status={n.status} />{n.error && <div className="text-xs text-rose-600">{n.error}</div>}</td>
                <td className="td">{n.attempts}</td>
                <td className="td text-xs">{fmtDateTime(n.sent_at)}</td>
                <td className="td">{n.status === "failed" && <button className="text-xs text-indigo-600 hover:underline" onClick={() => retry.mutate({ notification_ids: [n.id] })}>retry</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pagination page={page} pageSize={20} total={c.notifications.total} onPage={setPage} />
    </Card>
  );
}

function OptOuts() {
  const qc = useQueryClient();
  const [contact, setContact] = useState("");
  const [reason, setReason] = useState("");
  const q = useQuery({ queryKey: ["opt-outs"], queryFn: () => api<any[]>("/api/opt-outs") });
  const add = useMutation({
    mutationFn: () => api("/api/opt-outs", { body: { contact, reason } }),
    onSuccess: () => { setContact(""); setReason(""); qc.invalidateQueries({ queryKey: ["opt-outs"] }); },
  });
  const del = useMutation({ mutationFn: (id: number) => api(`/api/opt-outs/${id}`, { method: "DELETE" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["opt-outs"] }) });
  return (
    <Card title="Opt-out list">
      <div className="flex flex-col sm:flex-row gap-2 mb-3">
        <input className="input" placeholder="Phone or email" value={contact} onChange={(e) => setContact(e.target.value)} />
        <input className="input" placeholder="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
        <button className="btn-primary justify-center sm:justify-start" disabled={!contact} onClick={() => add.mutate()}>Add</button>
      </div>
      <ErrorBox error={add.error} />
      {q.data?.length === 0 ? <Empty>Nobody has opted out.</Empty> : (
        <ul className="text-sm divide-y divide-slate-100">
          {q.data?.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 py-1">
              <span><span className="font-mono">{o.contact}</span> <span className="text-slate-400">{o.reason}</span></span>
              <button className="text-xs text-rose-600 hover:underline" onClick={() => del.mutate(o.id)}>remove</button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

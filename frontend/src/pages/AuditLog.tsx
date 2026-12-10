import { useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Badge, Card, Empty, ErrorBox, Pagination, Spinner, fmtDateTime } from "../components/ui";

const SENSITIVE = new Set(["view_profile", "reveal_contact", "export", "merge", "unmerge", "unlink", "send", "import", "view_scan"]);

export default function AuditLog() {
  const [tab, setTab] = useState<"audit" | "app_logs">("audit");
  const [action, setAction] = useState("");
  const [entity, setEntity] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);

  const q = useQuery({
    queryKey: ["audit", action, entity, from, to, page],
    enabled: tab === "audit",
    queryFn: () => api<any>("/api/audit-log", { query: { action, entity_type: entity, date_from: from, date_to: to, page, page_size: 50 } }),
    placeholderData: keepPreviousData,
  });

  const appQ = useQuery({
    queryKey: ["app-logs", page],
    enabled: tab === "app_logs",
    queryFn: () => api<any>("/api/app-logs", { query: { page, page_size: 50 } }),
    placeholderData: keepPreviousData,
  });

  const link = (a: any) =>
    a.entity_type === "beneficiary" && a.entity_id ? (
      <Link className="text-indigo-600 hover:underline" to={`/beneficiaries/${a.entity_id}`}>#{a.entity_id}</Link>
    ) : a.entity_type === "ocr_document" && a.entity_id ? (
      <Link className="text-indigo-600 hover:underline" to={`/ocr/${a.entity_id}`}>#{a.entity_id}</Link>
    ) : a.entity_type === "campaign" && a.entity_id ? (
      <Link className="text-indigo-600 hover:underline" to={`/campaigns?id=${a.entity_id}`}>#{a.entity_id}</Link>
    ) : a.entity_id ? (
      `#${a.entity_id}`
    ) : (
      ""
    );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="h1">Audit log</h1>
        <div className="flex flex-wrap gap-1">
          <button className={tab === "audit" ? "btn-primary" : "btn-secondary"} onClick={() => { setTab("audit"); setPage(1); }}>Audit trail</button>
          <button className={tab === "app_logs" ? "btn-primary" : "btn-secondary"} onClick={() => { setTab("app_logs"); setPage(1); }}>App logs (app_logs)</button>
        </div>
      </div>

      {tab === "audit" ? (
        <Card>
          <div className="flex flex-wrap gap-2 mb-3 items-end">
            <select className="input w-full md:w-48" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} aria-label="Action">
              <option value="">All actions</option>{q.data?.actions.map((a: string) => <option key={a}>{a}</option>)}
            </select>
            <select className="input w-full md:w-48" value={entity} onChange={(e) => { setEntity(e.target.value); setPage(1); }} aria-label="Entity">
              <option value="">All entities</option>{q.data?.entity_types.map((a: string) => <option key={a}>{a}</option>)}
            </select>
            <label className="text-xs text-slate-500 w-full sm:w-auto">From<input type="date" className="input" value={from} onChange={(e) => { setFrom(e.target.value); setPage(1); }} /></label>
            <label className="text-xs text-slate-500 w-full sm:w-auto">To<input type="date" className="input" value={to} onChange={(e) => { setTo(e.target.value); setPage(1); }} /></label>
          </div>
          <ErrorBox error={q.error} />
          {q.isLoading ? <Spinner /> : q.data.items.length === 0 ? <Empty>No entries.</Empty> : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr>{["When", "User", "Action", "Entity", "Detail"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
                <tbody className={q.isFetching ? "opacity-60" : ""}>
                  {q.data.items.map((a: any) => (
                    <tr key={a.id} className="align-top">
                      <td className="td text-xs whitespace-nowrap">{fmtDateTime(a.ts)}</td>
                      <td className="td text-xs">{a.user}</td>
                      <td className="td"><Badge tone={SENSITIVE.has(a.action) ? "amber" : "gray"}>{a.action}</Badge></td>
                      <td className="td text-xs">{a.entity_type} {link(a)}</td>
                      <td className="td text-xs font-mono text-slate-500 max-w-md truncate" title={a.detail ? JSON.stringify(a.detail) : ""}>{a.detail ? JSON.stringify(a.detail) : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {q.data && <Pagination page={page} pageSize={50} total={q.data.total} onPage={setPage} />}
        </Card>
      ) : (
        <Card title="Application Change Logs (app_logs)">
          <ErrorBox error={appQ.error} />
          {appQ.isLoading ? <Spinner /> : appQ.data.items.length === 0 ? <Empty>No app_logs entries.</Empty> : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr>{["When", "Actor", "Action", "Table", "Record", "Old Value", "New Value"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
                <tbody>
                  {appQ.data.items.map((l: any) => (
                    <tr key={l.id} className="align-top">
                      <td className="td text-xs whitespace-nowrap">{fmtDateTime(l.created_at)}</td>
                      <td className="td text-xs">{l.actor || "system"}</td>
                      <td className="td"><Badge tone="indigo">{l.action}</Badge></td>
                      <td className="td text-xs font-mono">{l.table_name}</td>
                      <td className="td text-xs">{l.record_id || "-"}</td>
                      <td className="td text-xs font-mono text-slate-500 max-w-xs truncate">{l.old_value ? JSON.stringify(l.old_value) : "-"}</td>
                      <td className="td text-xs font-mono text-slate-700 max-w-xs truncate">{l.new_value ? JSON.stringify(l.new_value) : "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {appQ.data && <Pagination page={page} pageSize={50} total={appQ.data.total} onPage={setPage} />}
        </Card>
      )}
    </div>
  );
}

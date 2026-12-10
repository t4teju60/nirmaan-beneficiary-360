import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Badge, Card, Empty, ErrorBox, Pagination, Spinner, StatusBadge, fmtDateTime } from "../components/ui";

export default function OcrList() {
  const qc = useQueryClient();
  const [files, setFiles] = useState<FileList | null>(null);
  const [layout, setLayout] = useState("auto");
  const [status, setStatus] = useState("pending_review");
  const [page, setPage] = useState(1);
  const [jobId, setJobId] = useState<number | null>(null);

  const docs = useQuery({
    queryKey: ["ocr-docs", status, page],
    queryFn: () => api<any>("/api/ocr/documents", { query: { status, page, page_size: 20 } }),
    refetchInterval: 3000,
  });
  const job = useQuery({
    queryKey: ["job", jobId], enabled: !!jobId,
    queryFn: () => api<any>(`/api/ingestion-jobs/${jobId}`),
    refetchInterval: (q) => (q.state.data?.status === "done" || q.state.data?.status === "failed" ? false : 1000),
  });
  const upload = useMutation({
    mutationFn: () => {
      const f = new FormData();
      Array.from(files || []).forEach((x) => f.append("files", x));
      f.append("layout", layout);
      return api<any>("/api/ingest/ocr/upload", { form: f, method: "POST" });
    },
    onSuccess: (r) => { setJobId(r.job_id); setFiles(null); qc.invalidateQueries({ queryKey: ["ocr-docs"] }); },
  });
  const counts = docs.data?.counts || {};

  return (
    <div className="space-y-4">
      <h1 className="h1">Scanned paper records (OCR)</h1>
      <Card title="Upload scans">
        <div className="flex flex-wrap gap-3 items-end">
          <div className="w-full md:w-auto">
            <label className="label">Images or PDFs</label>
            <input type="file" multiple accept=".png,.jpg,.jpeg,.pdf" className="input" onChange={(e) => setFiles(e.target.files)} />
          </div>
          <div className="w-full md:w-auto">
            <label className="label">Layout</label>
            <select className="input w-full md:w-48" value={layout} onChange={(e) => setLayout(e.target.value)}>
              <option value="auto">Detect automatically</option>
              <option value="form">Single-person form</option>
              <option value="register">Register page (table)</option>
            </select>
          </div>
          <button className="btn-primary" disabled={!files?.length || upload.isPending} onClick={() => upload.mutate()}>
            {upload.isPending ? "Uploading..." : `Upload ${files?.length || ""}`}
          </button>
        </div>
        <div className="mt-3"><ErrorBox error={upload.error} /></div>
        {job.data && (
          <div className="mt-3 text-sm flex items-center gap-2">
            <StatusBadge status={job.data.status} />
            {job.data.status === "done"
              ? <span>{job.data.stats.documents} page(s) read, {job.data.stats.records_extracted} record(s) extracted (engine: {job.data.stats.engine}). Verify them below.</span>
              : <span>Reading scans...</span>}
          </div>
        )}
        <p className="text-xs text-slate-400 mt-3">Nothing from a scan enters the system until a person verifies it. Low-confidence fields are highlighted on the verification screen.</p>
      </Card>
      <Card title="Documents" actions={
        <div className="flex flex-wrap gap-1">
          {["pending_review", "verified", "rejected"].map((s) => (
            <button key={s} className={status === s ? "btn-primary" : "btn-secondary"} onClick={() => { setStatus(s); setPage(1); }}>
              {s.replace("_", " ")} ({counts[s] ?? 0})
            </button>
          ))}
        </div>
      }>
        <ErrorBox error={docs.error} />
        {docs.isLoading ? <Spinner /> : docs.data.items.length === 0 ? <Empty>No documents.</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr>{["#", "File", "Page", "Layout", "Records", "Low-confidence fields", "Uploaded", "Status", ""].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
              <tbody>
                {docs.data.items.map((d: any) => (
                  <tr key={d.id} className="hover:bg-slate-50">
                    <td className="td">{d.id}</td>
                    <td className="td">{d.original_name}</td>
                    <td className="td">{d.page_no}</td>
                    <td className="td">{d.layout}</td>
                    <td className="td">{d.records}</td>
                    <td className="td">{d.low_confidence_fields > 0 ? <Badge tone="amber">{d.low_confidence_fields}</Badge> : <Badge tone="green">0</Badge>}</td>
                    <td className="td text-xs">{fmtDateTime(d.created_at)}</td>
                    <td className="td"><StatusBadge status={d.status} /></td>
                    <td className="td"><Link className="text-indigo-600 hover:underline" to={`/ocr/${d.id}`}>{d.status === "pending_review" ? "Verify" : "Open"}</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {docs.data && <Pagination page={page} pageSize={20} total={docs.data.total} onPage={setPage} />}
      </Card>
    </div>
  );
}

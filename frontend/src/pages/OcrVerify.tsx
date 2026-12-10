import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, imageUrl } from "../lib/api";
import { Badge, Card, ErrorBox, Spinner, StatusBadge } from "../components/ui";

const FIELDS: [string, string][] = [
  ["full_name", "Name"], ["dob", "DOB / age"], ["gender", "Gender"], ["guardian_name", "Guardian"], ["village", "Village"],
  ["district", "District"], ["state", "State"], ["phone", "Mobile"], ["education", "Education"],
];

export default function OcrVerify() {
  const { id } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["ocr-doc", id], queryFn: () => api<any>(`/api/ocr/documents/${id}`) });
  const [img, setImg] = useState<string | null>(null);
  const [records, setRecords] = useState<any[]>([]);
  const [portal, setPortal] = useState("");
  const [zoom, setZoom] = useState(false);
  const portals = useQuery({ queryKey: ["portals"], queryFn: () => api<any[]>("/api/portals") });

  useEffect(() => {
    let url: string | null = null;
    imageUrl(`/api/ocr/documents/${id}/image`).then((u) => { url = u; setImg(u); }).catch(() => setImg(null));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [id]);
  useEffect(() => {
    if (q.data) {
      setRecords(q.data.extracted.map((r: any) => ({ ...r, include: true })));
      setPortal(q.data.suggested_portal || "");
    }
  }, [q.data]);

  const verify = useMutation({
    mutationFn: (action: string) => api<any>(`/api/ocr/${id}/verify`, { body: { action, records, portal_code: portal || undefined } }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["ocr-doc", id] }); qc.invalidateQueries({ queryKey: ["ocr-docs"] }); },
  });

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data;
  const th = d.threshold;
  const editable = d.status === "pending_review";
  const result = verify.data?.linked || d.linked;
  const set = (i: number, k: string, v: any) => setRecords((rs) => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r)));

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <div className="text-xs text-slate-500"><Link to="/ocr" className="hover:underline">Scanned records</Link> / #{d.id}</div>
          <h1 className="h1 flex flex-wrap items-center gap-2">{d.original_name} <Badge>{d.layout}</Badge> <StatusBadge status={verify.data?.status || d.status} /></h1>
        </div>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <Card title="Scanned image" actions={<button className="btn-secondary" onClick={() => setZoom(!zoom)}>{zoom ? "Fit" : "Zoom"}</button>}>
          <div className={`overflow-auto border border-slate-200 rounded ${zoom ? "max-h-[80vh]" : ""}`}>
            {img ? <img src={img} alt="scan" className={zoom ? "max-w-none w-[1240px]" : "w-full"} /> : <Spinner label="Loading image..." />}
          </div>
        </Card>
        <Card title={`Extracted fields (${records.length} record${records.length === 1 ? "" : "s"})`}>
          <div className="flex flex-wrap items-center gap-2 mb-3 text-sm">
            <label className="text-slate-600">Program / portal</label>
            <select className="input w-full md:w-56" value={portal} disabled={!editable} onChange={(e) => setPortal(e.target.value)}>
              <option value="">— choose —</option>
              {portals.data?.map((p: any) => <option key={p.code} value={p.code}>{p.name}</option>)}
            </select>
            <span className="text-xs text-slate-400 ml-auto"><span className="inline-block w-3 h-3 bg-amber-100 border border-amber-300 rounded align-middle" /> confidence below {th}</span>
          </div>
          <div className="space-y-3 max-h-[70vh] overflow-y-auto pr-1">
            {records.map((r, i) => (
              <div key={i} className={`rounded-md border p-3 ${r.include ? "border-slate-200" : "border-slate-100 opacity-50"}`}>
                {records.length > 1 && (
                  <label className="flex items-center gap-2 text-sm font-medium mb-2">
                    <input type="checkbox" checked={r.include} disabled={!editable} onChange={(e) => set(i, "include", e.target.checked)} /> Row {i + 1}
                  </label>
                )}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {FIELDS.map(([k, label]) => {
                    const c = d.confidences?.[i]?.[k] ?? 0;
                    const low = c < th && (r[k] || ["full_name", "dob", "phone"].includes(k));
                    return (
                      <div key={k}>
                        <label className="label flex justify-between"><span>{label}</span><span className={low ? "text-amber-600" : "text-slate-400"}>{Math.round(c)}</span></label>
                        <input className={`input ${low ? "bg-amber-50 border-amber-300" : ""}`} value={r[k] ?? ""} disabled={!editable}
                          onChange={(e) => set(i, k, e.target.value)} aria-label={`${label} row ${i + 1}`} />
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
          {editable && (
            <div className="flex flex-wrap gap-2 mt-4">
              <button className="btn-success" disabled={verify.isPending || !portal} onClick={() => verify.mutate("approve")}>Approve & import</button>
              <button className="btn-danger" disabled={verify.isPending} onClick={() => verify.mutate("reject")}>Reject</button>
              <button className="btn-secondary" onClick={() => nav("/ocr")}>Back</button>
            </div>
          )}
          <div className="mt-3"><ErrorBox error={verify.error} /></div>
          {result?.length > 0 && (
            <div className="mt-4">
              <h3 className="text-sm font-semibold mb-1">Result</h3>
              <ul className="text-sm space-y-1">
                {result.map((l: any) => (
                  <li key={l.portal_record_id}>
                    {l.portal_record_id} → <StatusBadge status={l.match_status} />{" "}
                    <Link className="text-indigo-600 hover:underline" to={`/beneficiaries/${l.beneficiary_id}`}>open beneficiary</Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <details className="mt-4 text-xs text-slate-500"><summary>Raw OCR text</summary><pre className="whitespace-pre-wrap mt-2">{d.raw_text}</pre></details>
        </Card>
      </div>
    </div>
  );
}

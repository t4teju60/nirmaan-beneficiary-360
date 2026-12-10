import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, download } from "../lib/api";
import { Badge, Card, Empty, ErrorBox, Pagination, Spinner, StatusBadge, fmtDateTime, useDebounced } from "../components/ui";

type Portal = { id: number; code: string; name: string; field_schema: { fields: { name: string; label: string; type?: string }[] } };

const TABS = [
  { key: "spreadsheet", label: "Upload spreadsheet" },
  { key: "manual", label: "Manual entry" },
  { key: "jobs", label: "Import history" },
];

export default function Ingest() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || "spreadsheet";
  const portals = useQuery({ queryKey: ["portals"], queryFn: () => api<Portal[]>("/api/portals") });
  return (
    <div className="space-y-4">
      <h1 className="h1">Ingest data</h1>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto whitespace-nowrap">
        {TABS.map((t) => (
          <button key={t.key} onClick={() => setSp({ tab: t.key })}
            className={`px-3 py-2 text-sm -mb-px border-b-2 ${tab === t.key ? "border-indigo-600 text-indigo-700 font-medium" : "border-transparent text-slate-500 hover:text-slate-700"}`}>
            {t.label}
          </button>
        ))}
        <Link to="/ocr" className="px-3 py-2 text-sm text-slate-500 hover:text-slate-700">Scanned forms (OCR) →</Link>
      </div>
      <ErrorBox error={portals.error} />
      {portals.data && tab === "spreadsheet" && <SpreadsheetWizard portals={portals.data} initialPortal={sp.get("portal")} />}
      {portals.data && tab === "manual" && <ManualEntry portals={portals.data} />}
      {tab === "jobs" && <JobHistory />}
    </div>
  );
}

// ------------------------------------------------------------------ spreadsheet

function SpreadsheetWizard({ portals, initialPortal }: { portals: Portal[]; initialPortal?: string | null }) {
  const location = useLocation();
  const handedFile: File | null = (location.state as any)?.file instanceof File ? (location.state as any).file : null;
  const [portal, setPortal] = useState(portals.some((p) => p.code === initialPortal) ? initialPortal! : portals[0]?.code || "");
  const [file, setFile] = useState<File | null>(handedFile);
  const [preview, setPreview] = useState<any>(null);
  const [mapping, setMapping] = useState<Record<string, string | null>>({});
  const [saveName, setSaveName] = useState("");
  const [jobId, setJobId] = useState<number | null>(null);
  const step = jobId ? 3 : preview ? 2 : 1;

  const doPreview = useMutation({
    mutationFn: (opts: { mapping?: Record<string, string | null> }) => {
      const f = new FormData();
      f.append("portal_code", portal);
      if (preview?.upload_token) f.append("upload_token", preview.upload_token);
      else if (file) f.append("file", file);
      if (opts.mapping) f.append("mapping", JSON.stringify(opts.mapping));
      return api<any>("/api/ingest/spreadsheet/preview", { form: f, method: "POST" });
    },
    onSuccess: (d) => {
      setPreview((old: any) => ({ ...d, filename: old?.filename || d.filename }));
      setMapping(d.mapping);
    },
  });
  const commit = useMutation({
    mutationFn: () => api<any>("/api/ingest/spreadsheet/commit", {
      body: { upload_token: preview.upload_token, portal_code: portal, mapping, filename: preview.filename, save_mapping_name: saveName || undefined },
    }),
    onSuccess: (d) => setJobId(d.job_id),
  });
  // a file chosen in the "Bulk upload" dialog goes straight to the column-matching step
  const autoStarted = useRef(false);
  useEffect(() => {
    if (handedFile && !autoStarted.current) {
      autoStarted.current = true;
      window.history.replaceState({ ...window.history.state, usr: undefined }, "");
      doPreview.mutate({});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const reset = () => { setFile(null); setPreview(null); setMapping({}); setJobId(null); setSaveName(""); doPreview.reset(); commit.reset(); };

  const used = useMemo(() => {
    const c: Record<string, number> = {};
    Object.values(mapping).forEach((v) => v && (c[v] = (c[v] || 0) + 1));
    return c;
  }, [mapping]);
  const missingRequired = ["portal_record_id", "full_name"].filter((f) => !used[f]);
  const dupes = Object.entries(used).filter(([, n]) => n > 1).map(([k]) => k);

  return (
    <div className="space-y-4">
      <Steps step={step} labels={["Choose file", "Map columns & preview", "Import"]} />
      {step === 1 && (
        <Card title="1. Choose portal and file">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
            <div>
              <label className="label">Portal</label>
              <select className="input" value={portal} onChange={(e) => setPortal(e.target.value)}>
                {portals.map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}
              </select>
            </div>
            <div className="md:col-span-2">
              <label className="label">Spreadsheet (.xlsx or .csv)</label>
              <input type="file" accept=".xlsx,.xlsm,.csv" className="input" onChange={(e) => setFile(e.target.files?.[0] || null)} />
            </div>
          </div>
          <div className="flex flex-wrap gap-2 mt-4">
            <button className="btn-primary" disabled={!file || doPreview.isPending} onClick={() => doPreview.mutate({})}>
              {doPreview.isPending ? "Reading..." : "Read file"}
            </button>
          </div>
          <div className="mt-3"><ErrorBox error={doPreview.error} /></div>
          <p className="text-xs text-slate-400 mt-3">Title rows, merged cells, totals rows and blank rows are handled automatically. Aadhaar numbers are hashed, never stored.</p>
        </Card>
      )}

      {step === 2 && preview && (
        <>
          <Card title={`2. Map columns · ${preview.filename}`} actions={<button className="btn-secondary" onClick={reset}>Start over</button>}>
            <div className="text-sm text-slate-600 mb-3 flex flex-wrap gap-3">
              <span>Header found on row {preview.header_row}</span>
              <span>{preview.totals.rows.toLocaleString()} data rows</span>
              {preview.skipped_rows?.length > 0 && <span>{preview.skipped_rows.length} non-data rows skipped</span>}
              <Badge tone={preview.mapping_source.startsWith("saved") ? "green" : "indigo"}>
                mapping: {preview.mapping_source.replace("saved:", "saved · ")}
              </Badge>
            </div>
            {preview.saved_mappings.length > 0 && (
              <div className="flex flex-wrap gap-2 items-center mb-3 text-sm">
                <span className="text-slate-500">Apply saved mapping:</span>
                {preview.saved_mappings.map((m: any) => (
                  <button key={m.id} className="btn-secondary" onClick={() => {
                    const mm = Object.fromEntries(preview.headers.map((h: string) => [h, m.mapping[h] ?? null]));
                    setMapping(mm); doPreview.mutate({ mapping: mm });
                  }}>{m.name}</button>
                ))}
              </div>
            )}
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2">
              {preview.headers.map((h: string) => (
                <div key={h} className="flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-2">
                  <span className="text-sm sm:w-1/2 truncate" title={h}>{h}</span>
                  <select className={`input sm:w-1/2 ${mapping[h] && used[mapping[h]!] > 1 ? "border-rose-400" : ""}`}
                    value={mapping[h] || ""} onChange={(e) => setMapping({ ...mapping, [h]: e.target.value || null })} aria-label={`Map ${h}`}>
                    <option value="">— ignore —</option>
                    {preview.canonical_fields.map((f: string) => <option key={f} value={f}>{f}</option>)}
                  </select>
                </div>
              ))}
            </div>
            {missingRequired.length > 0 && <p className="text-sm text-rose-600 mt-2">Required: {missingRequired.join(", ")}</p>}
            {dupes.length > 0 && <p className="text-sm text-rose-600 mt-2">Mapped more than once: {dupes.join(", ")}</p>}
            <div className="flex gap-2 mt-3">
              <button className="btn-secondary" disabled={doPreview.isPending} onClick={() => doPreview.mutate({ mapping })}>
                {doPreview.isPending ? "Updating..." : "Update preview"}
              </button>
            </div>
          </Card>

          <Card title="Preview (first 20 rows, after cleaning)">
            <div className="flex flex-wrap gap-2 mb-3 text-sm">
              <Badge tone={preview.totals.with_errors ? "red" : "green"}>{preview.totals.with_errors} rows with errors (will be skipped)</Badge>
              <Badge tone="amber">{preview.totals.with_warnings} rows with warnings</Badge>
              {Object.entries(preview.totals.warning_counts).slice(0, 8).map(([w, n]: any) => <Badge key={w}>{w.replace(/_/g, " ")}: {n}</Badge>)}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr>{["Row", "ID", "Name", "DOB", "Gender", "Guardian", "Phones", "Village", "District", "State", "Education", "Status", "Issues"].map((h) => <th key={h} className="th">{h}</th>)}</tr>
                </thead>
                <tbody>
                  {preview.preview.map((r: any) => (
                    <tr key={r.row} className={r.errors.length ? "bg-rose-50" : r.warnings.length ? "bg-amber-50/50" : ""}>
                      <td className="td">{r.row}</td>
                      <td className="td font-mono">{r.normalized.portal_record_id}</td>
                      <td className="td">{r.normalized.full_name}</td>
                      <td className="td">{r.normalized.dob ? `${r.normalized.dob}${r.normalized.dob_precision !== "exact" ? ` (${r.normalized.dob_precision})` : ""}` : "-"}</td>
                      <td className="td">{r.normalized.gender || "-"}</td>
                      <td className="td">{r.normalized.guardian || "-"}</td>
                      <td className="td font-mono">{r.normalized.phones.join(", ") || "-"}</td>
                      <td className="td">{r.normalized.village || "-"}</td>
                      <td className="td">{r.normalized.district || "-"}</td>
                      <td className="td">{r.normalized.state || "-"}</td>
                      <td className="td">{r.normalized.education || "-"}</td>
                      <td className="td">{r.normalized.status || "-"}</td>
                      <td className="td">
                        {[...r.errors.map((e: string) => <Badge key={e} tone="red">{e.replace(/_/g, " ")}</Badge>), ...r.warnings.map((w: string) => <Badge key={w} tone="amber">{w.replace(/_/g, " ")}</Badge>)]}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="3. Import">
            <div className="flex flex-wrap gap-3 items-end">
              <div>
                <label className="label">Save this mapping as (optional)</label>
                <input className="input w-full md:w-64" placeholder={`e.g. ${portal} export`} value={saveName} onChange={(e) => setSaveName(e.target.value)} />
              </div>
              <button className="btn-primary" disabled={missingRequired.length > 0 || dupes.length > 0 || commit.isPending} onClick={() => commit.mutate()}>
                Import {preview.totals.rows - preview.totals.with_errors} rows
              </button>
            </div>
            <div className="mt-3"><ErrorBox error={commit.error} /></div>
          </Card>
        </>
      )}

      {step === 3 && jobId && (
        <Card title="Import progress" actions={<button className="btn-secondary" onClick={reset}>Import another file</button>}>
          <JobProgress jobId={jobId} />
        </Card>
      )}
    </div>
  );
}

function Steps({ step, labels }: { step: number; labels: string[] }) {
  return (
    <ol className="flex flex-wrap gap-2 text-sm">
      {labels.map((l, i) => (
        <li key={l} className={`flex items-center gap-2 ${i + 1 <= step ? "text-indigo-700" : "text-slate-400"}`}>
          <span className={`h-6 w-6 rounded-full flex items-center justify-center text-xs ${i + 1 < step ? "bg-indigo-600 text-white" : i + 1 === step ? "border-2 border-indigo-600" : "border border-slate-300"}`}>{i + 1}</span>
          {l}{i < labels.length - 1 && <span className="text-slate-300 mx-1">›</span>}
        </li>
      ))}
    </ol>
  );
}

export function JobProgress({ jobId }: { jobId: number }) {
  const qc = useQueryClient();
  const job = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api<any>(`/api/ingestion-jobs/${jobId}`),
    refetchInterval: (q) => (q.state.data && ["done", "failed"].includes(q.state.data.status) ? false : 1000),
  });
  useEffect(() => {
    if (job.data?.status === "done") {
      qc.invalidateQueries({ queryKey: ["beneficiaries"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      qc.invalidateQueries({ queryKey: ["review"] });
    }
  }, [job.data?.status, qc]);
  if (!job.data) return <Spinner />;
  const s = job.data.stats || {};
  const total = s.rows_total || s.rows_read || 0;
  const matchDone = s.match_scored ?? 0;
  const matchTotal = Math.max(1, (s.normalized ?? total) - (s.duplicates_skipped ?? 0));
  const pct = s.phase === "done" ? 100 : s.phase === "matching" ? 50 + Math.min(49, Math.round((50 * matchDone) / matchTotal)) : s.phase === "normalizing" ? 25 : 5;
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3 text-sm">
        <StatusBadge status={job.data.status} />
        <span className="text-slate-600">{job.data.filename}</span>
        <span className="text-slate-400">phase: {s.phase || "queued"}</span>
      </div>
      <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
        <div className={`h-full transition-all ${job.data.status === "failed" ? "bg-rose-500" : "bg-indigo-600"}`} style={{ width: `${pct}%` }} />
      </div>
      {job.data.status === "failed" && <ErrorBox error={new Error(s.error || "Import failed")} />}
      {job.data.status === "done" && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-6 gap-2 text-center">
            <Mini label="Rows read" value={total} />
            <Mini label="Errors" value={s.errors ?? job.data.error_count} tone="text-rose-600" />
            <Mini label="Already imported" value={s.duplicates_skipped ?? 0} />
            <Mini label="Linked automatically" value={s.auto_linked ?? 0} tone="text-emerald-600" />
            <Mini label="Sent to review" value={s.review ?? 0} tone="text-amber-600" />
            <Mini label="New beneficiaries" value={s.new_master ?? 0} tone="text-indigo-600" />
          </div>
          <div className="flex flex-wrap gap-2">
            {job.data.error_count > 0 && <button className="btn-secondary" onClick={() => download(`/api/ingestion-jobs/${jobId}/errors.csv`, `import-${jobId}-errors.csv`)}>Download error rows (CSV)</button>}
            {(s.review ?? 0) > 0 && <Link className="btn-secondary" to="/review">Open review queue</Link>}
            <Link className="btn-secondary" to="/beneficiaries">View beneficiaries</Link>
          </div>
        </>
      )}
    </div>
  );
}

function Mini({ label, value, tone = "text-slate-900" }: { label: string; value: number; tone?: string }) {
  return (
    <div className="rounded-md bg-slate-50 py-2">
      <div className={`text-xl font-semibold ${tone}`}>{(value ?? 0).toLocaleString()}</div>
      <div className="text-xs text-slate-500">{label}</div>
    </div>
  );
}

// ------------------------------------------------------------------ manual

const MANUAL_BASE = [
  { name: "full_name", label: "Full name", required: true },
  { name: "dob", label: "Date of birth (DD/MM/YYYY)" },
  { name: "age", label: "Age (if DOB unknown)" },
  { name: "gender", label: "Gender", options: ["", "F", "M", "Other"] },
  { name: "guardian_name", label: "Father / guardian name" },
  { name: "phone", label: "Mobile" },
  { name: "guardian_phone", label: "Guardian mobile" },
  { name: "email", label: "Email" },
  { name: "village", label: "Village / town" },
  { name: "district", label: "District" },
  { name: "state", label: "State" },
  { name: "education", label: "Education" },
  { name: "aadhaar", label: "Aadhaar (hashed, only last 4 kept)" },
  { name: "start_date", label: "Start date" },
  { name: "status", label: "Status", options: ["", "Active", "Completed", "Dropped out"] },
];

function ManualEntry({ portals }: { portals: Portal[] }) {
  const [portal, setPortal] = useState(portals[0]?.code || "");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [result, setResult] = useState<any>(null);
  const dFields = useDebounced(fields, 500);
  const p = portals.find((x) => x.code === portal);
  const baseNames = new Set(MANUAL_BASE.map((f) => f.name));
  const extra = (p?.field_schema?.fields || []).filter((f) => !baseNames.has(f.name) && f.name !== "portal_record_id");

  const check = useQuery({
    queryKey: ["manual-check", portal, dFields],
    enabled: !!(dFields.full_name && dFields.full_name.length >= 3) || !!dFields.phone,
    queryFn: () => api<any>("/api/ingest/manual/check", { body: { portal_code: portal, fields: dFields } }),
  });
  const save = useMutation({
    mutationFn: () => api<any>("/api/ingest/manual", { body: { portal_code: portal, fields } }),
    onSuccess: (r) => { setResult(r); setFields({}); },
  });
  const set = (k: string, v: string) => setFields((f) => ({ ...f, [k]: v }));

  return (
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
      <Card title="New record" className="xl:col-span-2">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <label className="label">Portal / program</label>
            <select className="input" value={portal} onChange={(e) => setPortal(e.target.value)}>
              {portals.map((x) => <option key={x.code} value={x.code}>{x.name}</option>)}
            </select>
          </div>
          <div>
            <label className="label">Portal record ID (optional)</label>
            <input className="input" value={fields.portal_record_id || ""} onChange={(e) => set("portal_record_id", e.target.value)} placeholder="auto-generated if blank" />
          </div>
          {[...MANUAL_BASE, ...extra.map((f) => ({ name: f.name, label: f.label }))].map((f: any) => (
            <div key={f.name}>
              <label className="label" htmlFor={`m-${f.name}`}>{f.label}{f.required && " *"}</label>
              {f.options ? (
                <select id={`m-${f.name}`} className="input" value={fields[f.name] || ""} onChange={(e) => set(f.name, e.target.value)}>
                  {f.options.map((o: string) => <option key={o} value={o}>{o || "—"}</option>)}
                </select>
              ) : (
                <input id={`m-${f.name}`} className="input" value={fields[f.name] || ""} onChange={(e) => set(f.name, e.target.value)} autoComplete="off" />
              )}
            </div>
          ))}
        </div>
        {check.data?.warnings?.length > 0 && (
          <div className="flex flex-wrap gap-1 mt-3">{check.data.warnings.map((w: string) => <Badge key={w} tone="amber">{w.replace(/_/g, " ")}</Badge>)}</div>
        )}
        <div className="flex flex-wrap gap-2 mt-4">
          <button className="btn-primary" disabled={!fields.full_name || save.isPending} onClick={() => save.mutate()}>Save record</button>
          <button className="btn-secondary" onClick={() => setFields({})}>Clear</button>
        </div>
        <div className="mt-3"><ErrorBox error={save.error} /></div>
        {result && (
          <div className="mt-3 rounded-md bg-emerald-50 border border-emerald-200 px-3 py-2 text-sm text-emerald-800">
            Saved ({result.match_status?.replace(/_/g, " ")}).{" "}
            {result.beneficiary_id && <Link className="underline" to={`/beneficiaries/${result.beneficiary_id}`}>Open beneficiary</Link>}
          </div>
        )}
      </Card>
      <Card title="Possible existing person">
        {check.isFetching && <Spinner label="Checking..." />}
        {!check.data || check.data.matches.length === 0 ? (
          <Empty>{fields.full_name ? "No likely matches." : "Start typing a name or phone; likely matches appear here."}</Empty>
        ) : (
          <ul className="space-y-2">
            {check.data.matches.map((m: any) => (
              <li key={m.beneficiary_id} className="rounded-md border border-slate-200 p-2">
                <div className="flex justify-between">
                  <Link className="text-sm font-medium text-indigo-700 hover:underline" to={`/beneficiaries/${m.beneficiary_id}`}>{m.full_name}</Link>
                  <Badge tone={m.decision === "auto" ? "green" : m.decision === "review" ? "amber" : "gray"}>{m.score.toFixed(1)}</Badge>
                </div>
                <div className="text-xs text-slate-500">{m.nirmaan_id} · {m.dob || "-"} · {m.district || "-"}{m.state ? `, ${m.state}` : ""}</div>
                <div className="text-xs text-slate-500 mt-1">{m.evidence.filter((e: any) => e.weight > 0).map((e: any) => e.signal.replace(/_/g, " ")).join(", ")}</div>
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-slate-400 mt-3">Saving always runs the matcher: strong matches link automatically, likely ones go to the review queue.</p>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ history

function JobHistory() {
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const q = useQuery({ queryKey: ["jobs", page], queryFn: () => api<any>("/api/ingestion-jobs", { query: { page, page_size: 20 } }), refetchInterval: 5000 });
  return (
    <Card title="Import history">
      <ErrorBox error={q.error} />
      {q.isLoading ? <Spinner /> : q.data.items.length === 0 ? <Empty>No imports yet.</Empty> : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr>{["#", "When", "Mode", "Portal", "File", "Status", "Rows", "Linked", "Review", "New", "Errors"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
            <tbody>
              {q.data.items.map((j: any) => (
                <Fragment key={j.id}>
                  <tr className="hover:bg-slate-50 cursor-pointer" onClick={() => setOpen(open === j.id ? null : j.id)}>
                    <td className="td">{j.id}</td>
                    <td className="td text-xs">{fmtDateTime(j.created_at)}</td>
                    <td className="td">{j.mode}</td>
                    <td className="td">{j.portal}</td>
                    <td className="td text-xs truncate max-w-48">{j.filename || "-"}</td>
                    <td className="td"><StatusBadge status={j.status} /></td>
                    <td className="td">{j.stats?.rows_read ?? j.stats?.rows_total ?? "-"}</td>
                    <td className="td">{j.stats?.auto_linked ?? "-"}</td>
                    <td className="td">{j.stats?.review ?? "-"}</td>
                    <td className="td">{j.stats?.new_master ?? "-"}</td>
                    <td className="td">{j.error_count > 0 ? <button className="text-indigo-600 hover:underline" onClick={(e) => { e.stopPropagation(); download(`/api/ingestion-jobs/${j.id}/errors.csv`, `import-${j.id}-errors.csv`); }}>{j.error_count} ↓</button> : 0}</td>
                  </tr>
                  {open === j.id && <tr><td className="td" colSpan={11}><JobProgress jobId={j.id} /></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {q.data && <Pagination page={page} pageSize={20} total={q.data.total} onPage={setPage} />}
    </Card>
  );
}

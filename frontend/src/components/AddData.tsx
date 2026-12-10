/** "Add person" form and "Bulk upload" launcher, available from the Beneficiaries page and the dashboard. */
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { normalizeRole, useOptionalAuth } from "../lib/auth";
import { Badge, ErrorBox, Modal, Spinner, useDebounced } from "./ui";

type Portal = { id: number; code: string; name: string; field_schema: { fields: { name: string; label: string }[] } };

// Where a record comes from. "DIRECT" is for people who are not (yet) in any program portal.
export const SOURCES = [
  { portal: "DIRECT", label: "Not in a program yet", hint: "Just record the person; no enrollment is created" },
  { portal: "SCHOOL", label: "School Adoption", hint: "School portal" },
  { portal: "SKILLS", label: "Skill Development", hint: "Skills portal" },
  { portal: "HIRING", label: "Impact Hiring", hint: "Hiring portal" },
];

const PERSON_FIELDS: { name: string; label: string; placeholder?: string; options?: string[]; wide?: boolean }[] = [
  { name: "full_name", label: "Full name *", wide: true },
  { name: "gender", label: "Gender", options: ["", "Female", "Male", "Other"] },
  { name: "dob", label: "Date of birth", placeholder: "DD/MM/YYYY" },
  { name: "phone", label: "Mobile", placeholder: "10 digits" },
  { name: "email", label: "Email" },
  { name: "guardian_name", label: "Father / guardian name" },
  { name: "guardian_phone", label: "Guardian mobile" },
  { name: "village", label: "Village / town" },
  { name: "district", label: "District" },
  { name: "state", label: "State" },
  { name: "education", label: "Education", placeholder: "e.g. Class 10, ITI, BA" },
  { name: "portal_record_id", label: "Reference ID", placeholder: "optional" },
];
const ENROLL_FIELDS = [
  { name: "start_date", label: "Start date", placeholder: "DD/MM/YYYY" },
  { name: "status", label: "Status", options: ["Active", "Completed", "Dropped out", "On hold"] },
];

function useRole() {
  const { user } = useOptionalAuth();
  return { user, role: normalizeRole(user?.role) };
}

// ------------------------------------------------------------------ add one person

export function AddPersonButton({ className = "btn-primary" }: { className?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className={className} onClick={() => setOpen(true)}>+ Add person</button>
      {open && <AddPersonModal onClose={() => setOpen(false)} />}
    </>
  );
}

function AddPersonModal({ onClose }: { onClose: () => void }) {
  const { user, role } = useRole();
  const qc = useQueryClient();
  const projects = user?.assigned_projects || [];
  const needsProject = role === "field_operator";
  const [source, setSource] = useState("DIRECT");
  const [projectId, setProjectId] = useState<string>(needsProject && projects[0] ? String(projects[0].id) : "");
  const [fields, setFields] = useState<Record<string, string>>({ status: "Active" });
  const [result, setResult] = useState<any>(null);
  const set = (k: string, v: string) => setFields((f) => ({ ...f, [k]: v }));
  const payload = () => {
    const f = Object.fromEntries(Object.entries(fields).filter(([k, v]) => v && (source !== "DIRECT" || !["start_date", "status"].includes(k))));
    return { portal_code: source, fields: f, ...(projectId ? { project_id: Number(projectId) } : {}) };
  };
  const dFields = useDebounced(fields, 450);
  const check = useQuery({
    queryKey: ["add-person-check", source, dFields],
    enabled: (dFields.full_name || "").trim().length >= 3 || (dFields.phone || "").length >= 10,
    queryFn: () => api<any>("/api/ingest/manual/check", { body: { portal_code: source, fields: dFields } }),
  });
  const save = useMutation({
    mutationFn: () => api<any>("/api/ingest/manual", { body: payload() }),
    onSuccess: (r) => {
      setResult(r);
      qc.invalidateQueries({ queryKey: ["beneficiaries"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });
  const matches = check.data?.matches || [];

  if (result) {
    const label: Record<string, string> = {
      new_master: "Added as a new person.",
      auto_linked: "This person already existed, so the details were linked to their profile.",
      linked_existing: "This person already existed, so the details were linked to their profile.",
      pending_review: "Saved. It looks like someone already in the system, so it was sent for review.",
    };
    return (
      <Modal open onClose={onClose} title="Person saved">
        <p className="text-sm text-slate-700">{label[result.match_status] || "Saved."}</p>
        <div className="flex flex-wrap gap-2 mt-4">
          {result.beneficiary_id && <Link className="btn-primary" to={`/beneficiaries/${result.beneficiary_id}`} onClick={onClose}>Open profile</Link>}
          {result.match_status === "pending_review" && role !== "field_operator" && <Link className="btn-secondary" to="/review" onClick={onClose}>Review queue</Link>}
          <button className="btn-secondary" onClick={() => { setResult(null); setFields({ status: "Active" }); save.reset(); }}>Add another</button>
        </div>
      </Modal>
    );
  }

  return (
    <Modal open onClose={onClose} title="Add a person" wide>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 space-y-4">
          <div>
            <div className="label">Program</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {SOURCES.map((s) => (
                <button key={s.portal} type="button" onClick={() => setSource(s.portal)}
                  className={`text-left rounded-lg border px-3 py-2 ${source === s.portal ? "border-indigo-500 bg-indigo-50" : "border-slate-200 hover:border-slate-300"}`}>
                  <div className="text-sm font-medium text-slate-800">{s.label}</div>
                  <div className="text-xs text-slate-500">{s.hint}</div>
                </button>
              ))}
            </div>
          </div>
          {(needsProject || projects.length > 0) && (
            <div>
              <label className="label" htmlFor="ap-project">Project{needsProject ? " *" : " (optional)"}</label>
              <select id="ap-project" className="input" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                {!needsProject && <option value="">None</option>}
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {[...PERSON_FIELDS, ...(source === "DIRECT" ? [] : ENROLL_FIELDS)].map((f: any) => (
              <div key={f.name} className={f.wide ? "sm:col-span-2" : ""}>
                <label className="label" htmlFor={`ap-${f.name}`}>{f.label}</label>
                {f.options ? (
                  <select id={`ap-${f.name}`} className="input" value={fields[f.name] || ""} onChange={(e) => set(f.name, e.target.value)}>
                    {f.options.map((o: string) => <option key={o} value={o}>{o || "-"}</option>)}
                  </select>
                ) : (
                  <input id={`ap-${f.name}`} className="input" value={fields[f.name] || ""} placeholder={f.placeholder}
                    onChange={(e) => set(f.name, e.target.value)} autoComplete="off" />
                )}
              </div>
            ))}
          </div>
          <p className="text-xs text-slate-500">Only the name is required. Fill in whatever you know; more details give better duplicate detection.</p>
          <ErrorBox error={save.error} />
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" disabled={!fields.full_name?.trim() || (needsProject && !projectId) || save.isPending} onClick={() => save.mutate()}>
              {save.isPending ? "Saving..." : "Save person"}
            </button>
            <button className="btn-secondary" onClick={onClose}>Cancel</button>
          </div>
        </div>
        <aside className="rounded-xl bg-slate-50 p-4 h-fit">
          <div className="text-sm font-medium text-slate-800 mb-2">Already in the system?</div>
          {check.isFetching && <Spinner label="Checking..." />}
          {!check.isFetching && matches.length === 0 && (
            <p className="text-xs text-slate-500">{fields.full_name ? "No likely matches so far." : "As you type a name or phone, people who look the same appear here."}</p>
          )}
          <ul className="space-y-2">
            {matches.slice(0, 4).map((m: any) => (
              <li key={m.beneficiary_id} className="rounded-lg bg-white border border-slate-200 p-2">
                <div className="flex justify-between gap-2">
                  <Link className="text-sm font-medium text-indigo-700 hover:underline truncate" to={`/beneficiaries/${m.beneficiary_id}`} onClick={onClose}>{m.full_name}</Link>
                  <Badge tone={m.decision === "auto" ? "green" : m.decision === "review" ? "amber" : "gray"}>
                    {m.decision === "auto" ? "same person" : m.decision === "review" ? "maybe" : "weak"}
                  </Badge>
                </div>
                <div className="text-xs text-slate-500">{m.dob || "-"} · {m.district || "-"}{m.state ? `, ${m.state}` : ""}</div>
              </li>
            ))}
          </ul>
          {matches.length > 0 && <p className="text-xs text-slate-500 mt-3">Saving still works: a clear match is linked to the existing profile, a possible one goes to review.</p>}
        </aside>
      </div>
    </Modal>
  );
}

// ------------------------------------------------------------------ bulk upload

export function BulkUploadButton({ className = "btn-secondary" }: { className?: string }) {
  const { role } = useRole();
  const [open, setOpen] = useState(false);
  if (role === "field_operator") return null; // spreadsheet import is for Admins and Project Managers
  return (
    <>
      <button className={className} onClick={() => setOpen(true)}>Bulk upload</button>
      {open && <BulkUploadModal onClose={() => setOpen(false)} />}
    </>
  );
}

function BulkUploadModal({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const portals = useQuery({ queryKey: ["portals"], queryFn: () => api<Portal[]>("/api/portals") });
  const [source, setSource] = useState("SCHOOL");
  const [file, setFile] = useState<File | null>(null);
  const portal = portals.data?.find((p) => p.code === source);

  const template = () => {
    const cols = (portal?.field_schema?.fields || []).map((f) => (/[",]/.test(f.label) ? `"${f.label.replace(/"/g, '""')}"` : f.label));
    const url = URL.createObjectURL(new Blob([cols.join(",") + "\n"], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${source.toLowerCase()}_template.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Modal open onClose={onClose} title="Bulk upload">
      <div className="space-y-4">
        <div>
          <div className="label">Program</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {SOURCES.map((s) => (
              <button key={s.portal} type="button" onClick={() => setSource(s.portal)}
                className={`text-left rounded-lg border px-3 py-2 ${source === s.portal ? "border-indigo-500 bg-indigo-50" : "border-slate-200 hover:border-slate-300"}`}>
                <div className="text-sm font-medium text-slate-800">{s.label}</div>
                <div className="text-xs text-slate-500">{s.hint}</div>
              </button>
            ))}
          </div>
        </div>
        <label className="block rounded-xl border-2 border-dashed border-slate-200 px-4 py-6 text-center cursor-pointer hover:border-indigo-300">
          <input type="file" accept=".csv,.xlsx,.xls" className="sr-only" aria-label="Spreadsheet file" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          <div className="text-sm font-medium text-slate-700">{file ? file.name : "Choose a CSV or Excel file"}</div>
          <div className="text-xs text-slate-500 mt-1">Any column names: you match them to fields on the next screen</div>
        </label>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button type="button" className="text-sm text-indigo-600 hover:underline disabled:opacity-50" disabled={!portal} onClick={template}>
            Download a blank template
          </button>
          <div className="flex gap-2">
            <button className="btn-secondary" onClick={onClose}>Cancel</button>
            <button className="btn-primary" disabled={!file}
              onClick={() => { onClose(); nav(`/ingest?tab=spreadsheet&portal=${source}`, { state: { file } }); }}>
              Continue
            </button>
          </div>
        </div>
        <p className="text-xs text-slate-500">Each row goes through duplicate detection: matches are linked to existing people, unclear ones go to the review queue.</p>
      </div>
    </Modal>
  );
}

import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Badge, Card, Empty, ErrorBox, Modal, Pagination, ProgramChip, Spinner, StatusBadge, useDebounced } from "../components/ui";

const STATUSES = ["open", "contacted", "enrolled", "declined", "dismissed"];
const NEXT: Record<string, string[]> = {
  open: ["contacted", "declined", "dismissed"], contacted: ["enrolled", "declined", "open"],
  declined: ["open"], dismissed: ["open"], enrolled: [],
};

export default function Suggestions() {
  const qc = useQueryClient();
  const [status, setStatus] = useState("open");
  const [program, setProgram] = useState("");
  const [district, setDistrict] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [compose, setCompose] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const list = useQuery({
    queryKey: ["suggestions", status, program, district, stateFilter, dq, page],
    queryFn: () => api<any>("/api/suggestions", { query: { status, program, district, state: stateFilter, q: dq, page, page_size: 25 } }),
    placeholderData: keepPreviousData,
  });
  const districts = useQuery({ queryKey: ["districts"], queryFn: () => api<any>("/api/beneficiaries", { query: { page_size: 1 } }) });
  const refresh = useMutation({
    mutationFn: () => api<any>("/api/suggestions/refresh", { method: "POST" }),
    onSuccess: (r) => { setMsg(`Refreshed: ${r.created} new, ${r.updated} updated, ${r.closed_enrolled} closed (enrolled), ${r.dismissed_not_eligible} no longer eligible.`); qc.invalidateQueries({ queryKey: ["suggestions"] }); },
  });
  const patch = useMutation({
    mutationFn: ({ id, s }: { id: number; s: string }) => api<any>(`/api/suggestions/${id}`, { method: "PATCH", body: { status: s } }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["suggestions"] });
      if (r.prompt_create_enrollment) setMsg(`Marked enrolled. Create the ${r.program_code} enrollment from the beneficiary profile (#${r.beneficiary_id}).`);
    },
  });

  const items = list.data?.items || [];
  const toggle = (id: number) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const allOnPage = items.length > 0 && items.every((i: any) => selected.has(i.id));
  const filter = { status, program: program || undefined, district: district || undefined, state: stateFilter || undefined, q: dq || undefined };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="h1">Next-stage suggestions</h1>
        <div className="flex flex-wrap gap-2">
          <button className="btn-secondary" disabled={refresh.isPending} onClick={() => refresh.mutate()}>{refresh.isPending ? "Refreshing..." : "Re-run eligibility"}</button>
          <button className="btn-primary" disabled={!list.data?.total} onClick={() => setCompose(true)}>
            Message {selected.size ? `${selected.size} selected` : `all ${list.data?.total ?? 0} filtered`}
          </button>
        </div>
      </div>
      {msg && <div className="rounded-md bg-emerald-50 border border-emerald-200 px-3 py-2 text-sm text-emerald-800">{msg}</div>}
      <Card>
        <div className="flex flex-wrap gap-2 mb-3 items-center">
          <div className="flex flex-wrap gap-1">
            {STATUSES.map((s) => (
              <button key={s} className={status === s ? "btn-primary" : "btn-secondary"} onClick={() => { setStatus(s); setPage(1); setSelected(new Set()); }}>
                {s} <span className="opacity-70">({list.data?.counts?.[s] ?? 0})</span>
              </button>
            ))}
          </div>
          <select className="input w-full md:w-44" value={program} onChange={(e) => { setProgram(e.target.value); setPage(1); }} aria-label="Target program">
            <option value="">Any target program</option><option value="SD">Skill Development</option><option value="IH">Impact Hiring</option>
          </select>
          <select className="input w-full md:w-44" value={district} onChange={(e) => { setDistrict(e.target.value); setPage(1); }} aria-label="District">
            <option value="">All districts</option>
            {districts.data?.districts?.map((d: string) => <option key={d}>{d}</option>)}
          </select>
          <select className="input w-full md:w-40" value={stateFilter} onChange={(e) => { setStateFilter(e.target.value); setPage(1); }} aria-label="State">
            <option value="">All states</option>
            {(districts.data?.states || []).map((s: string) => <option key={s}>{s}</option>)}
          </select>
          <input className="input w-full md:w-56" placeholder="Search name" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        </div>
        <ErrorBox error={list.error || patch.error} />
        {list.isLoading ? <Spinner /> : items.length === 0 ? <Empty>No suggestions.</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <th className="th w-8"><input type="checkbox" checked={allOnPage} onChange={() => setSelected((s) => { const n = new Set(s); items.forEach((i: any) => (allOnPage ? n.delete(i.id) : n.add(i.id))); return n; })} aria-label="Select page" /></th>
                  <th className="th">Beneficiary</th><th className="th">Suggested</th><th className="th">Why</th><th className="th">Contact</th><th className="th">Status</th><th className="th"></th>
                </tr>
              </thead>
              <tbody className={list.isFetching ? "opacity-60" : ""}>
                {items.map((s: any) => (
                  <tr key={s.id} className="align-top">
                    <td className="td"><input type="checkbox" checked={selected.has(s.id)} onChange={() => toggle(s.id)} aria-label={`Select ${s.beneficiary.full_name}`} /></td>
                    <td className="td">
                      <Link className="text-indigo-700 hover:underline font-medium" to={`/beneficiaries/${s.beneficiary.id}`}>{s.beneficiary.full_name}</Link>
                      <div className="text-xs text-slate-500">{s.beneficiary.nirmaan_id} · {s.beneficiary.district || "-"}{s.beneficiary.state ? `, ${s.beneficiary.state}` : ""}</div>
                    </td>
                    <td className="td"><ProgramChip code={s.to_program} /> <span className="text-xs text-slate-500">rule v{s.rule_version}</span></td>
                    <td className="td"><ul className="text-xs text-slate-600 list-disc ml-4">{s.reasons.map((r: string, i: number) => <li key={i}>{r}</li>)}</ul></td>
                    <td className="td text-xs">
                      <span className="font-mono">{s.beneficiary.phone || "-"}</span>
                      {!s.beneficiary.consent_contact && <div><Badge tone="red">no contact consent</Badge></div>}
                    </td>
                    <td className="td"><StatusBadge status={s.status} /></td>
                    <td className="td">
                      <div className="flex flex-wrap gap-1">
                        {NEXT[s.status].map((n) => (
                          <button key={n} className="text-xs text-indigo-600 hover:underline" onClick={() => patch.mutate({ id: s.id, s: n })}>{n === "open" ? "reopen" : n}</button>
                        ))}
                        {s.status === "contacted" && <span />}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.data && <Pagination page={page} pageSize={25} total={list.data.total} onPage={setPage} />}
      </Card>
      <ComposeCampaign open={compose} onClose={() => setCompose(false)}
        selection={selected.size ? { suggestion_ids: [...selected], filter: { status: null } } : { filter }}
        onSent={() => { setSelected(new Set()); qc.invalidateQueries({ queryKey: ["suggestions"] }); }} />
    </div>
  );
}

export function ComposeCampaign({ open, onClose, selection, onSent }: { open: boolean; onClose: () => void; selection: any; onSent: () => void }) {
  const nav = useNavigate();
  const [template, setTemplate] = useState("eligible_next_stage");
  const [channel, setChannel] = useState("sms");
  const [language, setLanguage] = useState("");
  const [name, setName] = useState("");
  const templates = useQuery({ queryKey: ["templates"], queryFn: () => api<any[]>("/api/templates"), enabled: open });
  const codes = [...new Set((templates.data || []).map((t) => t.code))];
  const body = { template_code: template, channel, language: language || null, name: name || undefined, ...selection };
  const preview = useQuery({
    queryKey: ["campaign-preview", JSON.stringify(body)], enabled: open,
    queryFn: () => api<any>("/api/campaigns/preview", { body }),
  });
  const send = useMutation({
    mutationFn: () => api<any>("/api/campaigns", { body }),
    onSuccess: (r) => { onSent(); onClose(); nav(`/campaigns?id=${r.campaign_id}`); },
  });
  const p = preview.data;
  return (
    <Modal open={open} onClose={onClose} title="Send a message" wide>
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
        <div><label className="label">Template</label>
          <select className="input" value={template} onChange={(e) => setTemplate(e.target.value)}>{codes.map((c) => <option key={c}>{c}</option>)}</select></div>
        <div><label className="label">Channel</label>
          <select className="input" value={channel} onChange={(e) => setChannel(e.target.value)}><option value="sms">SMS</option><option value="whatsapp">WhatsApp</option><option value="email">Email</option></select></div>
        <div><label className="label">Language</label>
          <select className="input" value={language} onChange={(e) => setLanguage(e.target.value)}><option value="">Each person's preference</option><option value="en">English</option><option value="hi">Hindi</option><option value="kn">Kannada</option></select></div>
        <div><label className="label">Campaign name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="optional" /></div>
      </div>
      <div className="mt-4">
        <ErrorBox error={preview.error} />
        {preview.isLoading ? <Spinner label="Building preview..." /> : p && (
          <>
            <div className="flex flex-wrap gap-2 text-sm">
              <Badge tone="green">{p.will_send} will be sent</Badge>
              <Badge tone="amber">{p.skipped.skipped_no_consent} no consent</Badge>
              <Badge tone="amber">{p.skipped.skipped_no_contact} no contact</Badge>
              <Badge tone="amber">{p.skipped.skipped_opted_out} opted out</Badge>
              <Badge>{p.skipped.skipped_duplicate} already sent in last 14 days</Badge>
              {p.dry_run && <Badge tone="blue">DRY RUN: nothing leaves the system</Badge>}
            </div>
            <h3 className="text-sm font-semibold mt-4 mb-2">Preview</h3>
            {p.samples.length === 0 ? <Empty>No sendable messages.</Empty> : (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                {p.samples.map((s: any) => (
                  <div key={s.beneficiary_id} className="rounded-md border border-slate-200 p-3 text-sm">
                    <div className="text-xs text-slate-500 mb-1">To {s.recipient_type} of {s.name} · {s.recipient} · {s.language}</div>
                    {s.subject && channel === "email" && <div className="font-medium">{s.subject}</div>}
                    <div className="whitespace-pre-wrap">{s.body}</div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
      <ErrorBox error={send.error} />
      <div className="flex flex-wrap gap-2 mt-4 justify-end">
        <button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn-primary" disabled={!p?.will_send || send.isPending} onClick={() => send.mutate()}>
          {send.isPending ? "Queuing..." : `Confirm and send ${p?.will_send ?? 0}`}
        </button>
      </div>
    </Modal>
  );
}

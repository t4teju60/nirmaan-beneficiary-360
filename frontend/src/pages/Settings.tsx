import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Badge, Card, Empty, ErrorBox, ProgramChip, Spinner } from "../components/ui";

const TABS = [
  ["programs", "Programs & portals"], ["rules", "Eligibility rules"], ["matching", "Matching"],
  ["templates", "Message templates"], ["mappings", "Column mappings"],
];

export default function Settings() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || "programs";
  return (
    <div className="space-y-4">
      <h1 className="h1">Settings</h1>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto whitespace-nowrap">
        {TABS.map(([k, l]) => (
          <button key={k} onClick={() => setSp({ tab: k })}
            className={`px-3 py-2 text-sm -mb-px border-b-2 ${tab === k ? "border-indigo-600 text-indigo-700 font-medium" : "border-transparent text-slate-500 hover:text-slate-700"}`}>{l}</button>
        ))}
      </div>
      {tab === "programs" && <Programs />}
      {tab === "rules" && <Rules />}
      {tab === "matching" && <Matching />}
      {tab === "templates" && <Templates />}
      {tab === "mappings" && <Mappings />}
    </div>
  );
}

function Saved({ show }: { show: boolean }) {
  return show ? <span className="text-sm text-emerald-700">Saved</span> : null;
}

// ------------------------------------------------------------------ programs & portals
function Programs() {
  const q = useQuery({ queryKey: ["settings-programs"], queryFn: () => api<any>("/api/settings/programs") });
  const [key, setKey] = useState<any>(null);
  const rotate = useMutation({ mutationFn: (code: string) => api<any>(`/api/settings/portals/${code}/rotate-key`, { method: "POST" }), onSuccess: setKey });
  if (q.isLoading) return <Spinner />;
  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
      <Card title="Programs (stages of the journey)">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr><th className="th">Stage</th><th className="th">Program</th><th className="th">Portal</th></tr></thead>
            <tbody>{q.data.programs.map((p: any) => (
              <tr key={p.id}><td className="td">{p.stage_order}</td><td className="td"><ProgramChip code={p.code} /> {p.name}<div className="text-xs text-slate-500">{p.description}</div></td><td className="td">{p.portal}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </Card>
      <Card title="Portals">
        {key && (
          <div className="rounded-md bg-amber-50 border border-amber-200 p-2 text-sm mb-3">
            New API key for <b>{key.portal}</b> (shown once): <code className="font-mono break-all">{key.api_key}</code>
          </div>
        )}
        <ErrorBox error={rotate.error} />
        {q.data.portals.map((p: any) => (
          <div key={p.id} className="border-b border-slate-100 py-2 last:border-0">
            <div className="flex flex-wrap justify-between items-center gap-2">
              <div><b>{p.name}</b> <Badge>{p.code}</Badge> <span className="text-xs text-slate-500">IDs: {p.id_prefix}…</span></div>
              <button className="btn-secondary" onClick={() => rotate.mutate(p.code)}>{p.has_api_key ? "Rotate API key" : "Create API key"}</button>
            </div>
            <div className="text-xs text-slate-500 mt-1">Fields: {(p.field_schema?.fields || []).map((f: any) => f.label).join(", ")}</div>
          </div>
        ))}
        <p className="text-xs text-slate-400 mt-2">Portals push records to <code>POST /api/ingest/&lt;PORTAL&gt;/records</code> with header <code>X-API-Key</code>. Keys are stored hashed.</p>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ rules
function Rules() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["rules"], queryFn: () => api<any[]>("/api/eligibility-rules") });
  const [sel, setSel] = useState<number | null>(null);
  const rule = q.data?.find((r) => r.id === sel) || q.data?.[0];
  const [text, setText] = useState("");
  const [parseErr, setParseErr] = useState<string | null>(null);
  const [nid, setNid] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (rule) { setText(JSON.stringify(rule.rule_json, null, 2)); setParseErr(null); setSaved(false); } }, [rule?.id, rule?.version]);
  const parsed = () => { try { setParseErr(null); return JSON.parse(text); } catch (e) { setParseErr((e as Error).message); return null; } };
  const save = useMutation({
    mutationFn: (body: any) => api<any>(`/api/eligibility-rules/${rule.id}`, { method: "PUT", body }),
    onSuccess: () => { setSaved(true); qc.invalidateQueries({ queryKey: ["rules"] }); },
  });
  const test = useMutation({ mutationFn: (body: any) => api<any>("/api/eligibility-rules/test", { body }) });
  const refresh = useMutation({ mutationFn: () => api<any>("/api/suggestions/refresh", { method: "POST" }) });
  if (q.isLoading) return <Spinner />;
  return (
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
      <Card title="Rules">
        <ul className="space-y-1">
          {q.data?.map((r) => (
            <li key={r.id}>
              <button className={`w-full text-left px-2 py-2 rounded text-sm ${rule?.id === r.id ? "bg-indigo-50" : "hover:bg-slate-50"}`} onClick={() => setSel(r.id)}>
                <div className="font-medium">{r.name}</div>
                <div className="text-xs text-slate-500">{r.from_program || "any"} → {r.to_program} · v{r.version} {!r.active && <Badge tone="gray">inactive</Badge>}</div>
              </button>
            </li>
          ))}
        </ul>
        <p className="text-xs text-slate-400 mt-3">
          Grammar: <code>all</code> / <code>any</code> / <code>not</code> of leaves <code>{"{field, op, value}"}</code>. Ops: == != &gt; &gt;= &lt; &lt;= in not_in between has not exists not_exists.
          Fields: age, education_ordinal, district, state, gender, has_enrollment_in, certified, months_since_exit, current_enrollment.status, current_enrollment.program_data.*, enrollment.&lt;CODE&gt;.status.
        </p>
      </Card>
      {rule && (
        <Card title={`${rule.name} · v${rule.version}`} className="xl:col-span-2" actions={
          <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={rule.active} onChange={(e) => save.mutate({ active: e.target.checked })} /> active</label>
        }>
          <textarea className="input font-mono text-xs h-72" value={text} onChange={(e) => { setText(e.target.value); setSaved(false); }} spellCheck={false} aria-label="Rule JSON" />
          {parseErr && <div className="text-sm text-rose-600 mt-1">Invalid JSON: {parseErr}</div>}
          <ErrorBox error={save.error} />
          <div className="flex flex-wrap gap-2 mt-3 items-center">
            <button className="btn-primary" onClick={() => { const j = parsed(); if (j) save.mutate({ rule_json: j }); }}>Save (new version)</button>
            <button className="btn-secondary" disabled={refresh.isPending} onClick={() => refresh.mutate()}>Re-run suggestions</button>
            <Saved show={saved} />
            {refresh.data && <span className="text-sm text-slate-600">{refresh.data.created} new, {refresh.data.dismissed_not_eligible} no longer eligible, {refresh.data.open} open</span>}
          </div>
          <div className="border-t border-slate-100 mt-4 pt-3">
            <div className="flex flex-wrap gap-2 items-end">
              <div className="w-full sm:w-auto"><label className="label">Test against beneficiary (Nirmaan ID)</label><input className="input w-full sm:w-56" placeholder="NOP-000123" value={nid} onChange={(e) => setNid(e.target.value)} /></div>
              <button className="btn-secondary" disabled={!nid} onClick={() => { const j = parsed(); if (j) test.mutate({ nirmaan_id: nid, rule_json: j, from_program: rule.from_program }); }}>Test</button>
            </div>
            <ErrorBox error={test.error} />
            {test.data && (
              <div className="mt-3 text-sm">
                <div className="mb-2">{test.data.beneficiary.full_name}: {test.data.passed ? <Badge tone="green">eligible</Badge> : <Badge tone="red">not eligible</Badge>}
                  {!test.data.applicable && <span className="text-xs text-slate-500 ml-2">(not enrolled in {rule.from_program}, so this rule does not apply)</span>}</div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead><tr><th className="th">Field</th><th className="th">Condition</th><th className="th">Actual</th><th className="th"></th></tr></thead>
                    <tbody>{test.data.trace.map((t: any, i: number) => (
                      <tr key={i}><td className="td font-mono">{t.field}</td><td className="td font-mono">{t.op} {JSON.stringify(t.value)}</td><td className="td font-mono">{JSON.stringify(t.actual)}</td><td className="td">{t.passed ? "✓" : "✕"}</td></tr>
                    ))}</tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </Card>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ matching
function Matching() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings-matching"], queryFn: () => api<any>("/api/settings/matching") });
  const [th, setTh] = useState<Record<string, number>>({});
  const [w, setW] = useState<Record<string, number>>({});
  useEffect(() => { if (q.data) { setTh(q.data.thresholds); setW(q.data.weights); } }, [q.data]);
  const save = useMutation({ mutationFn: () => api<any>("/api/settings/matching", { method: "PUT", body: { thresholds: th, weights: w } }), onSuccess: () => qc.invalidateQueries({ queryKey: ["settings-matching"] }) });
  const reset = useMutation({ mutationFn: () => api("/api/settings/matching", { method: "DELETE" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["settings-matching"] }) });
  if (q.isLoading) return <Spinner />;
  const num = (set: any, k: string) => (e: any) => set((o: any) => ({ ...o, [k]: Number(e.target.value) }));
  return (
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
      <Card title="Thresholds">
        {Object.entries(th).map(([k, v]) => (
          <div key={k} className="flex items-center justify-between py-1">
            <label className="text-sm" htmlFor={`th-${k}`}>{k.replace(/_/g, " ")}</label>
            <input id={`th-${k}`} type="number" step="0.5" className="input w-24" value={v} onChange={num(setTh, k)} />
          </div>
        ))}
        <p className="text-xs text-slate-500 mt-2">Score ≥ <b>auto</b> links automatically; between <b>review</b> and auto goes to the review queue; below review creates a new person. Changes apply to new records.</p>
      </Card>
      <Card title="Evidence weights" className="xl:col-span-2">
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-x-4">
          {Object.entries(w).map(([k, v]) => (
            <div key={k} className="flex items-center justify-between py-1">
              <label className="text-xs" htmlFor={`w-${k}`}>{k.replace(/_/g, " ")}</label>
              <input id={`w-${k}`} type="number" step="0.5" className="input w-20" value={v as number} onChange={num(setW, k)} />
            </div>
          ))}
        </div>
        <ErrorBox error={save.error} />
        <div className="flex flex-wrap gap-2 mt-3 items-center">
          <button className="btn-primary" onClick={() => save.mutate()}>Save</button>
          <button className="btn-secondary" onClick={() => reset.mutate()}>Reset to defaults</button>
          <Saved show={save.isSuccess} />
          {Object.keys(q.data.overrides || {}).length > 0 && <Badge tone="amber">custom overrides active</Badge>}
        </div>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ templates
function Templates() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["templates"], queryFn: () => api<any[]>("/api/templates") });
  const [code, setCode] = useState("");
  const [edit, setEdit] = useState<Record<number, any>>({});
  const save = useMutation({
    mutationFn: (t: any) => api(`/api/templates/${t.id}`, { method: "PUT", body: { subject: t.subject, body: t.body } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["templates"] }),
  });
  if (q.isLoading) return <Spinner />;
  const codes = [...new Set(q.data!.map((t) => t.code))];
  const cur = code || codes[0];
  return (
    <Card title="Message templates" actions={
      <select className="input w-full sm:w-56" value={cur} onChange={(e) => setCode(e.target.value)}>{codes.map((c) => <option key={c}>{c}</option>)}</select>
    }>
      <p className="text-xs text-slate-500 mb-3">Variables: {"{{name}} {{program_name}} {{guardian_name}} {{apply_link}} {{contact_phone}}"}. Missing languages fall back to English.</p>
      <ErrorBox error={save.error} />
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        {q.data!.filter((t) => t.code === cur).map((t) => {
          const e = edit[t.id] || t;
          return (
            <div key={t.id} className="rounded-md border border-slate-200 p-3">
              <div className="text-xs font-medium uppercase text-slate-500 mb-1">{t.channel} · {t.language}</div>
              {t.channel === "email" && <input className="input mb-2" value={e.subject} onChange={(ev) => setEdit({ ...edit, [t.id]: { ...e, subject: ev.target.value } })} aria-label="Subject" />}
              <textarea className="input h-28 text-sm" value={e.body} onChange={(ev) => setEdit({ ...edit, [t.id]: { ...e, body: ev.target.value } })} aria-label="Body" />
              {edit[t.id] && <button className="btn-primary mt-2" onClick={() => save.mutate(e, { onSuccess: () => setEdit((x) => { const n = { ...x }; delete n[t.id]; return n; }) })}>Save</button>}
            </div>
          );
        })}
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------ mappings
function Mappings() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings-mappings"], queryFn: () => api<any>("/api/settings/mappings") });
  const del = useMutation({ mutationFn: (id: number) => api(`/api/settings/mappings/${id}`, { method: "DELETE" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["settings-mappings"] }) });
  const upd = useMutation({ mutationFn: ({ id, mapping }: any) => api(`/api/settings/mappings/${id}`, { method: "PUT", body: { mapping } }), onSuccess: () => qc.invalidateQueries({ queryKey: ["settings-mappings"] }) });
  if (q.isLoading) return <Spinner />;
  if (!q.data.mappings.length) return <Card><Empty>No saved mappings. Save one from the spreadsheet import wizard.</Empty></Card>;
  return (
    <div className="space-y-4">
      <ErrorBox error={upd.error || del.error} />
      {q.data.mappings.map((m: any) => (
        <Card key={m.id} title={<span>{m.name} <Badge>{m.portal}</Badge></span>} actions={<button className="btn-danger" onClick={() => del.mutate(m.id)}>Delete</button>}>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2">
            {Object.entries(m.mapping).map(([h, f]: any) => (
              <div key={h} className="flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-2 text-sm">
                <span className="sm:w-1/2 truncate" title={h}>{h}</span>
                <select className="input sm:w-1/2" value={f || ""} onChange={(e) => upd.mutate({ id: m.id, mapping: { ...m.mapping, [h]: e.target.value || null } })}>
                  <option value="">— ignore —</option>
                  {q.data.canonical_fields.map((c: string) => <option key={c}>{c}</option>)}
                </select>
              </div>
            ))}
          </div>
        </Card>
      ))}
    </div>
  );
}

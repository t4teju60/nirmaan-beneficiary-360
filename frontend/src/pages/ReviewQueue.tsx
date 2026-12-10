import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Badge, Card, Empty, ErrorBox, Modal, Pagination, Spinner } from "../components/ui";

const RANGES = [
  { label: "All scores", min: undefined, max: undefined },
  { label: "8 and above", min: 8, max: undefined },
  { label: "6.5 - 8", min: 6.5, max: 8 },
  { label: "below 6.5", min: undefined, max: 6.5 },
];

const FIELD_STYLE: Record<string, string> = {
  match: "bg-emerald-50 text-emerald-900",
  near: "bg-amber-50 text-amber-900",
  conflict: "bg-rose-50 text-rose-900",
  missing: "bg-slate-50 text-slate-400",
  neutral: "",
};

export default function ReviewQueue() {
  const [sp, setSp] = useSearchParams();
  const [page, setPage] = useState(1);
  const [range, setRange] = useState(0);
  const [selected, setSelected] = useState<number | null>(sp.get("focus") ? Number(sp.get("focus")) : null);
  const [modalOpen, setModalOpen] = useState(false);
  const qc = useQueryClient();
  const r = RANGES[range];

  const list = useQuery({
    queryKey: ["review", page, range],
    queryFn: () => api<any>("/api/review-queue", { query: { page, page_size: 15, min_score: r.min, max_score: r.max } }),
    placeholderData: keepPreviousData,
  });
  useEffect(() => {
    if (!selected && list.data?.items.length) setSelected(list.data.items[0].id);
  }, [list.data, selected]);

  const detail = useQuery({
    queryKey: ["review-detail", selected], enabled: !!selected,
    queryFn: () => api<any>(`/api/review-queue/${selected}`),
  });

  const decide = useMutation({
    mutationFn: (decision: string) => api<any>(`/api/review-queue/${selected}/decision`, { body: { decision } }),
    onSuccess: (res, decision) => {
      qc.invalidateQueries({ queryKey: ["review"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      if (decision === "skip") {
        const items = list.data?.items || [];
        const i = items.findIndex((x: any) => x.id === selected);
        setSelected(items[i + 1]?.id ?? res.next_id ?? null);
      } else setSelected(res.next_id ?? null);
      if (sp.get("focus")) setSp({}, { replace: true });
    },
  });

  const counts = list.data?.counts || {};
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="h1">Review queue</h1>
        <div className="flex flex-wrap gap-2 text-sm">
          <Badge tone="amber">{counts.pending ?? 0} pending</Badge>
          <Badge tone="green">{counts.confirmed ?? 0} confirmed</Badge>
          <Badge tone="gray">{counts.rejected ?? 0} rejected</Badge>
        </div>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <Card className="lg:col-span-5" title="Pairs to review" actions={
          <select className="input w-full sm:w-36" value={range} onChange={(e) => { setRange(Number(e.target.value)); setPage(1); }} aria-label="Score range">
            {RANGES.map((x, i) => <option key={i} value={i}>{x.label}</option>)}
          </select>
        }>
          <ErrorBox error={list.error} onRetry={() => list.refetch()} />
          {list.isLoading ? <Spinner /> : list.data?.items.length === 0 ? <Empty>Nothing to review.</Empty> : (
            <ul className="divide-y divide-slate-100">
              {list.data?.items.map((c: any) => (
                <li key={c.id}>
                  <button
                    className={`w-full text-left px-2.5 py-2.5 rounded-lg transition-colors cursor-pointer ${selected === c.id ? "bg-indigo-50 ring-1 ring-indigo-200" : "hover:bg-slate-50"}`}
                    onClick={() => {
                      setSelected(c.id);
                      if (typeof window !== "undefined" && window.innerWidth < 1024) setModalOpen(true);
                    }}
                  >
                    <div className="flex justify-between text-sm">
                      <span className="font-medium">{c.record_a?.fields.name} <span className="text-slate-400">vs</span> {c.record_b?.fields.name}</span>
                      <span className="font-mono text-xs">{c.score.toFixed(1)}</span>
                    </div>
                    <div className="text-xs text-slate-500">{c.record_a?.portal} {c.record_a?.portal_record_id} · {c.record_b?.portal} {c.record_b?.portal_record_id}</div>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {list.data && <Pagination page={page} pageSize={15} total={list.data.total} onPage={setPage} />}
        </Card>

        <Card
          className="hidden lg:block lg:col-span-7 lg:sticky lg:top-4"
          title={detail.data ? `Candidate #${detail.data.id} · score ${detail.data.score.toFixed(2)}` : "Comparison"}
          actions={detail.data ? <button type="button" className="btn-secondary text-xs" onClick={() => setModalOpen(true)}>Pop out</button> : undefined}
        >
          {!selected ? <Empty>Select a pair.</Empty> : detail.isLoading ? <Spinner /> : detail.error ? <ErrorBox error={detail.error} /> : detail.data && (
            <Comparison c={detail.data} busy={decide.isPending} onDecide={(d) => decide.mutate(d)} />
          )}
          <ErrorBox error={decide.error} />
        </Card>
      </div>

      <Modal
        open={modalOpen && !!selected}
        onClose={() => setModalOpen(false)}
        title={detail.data ? `Candidate #${detail.data.id} · score ${detail.data.score.toFixed(2)}` : "Comparison"}
        wide
      >
        {detail.isLoading ? <Spinner /> : detail.error ? <ErrorBox error={detail.error} /> : detail.data && (
          <Comparison c={detail.data} busy={decide.isPending} onDecide={(d) => { decide.mutate(d); }} />
        )}
        <ErrorBox error={decide.error} />
      </Modal>
    </div>
  );
}

function Comparison({ c, onDecide, busy }: { c: any; onDecide: (d: string) => void; busy: boolean }) {
  const a = c.record_a, b = c.record_b;
  return (
    <div className="space-y-4">
      {c.reason && <div className="text-xs text-amber-700 bg-amber-50 rounded px-2 py-1">Sent to review because: {c.reason.replace(/_/g, " ")}</div>}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr>
              <th className="th w-28 md:w-40">Field</th>
              <th className="th">{a.portal} · {a.portal_record_id}{c.master_a && <Link className="ml-1 text-indigo-600 normal-case" to={`/beneficiaries/${c.master_a.id}`}>({c.master_a.nirmaan_id})</Link>}</th>
              <th className="th">{b.portal} · {b.portal_record_id}{c.beneficiary && <Link className="ml-1 text-indigo-600 normal-case" to={`/beneficiaries/${c.beneficiary.id}`}>({c.beneficiary.nirmaan_id})</Link>}</th>
            </tr>
          </thead>
          <tbody>
            {c.fields.map((f: any) => {
              const st = c.field_status?.[f.field] || "neutral";
              return (
                <tr key={f.field} className={FIELD_STYLE[st]} data-status={st}>
                  <td className="td font-medium">{f.label}</td>
                  <td className="td">{a.fields[f.field] ?? <span className="italic">missing</span>}</td>
                  <td className="td">{b.fields[f.field] ?? <span className="italic">missing</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap gap-3 text-xs">
        <Legend cls="bg-emerald-100" label="match" /><Legend cls="bg-amber-100" label="near match" />
        <Legend cls="bg-rose-100" label="conflict" /><Legend cls="bg-slate-100" label="missing" />
      </div>
      <div>
        <h3 className="text-sm font-semibold text-slate-700 mb-1">Evidence</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <tbody>
              {c.evidence.map((e: any, i: number) => (
                <tr key={i}>
                  <td className="td">{e.signal.replace(/_/g, " ")}{e.note && <span className="text-xs text-slate-400"> · {e.note}</span>}</td>
                  <td className={`td text-right font-mono ${e.weight > 0 ? "text-emerald-700" : "text-rose-700"}`}>{e.weight > 0 ? "+" : ""}{e.weight}</td>
                </tr>
              ))}
              <tr><td className="td font-semibold">Total</td><td className="td text-right font-mono font-semibold">{c.score.toFixed(2)}</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <button className="btn-success" disabled={busy} onClick={() => onDecide("same")}>Same person</button>
        <button className="btn-danger" disabled={busy} onClick={() => onDecide("different")}>Different people</button>
        <button className="btn-secondary" disabled={busy} onClick={() => onDecide("skip")}>Skip</button>
      </div>
    </div>
  );
}

function Legend({ cls, label }: { cls: string; label: string }) {
  return <span className="flex items-center gap-1"><span className={`inline-block w-3 h-3 rounded ${cls}`} />{label}</span>;
}

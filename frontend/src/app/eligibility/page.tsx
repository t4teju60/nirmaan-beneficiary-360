"use client";

import { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import Shell from '../../components/Shell';
import { api } from '../../lib/api';

type ConditionDetail = { field: string; value: unknown; matched?: boolean };
type Recommendation = {
  id: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'ENROLLED' | 'INCOMPLETE' | string;
  explanation: string;
  evaluatedAt: string;
  matchedConditions?: ConditionDetail[];
  missingConditions?: ConditionDetail[];
  beneficiary: { id: string; beneficiaryCode: string; firstName: string; lastName: string; location?: string | null };
  program: { code: string; name: string };
  project?: { id: string; name: string } | null;
};

type Filter = 'ALL' | 'PENDING' | 'INCOMPLETE' | 'REVIEWED';

function prettyField(field: string) {
  return ({ completedProgram: 'Completed intervention', educationLevel: 'Education', consentRecorded: 'Consent', guardianConsent: 'Guardian consent', identityStatus: 'Identity status' } as Record<string, string>)[field] || field.replace(/([A-Z])/g, ' $1').replace(/^./, c => c.toUpperCase());
}

function prettyValue(value: unknown): string {
  if (Array.isArray(value)) return value.join(', ');
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return String(value ?? 'Not provided');
}

function conditionText(condition: ConditionDetail) {
  return `${prettyField(condition.field)}: ${prettyValue(condition.value)}`;
}

function dateText(value: string) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString();
}

export default function Eligibility() {
  const [rows, setRows] = useState<Recommendation[]>([]);
  const [filter, setFilter] = useState<Filter>('ALL');
  const [err, setErr] = useState('');
  const [msg, setMsg] = useState('');
  const [busyId, setBusyId] = useState('');
  const [loading, setLoading] = useState(true);

  async function load() {
    try {
      setErr('');
      const result = await api<Recommendation[]>('/eligibility/recommendations');
      setRows(Array.isArray(result) ? result : []);
    } catch (e: any) {
      setErr(e.message || 'Unable to load eligibility recommendations.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load(); }, []);

  const counts = useMemo(() => ({
    ALL: rows.length,
    PENDING: rows.filter(r => r.status === 'PENDING').length,
    INCOMPLETE: rows.filter(r => r.status === 'INCOMPLETE').length,
    REVIEWED: rows.filter(r => ['APPROVED', 'REJECTED', 'ENROLLED'].includes(r.status)).length,
  }), [rows]);

  const visibleRows = useMemo(() => rows.filter(row => {
    if (filter === 'ALL') return true;
    if (filter === 'REVIEWED') return ['APPROVED', 'REJECTED', 'ENROLLED'].includes(row.status);
    return row.status === filter;
  }), [rows, filter]);

  async function decision(id: string, decisionValue: 'APPROVED' | 'REJECTED') {
    setBusyId(id); setErr(''); setMsg('');
    try {
      await api(`/eligibility/${id}/decision`, {
        method: 'POST',
        body: JSON.stringify({ decision: decisionValue, reason: decisionValue === 'APPROVED' ? 'Reviewed and approved by the program team.' : 'Reviewed and rejected by the program team.' }),
      });
      setMsg(`Recommendation ${decisionValue.toLowerCase()}. ${decisionValue === 'APPROVED' ? 'The Enroll action is now available.' : ''}`);
      await load();
    } catch (e: any) { setErr(e.message || 'Unable to save the review decision.'); }
    finally { setBusyId(''); }
  }

  async function enroll(id: string) {
    setBusyId(id); setErr(''); setMsg('');
    try {
      await api(`/eligibility/${id}/enroll`, { method: 'POST' });
      setMsg('Enrollment created after approval. Open the beneficiary profile to update intervention or hiring details.');
      await load();
    } catch (e: any) { setErr(e.message || 'Unable to enroll beneficiary.'); }
    finally { setBusyId(''); }
  }

  return (
    <Shell title="Eligibility review" subtitle="Review rule-based recommendations, inspect matched and missing criteria, and approve the next intervention.">
      <div className="notice">
        Eligibility is assessed against active program rules. A PENDING recommendation requires human review; approval does not enroll the beneficiary automatically.
      </div>
      {err && <div className="error">{err}</div>}
      {msg && <div className="notice">{msg}</div>}

      <div className="statsgrid" style={{ margin: '16px 0' }}>
        <div className="stat"><b>{counts.PENDING}</b><span>Awaiting review</span></div>
        <div className="stat"><b>{counts.INCOMPLETE}</b><span>Follow-up required</span></div>
        <div className="stat"><b>{counts.REVIEWED}</b><span>Reviewed / enrolled</span></div>
        <div className="stat"><b>{counts.ALL}</b><span>Total recommendations</span></div>
      </div>

      <section className="card">
        <div className="toolbar" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <h2 className="sectiontitle">Recommendation queue</h2>
            <div className="small muted">Seeded demo assessments and evaluations generated from beneficiary profiles.</div>
          </div>
          <button className="btn secondary" onClick={load} disabled={loading}>{loading ? 'Loading…' : 'Refresh'}</button>
        </div>
        <div className="actions" style={{ margin: '12px 0 16px' }}>
          {(['ALL', 'PENDING', 'INCOMPLETE', 'REVIEWED'] as Filter[]).map(key => (
            <button key={key} className={`btn ${filter === key ? '' : 'secondary'}`} onClick={() => setFilter(key)}>
              {key === 'ALL' ? 'All' : key === 'REVIEWED' ? 'Reviewed' : key === 'INCOMPLETE' ? 'Follow-up required' : 'Awaiting review'} ({counts[key]})
            </button>
          ))}
        </div>

        <div className="tablewrap">
          <table className="table">
            <thead><tr><th>Beneficiary</th><th>Project</th><th>Next intervention</th><th>Eligibility assessment</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              {visibleRows.map(row => {
                const matched = row.matchedConditions ?? [];
                const missing = row.missingConditions ?? [];
                return <tr key={row.id}>
                  <td>
                    <Link href={`/beneficiaries/${row.beneficiary.id}`}><b>{row.beneficiary.firstName} {row.beneficiary.lastName}</b></Link>
                    <div className="small">{row.beneficiary.beneficiaryCode}</div>
                    <div className="small muted">{row.beneficiary.location || 'Location not recorded'}</div>
                  </td>
                  <td>{row.project?.name || 'Central / unassigned'}</td>
                  <td><b>{row.program.name}</b><div className="small muted">{row.program.code}</div></td>
                  <td style={{ minWidth: 250, maxWidth: 380 }}>
                    <div className="small"><b>Matched ({matched.length}):</b> {matched.length ? matched.map(conditionText).join(' · ') : 'None recorded'}</div>
                    {missing.length > 0 && <div className="small" style={{ marginTop: 5, color: '#b45309' }}><b>Needs follow-up ({missing.length}):</b> {missing.map(conditionText).join(' · ')}</div>}
                    <div className="small muted" style={{ marginTop: 5 }}>{row.explanation}</div>
                    <div className="small muted" style={{ marginTop: 4 }}>Evaluated: {dateText(row.evaluatedAt)}</div>
                  </td>
                  <td><span className={`pill ${row.status === 'PENDING' || row.status === 'INCOMPLETE' ? 'orange' : ''}`}>{row.status.replace('_', ' ')}</span></td>
                  <td><div className="actions">
                    {row.status === 'PENDING' && <>
                      <button className="btn" disabled={busyId === row.id} onClick={() => decision(row.id, 'APPROVED')}>{busyId === row.id ? 'Saving…' : 'Approve'}</button>
                      <button className="btn secondary" disabled={busyId === row.id} onClick={() => decision(row.id, 'REJECTED')}>Reject</button>
                    </>}
                    {row.status === 'APPROVED' && <button className="btn" disabled={busyId === row.id} onClick={() => enroll(row.id)}>{busyId === row.id ? 'Enrolling…' : 'Enroll'}</button>}
                    {row.status === 'INCOMPLETE' && <Link className="btn secondary" href={`/beneficiaries/${row.beneficiary.id}`}>Update profile</Link>}
                    {row.status === 'ENROLLED' && <Link className="btn secondary" href={`/beneficiaries/${row.beneficiary.id}`}>Open profile</Link>}
                    {row.status === 'REJECTED' && <Link className="btn secondary" href={`/beneficiaries/${row.beneficiary.id}`}>View profile</Link>}
                  </div></td>
                </tr>;
              })}
            </tbody>
          </table>
          {!loading && visibleRows.length === 0 && <div className="empty">{rows.length === 0 ? <>No eligibility records found. Open a beneficiary profile and run <b>Evaluate next-stage eligibility</b>, or load the demo seed data.</> : 'No recommendations match this filter.'} <Link href="/beneficiaries"> View beneficiaries</Link></div>}
        </div>
      </section>
    </Shell>
  );
}

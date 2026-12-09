'use client';
import { useEffect, useMemo, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import Shell from '../../../components/Shell';
import { api } from '../../../lib/api';

type Program = { id: string; code: string; name: string; category:string; sortOrder:number };
type ProjectOption = { id: string; name: string; isActive: boolean; programLinks:{sortOrder:number;program:Program}[] };
type Enrollment = { id: string; status: string; enrollmentDate: string; completionDate?: string; notes?: string; projectId?: string|null; project?: {id:string;name:string}|null; programData?: Record<string, any>; program: { id?: string; code?: string; name: string; category: string } };
type Beneficiary = { id: string; beneficiaryCode: string; externalId?: string; firstName: string; lastName: string; dateOfBirth?: string; phone?: string; email?: string; location?: string; educationLevel?: string; enrollments: Enrollment[]; events: { id: string; title: string; description?: string; metadata?: Record<string, any>; createdAt: string }[]; recommendations: { id: string; status: string; explanation: string; projectId?:string|null; project?:{id:string;name:string}|null; program: { code: string; name: string } }[]; projectMemberships?:{project:{id:string;name:string}}[] };

type StageField = readonly [string, string];
type Stage = { code: string; title: string; fields: readonly StageField[] };

const STAGES: readonly Stage[] = [
  { code: 'SCHOOL_ADOPTION', title: 'School Adoption', fields: [['schoolName','School name'],['schoolType','School type'],['classGrade','Current class / grade'],['academicYear','Academic year'],['attendancePercentage','Attendance (%)'],['academicProgress','Academic progress'],['supportProvided','Support provided'],['notes','Case notes']] },
  { code: 'SKILL_DEVELOPMENT', title: 'Skill Development', fields: [['trainingProvider','Training provider'],['courseName','Course name'],['skillArea','Skill area'],['batch','Batch'],['startDate','Training start date'],['endDate','Training end date'],['attendancePercentage','Attendance (%)'],['assessmentScore','Assessment score'],['certificationStatus','Certification status'],['placementReadiness','Placement readiness'],['notes','Training notes']] },
  { code: 'IMPACT_HIRING', title: 'Impact Hiring', fields: [['employerName','Employer name'],['jobTitle','Job title'],['employmentType','Employment type'],['workLocation','Work location'],['offerDate','Offer date'],['joiningDate','Joining date'],['salaryRange','Salary / range'],['employmentStatus','Employment status'],['retentionStatus','Retention / follow-up status'],['notes','Hiring notes']] },
];

export default function Profile() {
  const { id } = useParams<{ id: string }>();
  const [b, setB] = useState<Beneficiary | null>(null);
  const [programs, setPrograms] = useState<Program[]>([]);
  const [projects, setProjects] = useState<ProjectOption[]>([]);
  const [projectId, setProjectId] = useState('');
  const [err, setErr] = useState('');
  const [msg, setMsg] = useState('');
  const [editing, setEditing] = useState<{ enrollmentId?: string; stageCode: string } | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [status, setStatus] = useState('ENROLLED');
  const [saving, setSaving] = useState(false);

  async function load() {
    try {
      const [profile, catalog, projectCatalog] = await Promise.all([api<Beneficiary>(`/beneficiaries/${id}`), api<Program[]>('/programs'), api<ProjectOption[]>('/projects')]);
      setB(profile); setPrograms(catalog); setProjects(projectCatalog.filter(p=>p.isActive));
      if(!projectId && profile.projectMemberships?.length) setProjectId(profile.projectMemberships[0].project.id);
    } catch (e: any) { setErr(e.message); }
  }
  useEffect(() => { load(); }, [id]);

  const scopedEnrollments = useMemo(() => (b?.enrollments || []).filter(e => (e.projectId || '') === projectId), [b, projectId]);
  const completed = useMemo(() => new Set(scopedEnrollments.filter(e => e.status === 'COMPLETED').map(e => e.program.code)), [scopedEnrollments]);
  const stagePrograms = useMemo(() => { const selected=projects.find(p=>p.id===projectId); return (selected ? selected.programLinks.slice().sort((a,b)=>a.sortOrder-b.sortOrder).map(x=>x.program) : programs).slice().sort((a,b)=>a.sortOrder-b.sortOrder); }, [projects,programs,projectId]);
  const stageDefinitions = useMemo(() => stagePrograms.map(p=>({code:p.code,title:p.name,fields:STAGES.find(s=>s.code===p.code)?.fields ?? ([['notes','Program notes']] as readonly StageField[])})),[stagePrograms]);
  const enrolledCodes = useMemo(() => new Set(scopedEnrollments.map(e => e.program.code)), [scopedEnrollments]);
  const canStart = (code: string) => code === 'SCHOOL_ADOPTION' || (code === 'SKILL_DEVELOPMENT' && completed.has('SCHOOL_ADOPTION'));

  function openForm(stageCode: string, enrollment?: Enrollment) {
    const stage = stageDefinitions.find(s => s.code === stageCode)!;
    const current = enrollment?.programData || {};
    setForm(Object.fromEntries(stage.fields.map(([key]) => [key, current[key] == null ? '' : String(current[key])] as [string, string])));
    setStatus(enrollment?.status || 'ENROLLED');
    setEditing({ stageCode, enrollmentId: enrollment?.id }); setMsg('');
  }

  async function saveStage(e: FormEvent) {
    e.preventDefault(); if (!editing || !b) return;
    setSaving(true); setMsg('');
    try {
      if (editing.enrollmentId) {
        await api(`/enrollments/${editing.enrollmentId}`, { method: 'PATCH', body: JSON.stringify({ programData: form, status, notes: form.notes || undefined }) });
        setMsg('Program record updated.');
      } else {
        const program = programs.find(p => p.code === editing.stageCode);
        if (!program) throw new Error('Program is missing from the program catalog.');
        await api('/enrollments', { method: 'POST', body: JSON.stringify({ beneficiaryId: b.id, programId: program.id, ...(projectId?{projectId}:{}), programData: form, notes: form.notes || undefined }) });
        setMsg('Beneficiary enrolled in the program.');
      }
      setEditing(null); await load();
    } catch (e: any) { setMsg(e.message); }
    finally { setSaving(false); }
  }

  async function evaluate() {
    setMsg('Evaluating next-stage eligibility…');
    try { const r = await api<any>('/eligibility/evaluate', { method: 'POST', body: JSON.stringify({ beneficiaryId: id, ...(projectId?{projectId}:{}) }) }); const hiring = r.recommendations.find((x: any) => x.program?.code === 'IMPACT_HIRING' && (x.projectId||'')===projectId); setMsg(hiring ? `Eligibility evaluation complete. Impact Hiring status: ${hiring.status}. Open the Eligibility inbox to review or continue.` : `Eligibility evaluation complete. ${r.recommendations.length} current recommendation(s) found.`); await load(); }
    catch (e: any) { setMsg(e.message); }
  }

  if (!b) return <Shell title="Beneficiary profile" subtitle="Unified beneficiary journey."><div className="card">{err || 'Loading profile…'} <Link href="/beneficiaries">Back to directory</Link></div></Shell>;

  return <Shell title="Beneficiary 360 profile" subtitle="One identity, complete intervention history and next-stage opportunities.">
    <Link href="/beneficiaries" className="muted">← Beneficiary directory</Link>
    <section className="card" style={{ marginTop: 15 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
        <div><div className="eyebrow">{b.beneficiaryCode} · {b.externalId || 'No legacy ID'}</div><h2 className="sectiontitle" style={{ fontSize: 21, marginTop: 7 }}>{b.firstName} {b.lastName}</h2><div className="muted">{b.location || 'Location not recorded'} · {b.educationLevel || 'Education not recorded'}</div></div>
        <div style={{display:'flex',gap:8,alignItems:'center',flexWrap:'wrap'}}><select className="input" value={projectId} onChange={e=>setProjectId(e.target.value)}><option value="">Central / unassigned</option>{(b.projectMemberships||[]).map(m=><option key={m.project.id} value={m.project.id}>{m.project.name}</option>)}</select><button className="btn" onClick={evaluate}>Evaluate for selected project</button></div>
      </div>
      <div className="stats" style={{ gridTemplateColumns: 'repeat(3,1fr)' }}>
        <div><div className="small">Date of birth</div><b>{b.dateOfBirth ? new Date(b.dateOfBirth).toLocaleDateString() : '—'}</b></div>
        <div><div className="small">Phone</div><b>{b.phone || '—'}</b></div>
        <div><div className="small">Email</div><b>{b.email || '—'}</b></div>
      </div>
      {msg && <div className="notice" style={{ marginTop: 12 }}>{msg}</div>}
    </section>

    <section className="card" style={{ marginTop: 16 }}>
      <h2 className="sectiontitle">Beneficiary lifecycle</h2>
      <div className="sectiondesc">Register once, then add and update the same beneficiary's records as they progress through Nirmaan interventions.</div>
      <div className="grid2" style={{ marginTop: 12 }}>
        {stageDefinitions.map((stage, index) => {
          const enrollment = scopedEnrollments.find(e => e.program.code === stage.code);
          const previousDone = index === 0 || completed.has(stageDefinitions[index-1]?.code || '');
          const hiringRecommendation = stage.code === 'IMPACT_HIRING'
            ? b.recommendations.find(r => r.program.code === 'IMPACT_HIRING' && (r.projectId||'')===projectId)
            : undefined;
          const directAddAllowed = stage.code !== 'IMPACT_HIRING';
          return <div className="card" key={stage.code} style={{ background: '#fbfcfe' }}>
            <div className="eyebrow">STAGE {index + 1} · {projects.find(p=>p.id===projectId)?.name || 'CENTRAL / UNASSIGNED'}</div><h3 className="sectiontitle" style={{ marginTop: 5 }}>{stage.title}</h3>
            {enrollment ? <>
              <div className="rec"><span className={`pill ${enrollment.status === 'COMPLETED' ? '' : 'orange'}`}>{enrollment.status.replace('_', ' ')}</span><span className="small">{enrollment.project?.name || 'Central'} · Started {new Date(enrollment.enrollmentDate).toLocaleDateString()}</span></div>
              {stage.fields.filter(([key]) => key !== 'notes' && enrollment.programData?.[key]).map(([key,label]: StageField) => <div className="rec" key={key}><span className="muted">{label}</span><b>{String(enrollment.programData?.[key])}</b></div>)}
              {enrollment.notes && <p className="small">{enrollment.notes}</p>}
              <button className="btn secondary" onClick={() => openForm(stage.code, enrollment)}>Update {stage.title} record</button>
            </> : <>
              <div className="muted" style={{ margin: '10px 0' }}>{stage.code === 'IMPACT_HIRING' ? 'Impact Hiring is unlocked after Skill Development completion, eligibility evaluation and human approval.' : previousDone ? 'Not enrolled yet.' : `Complete ${stageDefinitions[index-1]?.title || 'the previous intervention'} first.`}</div>
              {directAddAllowed && <button className="btn" disabled={!previousDone} onClick={() => openForm(stage.code)}>Add to {stage.title}</button>}
              {stage.code === 'IMPACT_HIRING' && <>
                {hiringRecommendation && <div className="rec"><span className={`pill ${hiringRecommendation.status === 'PENDING' ? 'orange' : ''}`}>{hiringRecommendation.status}</span><span className="small">{hiringRecommendation.explanation}</span></div>}
                <Link className="btn secondary" href="/eligibility">{hiringRecommendation?.status === 'APPROVED' ? 'Continue to Impact Hiring enrollment' : hiringRecommendation?.status === 'PENDING' ? 'Review and approve recommendation' : 'Open eligibility inbox'}</Link>
              </>}
            </>}
          </div>;
        })}
      </div>
      {editing && <form className="card" onSubmit={saveStage} style={{ marginTop: 16 }}>
        <h3 className="sectiontitle">{editing.enrollmentId ? 'Update' : 'Add'} {stageDefinitions.find(s => s.code === editing.stageCode)?.title}</h3>
        <div className="sectiondesc">Capture program-specific details. Changes are saved to this beneficiary's lifecycle and recorded in the journey timeline.</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(190px,1fr))', gap: 10, marginTop: 12 }}>
          {stageDefinitions.find(s => s.code === editing.stageCode)!.fields.map(([key, label]: StageField) => <label className="small" key={key}>{label}<input className="input" style={{ width: '100%', marginTop: 5 }} value={form[key] || ''} onChange={e => setForm(v => ({ ...v, [key]: e.target.value }))} /></label>)}
          {editing.enrollmentId && <label className="small">Program status<select className="input" style={{ width: '100%', marginTop: 5 }} value={status} onChange={e => setStatus(e.target.value)}><option value="ENROLLED">Enrolled</option><option value="IN_PROGRESS">In progress</option><option value="COMPLETED">Completed</option><option value="WITHDRAWN">Withdrawn</option></select></label>}
        </div>
        <div className="actions" style={{ marginTop: 14 }}><button className="btn" disabled={saving}>{saving ? 'Saving…' : 'Save program record'}</button><button type="button" className="btn secondary" onClick={() => setEditing(null)}>Cancel</button></div>
      </form>}
    </section>

    <div className="grid2" style={{ marginTop: 16 }}>
      <section className="card"><h2 className="sectiontitle">Next-stage recommendations</h2><div className="sectiondesc">Rule-based assessment; human review before enrollment</div>{b.recommendations.filter(r=>(r.projectId||'')===projectId).map(r => <div className="rec" key={r.id}><div><b>{r.program.name}</b><div className="small">{r.explanation}</div></div><span className="pill orange">{r.status}</span></div>)}{!b.recommendations.some(r=>(r.projectId||'')===projectId) && <div className="empty">No recommendations yet for this project. Run an eligibility evaluation.</div>}<Link href="/eligibility" className="btn secondary" style={{ display: 'inline-block', marginTop: 10 }}>Review eligibility inbox</Link></section>
      <section className="card"><h2 className="sectiontitle">Journey activity</h2><div className="sectiondesc">Registration, eligibility review, approval, enrollment and program updates</div>{[...b.events].sort((a, z) => new Date(z.createdAt).getTime() - new Date(a.createdAt).getTime()).map(e => <div className="rec" key={e.id}><div style={{ flex: 1 }}><b>{e.title}</b><div className="small">{e.description || ''}</div>{e.metadata?.projectId && <div className="small">Project: {e.metadata.projectName || b.projectMemberships?.find(m=>m.project.id===e.metadata?.projectId)?.project.name || 'Project'}</div>}{e.metadata && Object.entries(e.metadata).filter(([key, value]) => key !== 'projectId' && key !== 'projectName' && value !== null && value !== undefined && typeof value !== 'object').map(([key, value]) => <div className="small" key={key}><span className="muted">{key.replace(/([A-Z])/g, ' $1').replace(/^./, c => c.toUpperCase())}: </span>{String(value)}</div>)}</div><span className="small">{new Date(e.createdAt).toLocaleDateString()}</span></div>)}{!b.events.length && <div className="empty">No activity recorded.</div>}</section>
    </div>
  </Shell>;
}

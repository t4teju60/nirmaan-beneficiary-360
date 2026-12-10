import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { homeRouteForRole, useAuth } from "../lib/auth";

// One-click test logins exist only in local development builds, never in a deployed one.
const SHOW_TEST_ACCOUNTS = import.meta.env.DEV || import.meta.env.VITE_SHOW_TEST_ACCOUNTS === "1";

export default function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState(SHOW_TEST_ACCOUNTS ? "admin@nirmaan.local" : "");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const u = await login(email, password);
      nav(u.dashboard_path || homeRouteForRole(u.role), { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen relative overflow-hidden flex items-center justify-center bg-gradient-to-br from-[#071a33] via-[#0c2748] to-[#0a1d36] p-4">
      <div className="pointer-events-none absolute -top-32 -left-32 h-96 w-96 rounded-full bg-emerald-500/15 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-32 -right-32 h-96 w-96 rounded-full bg-blue-500/20 blur-3xl" />
      <form onSubmit={submit} className="relative animate-page-in w-full max-w-md rounded-2xl bg-white/95 backdrop-blur-md border border-white/20 shadow-2xl shadow-slate-950/40 p-7 space-y-5">
        <div className="flex items-center gap-3">
          <div className="h-11 w-11 rounded-xl bg-gradient-to-br from-emerald-400 via-teal-500 to-cyan-500 flex items-center justify-center shadow-lg shadow-emerald-500/25">
            <svg className="h-6 w-6 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M5 21c0-6.5 4.5-11 11-11h3v3c0 6.5-4.5 11-11 11H5z" />
              <path strokeLinecap="round" strokeLinejoin="round" d="M5 21c2.5-4 6-7 11-9" />
            </svg>
          </div>
          <div>
            <div className="text-2xl font-bold tracking-tight text-slate-900">Nirmaan One</div>
            <div className="text-xs font-medium text-slate-500">Lifecycle beneficiary tracking</div>
          </div>
        </div>
        <div>
          <label className="label" htmlFor="email">Email</label>
          <input id="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" />
        </div>
        <div>
          <label className="label" htmlFor="password">Password</label>
          <input id="password" type="password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
        </div>
        {error && <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</div>}
        <button className="btn-primary w-full justify-center py-2.5 text-sm font-semibold" disabled={busy}>{busy ? "Signing in..." : "Sign in"}</button>
        {SHOW_TEST_ACCOUNTS && <div className="border-t border-slate-100 pt-4 text-xs text-slate-500 space-y-2">
          <div className="font-semibold text-slate-600">Local test accounts:</div>
          <div className="flex flex-wrap gap-1.5">
            <button type="button" className="btn-secondary text-xs py-1 px-2.5" onClick={() => { setEmail("admin@nirmaan.local"); setPassword("admin123"); }}>Admin</button>
            <button type="button" className="btn-secondary text-xs py-1 px-2.5" onClick={() => { setEmail("pm@nirmaan.local"); setPassword("pm123"); }}>Project Manager</button>
            <button type="button" className="btn-secondary text-xs py-1 px-2.5" onClick={() => { setEmail("field@nirmaan.local"); setPassword("field123"); }}>Field Operator</button>
          </div>
        </div>}
      </form>
    </div>
  );
}

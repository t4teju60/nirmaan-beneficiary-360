'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { api } from '../../lib/api';

type LoginResponse = {
  accessToken: string;
  user: { id: string; name: string; email: string; role: string };
};

export default function Login() {
  // Credentials are entered by the user; no account details are pre-filled.
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const router = useRouter();

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError('');

    try {
      const response = await api<LoginResponse>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: email.trim(), password }),
      });
      localStorage.setItem('nirmaan_token', response.accessToken);
      localStorage.setItem('nirmaan_user', JSON.stringify(response.user));
      router.replace('/');
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to sign in. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 20 }}>
      <form onSubmit={submit} className="card" style={{ width: '100%', maxWidth: 410, padding: 30 }}>
        <div className="eyebrow">NIRMAAN BENEFICIARY 360</div>
        <h1 className="h1" style={{ marginTop: 12 }}>Welcome back</h1>
        <p className="muted">Sign in to manage beneficiary journeys and program recommendations.</p>

        <label className="small">
          Email
          <input
            className="input"
            style={{ display: 'block', width: '100%', margin: '6px 0 15px' }}
            type="email"
            name="email"
            autoComplete="username"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </label>

        <label className="small">
          Password
          <input
            className="input"
            style={{ display: 'block', width: '100%', margin: '6px 0 15px' }}
            type="password"
            name="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </label>

        {error && <div className="error" role="alert">{error}</div>}
        <button className="btn" style={{ width: '100%' }} disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </main>
  );
}

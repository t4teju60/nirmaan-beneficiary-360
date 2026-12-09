'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect } from 'react';
import {
  LayoutDashboard,
  Users,
  Network,
  GraduationCap,
  Settings,
  FolderKanban,
  BarChart3,
} from 'lucide-react';

type ShellProps = {
  children: React.ReactNode;
  title: string;
  subtitle: string;
};

export default function Shell({ children, title, subtitle }: ShellProps) {
  const path = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (!localStorage.getItem('nirmaan_token')) router.replace('/login');
  }, [router]);

  const links = [
    ['Overview', '/', LayoutDashboard],
    ['Beneficiaries', '/beneficiaries', Users],
    ['Projects', '/projects', FolderKanban],
    ['Programs & rules', '/programs', GraduationCap],
    ['Eligibility queue', '/eligibility', Network],
  ] as const;

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">nirmaan<span style={{ color: '#7dd3a4' }}>.</span></div>
        <div className="subbrand">BENEFICIARY 360 PLATFORM</div>
        <div className="navlabel">Workspace</div>
        <nav className="nav">
          {links.map(([label, href, Icon]) => (
            <Link
              className={path === href || (href !== '/' && path.startsWith(`${href}/`)) ? 'active' : ''}
              href={href}
              key={href}
            >
              <Icon size={16} />{label}
            </Link>
          ))}
        </nav>
        <div className="navlabel">Administration</div>
        <nav className="nav">
          <a href="#roles"><Settings size={16} />Access & roles</a>
          <Link className={path.startsWith('/insights') ? 'active' : ''} href="/insights">
            <BarChart3 size={16} />Impact insights
          </Link>
        </nav>
        <div className="sidefoot">
          Nirmaan Beneficiary 360<br />
          Hackathon MVP <br />
        </div>
      </aside>
      <main className="main">
        <header className="top">
          <div>
            <div className="eyebrow">Nirmaan / {title}</div>
            <h1 className="h1">{title}</h1>
            <div className="muted">{subtitle}</div>
          </div>
          <button
            className="avatar"
            title="Sign out"
            onClick={() => {
              localStorage.removeItem('nirmaan_token');
              localStorage.removeItem('nirmaan_user');
              router.replace('/login');
            }}
          >NA</button>
        </header>
        {children}
      </main>
    </div>
  );
}

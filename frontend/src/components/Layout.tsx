import { useEffect, useState, type ReactNode } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { normalizeRole, useAuth } from "../lib/auth";
import { Badge } from "./ui";

const NAV_BY_ROLE: Record<string, { to: string; label: string; end?: boolean }[]> = {
  admin: [
    { to: "/dashboard/admin", label: "Dashboard", end: true },
    { to: "/admin", label: "Admin console" },
    { to: "/users", label: "User Management" },
    { to: "/projects", label: "Projects & Cohorts" },
    { to: "/merge-requests", label: "Merge Approvals" },
    { to: "/beneficiaries", label: "Beneficiaries" },
    { to: "/geography", label: "Geographical Analysis" },
    { to: "/ingest", label: "Ingest" },
    { to: "/review", label: "Review queue" },
    { to: "/suggestions", label: "Next-stage suggestions" },
    { to: "/campaigns", label: "Campaigns & messages" },
    { to: "/settings", label: "Settings" },
    { to: "/audit", label: "Audit & app logs" },
    { to: "/dashboard/pm", label: "PM View" },
    { to: "/dashboard/field", label: "Field View" },
    { to: "/ocr", label: "OCR verification" },
  ],
  project_manager: [
    { to: "/dashboard/pm", label: "PM Dashboard", end: true },
    { to: "/projects", label: "Projects & Cohorts" },
    { to: "/merge-requests", label: "Merge Approvals" },
    { to: "/beneficiaries", label: "Beneficiaries" },
    { to: "/geography", label: "Geographical Analysis" },
    { to: "/review", label: "Review queue" },
    { to: "/suggestions", label: "Next-stage suggestions" },
    { to: "/ingest", label: "Ingest" },
    { to: "/ocr", label: "OCR verification" },
  ],
  field_operator: [
    { to: "/dashboard/field", label: "Field Dashboard", end: true },
    { to: "/beneficiaries", label: "Assigned Beneficiaries" },
    { to: "/geography", label: "Geographical Analysis" },
  ],
};

function NavIcon({ to }: { to: string }) {
  const cls = "h-4 w-4 shrink-0";
  const path = (d: ReactNode) => (
    <svg className={cls} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.85}>
      {d}
    </svg>
  );

  if (to.startsWith("/dashboard")) {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M3 10.5L12 3l9 7.5V20a1 1 0 01-1 1h-5.5v-6.5h-5V21H4a1 1 0 01-1-1v-9.5z" />);
  }
  if (to === "/admin") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />);
  }
  if (to === "/users") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z" />);
  }
  if (to === "/projects") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z" />);
  }
  if (to === "/merge-requests") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M7 16V4m0 0L3 8m4-4l4 4m6 0v12m0 0l4-4m-4 4l-4-4" />);
  }
  if (to === "/beneficiaries") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197" />);
  }
  if (to === "/geography") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M9 20l-5.447-2.724A1 1 0 013 16.382V5.618a1 1 0 011.447-.894L9 7m0 13l6-3m-6 3V7m6 10l5.447 2.724A1 1 0 0021 18.382V7.618a1 1 0 00-.553-.894L15 4m0 13V4m0 0L9 7" />);
  }
  if (to === "/ingest") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />);
  }
  if (to === "/ocr") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />);
  }
  if (to === "/review") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />);
  }
  if (to === "/suggestions") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z" />);
  }
  if (to === "/campaigns") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8" />);
  }
  if (to === "/settings") {
    return path(<path strokeLinecap="round" strokeLinejoin="round" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />);
  }
  return path(<path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />);
}

function getInitials(name?: string, email?: string) {
  const src = (name || email || "U").trim();
  const parts = src.split(/\s+/);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return src.slice(0, 2).toUpperCase();
}

export default function Layout() {
  const { user, logout } = useAuth();
  const role = normalizeRole(user?.role);
  const nav = NAV_BY_ROLE[role] || NAV_BY_ROLE.field_operator;
  const [menuOpen, setMenuOpen] = useState(false);
  const { pathname } = useLocation();

  const currentNav = nav.find((n) => (n.end ? pathname === n.to : pathname.startsWith(n.to)));

  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenuOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  const initials = getInitials(user?.name, user?.email);

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-[#f4f7fb]">
      {/* Mobile top bar (hidden on desktop md+) */}
      <header className="md:hidden sticky top-0 z-30 flex items-center justify-between bg-gradient-to-r from-emerald-900 to-emerald-800 text-white border-b border-emerald-950/60 px-4 py-3 shadow-md">
        <div className="flex items-center gap-2.5">
          <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-emerald-400 to-teal-500 flex items-center justify-center shadow-sm shadow-emerald-950/40 ring-1 ring-white/20">
            <svg className="h-4 w-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
            </svg>
          </div>
          <div>
            <div className="text-base font-bold text-white leading-tight">Nirmaan One</div>
            <div className="text-[11px] text-emerald-200">Beneficiary lifecycle</div>
          </div>
        </div>
        <button
          type="button"
          className="inline-flex items-center justify-center rounded-lg border border-white/15 bg-white/10 px-2.5 py-1.5 text-sm font-medium text-white hover:bg-white/20 transition"
          onClick={() => setMenuOpen((v) => !v)}
          aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
          aria-expanded={menuOpen}
        >
          <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            {menuOpen ? (
              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
            ) : (
              <path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" />
            )}
          </svg>
        </button>
      </header>

      {/* Mobile backdrop */}
      {menuOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-950/55 backdrop-blur-xs md:hidden"
          onClick={() => setMenuOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 md:w-56 md:static shrink-0 bg-gradient-to-b from-emerald-900 via-emerald-800 to-emerald-950 text-emerald-50 border-r border-emerald-950/70 flex flex-col transform transition-transform duration-200 md:translate-x-0 ${menuOpen ? "translate-x-0" : "-translate-x-full"
          }`}
      >
        <div className="px-4 py-4 border-b border-white/15 flex items-center justify-between">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="h-9 w-9 shrink-0 rounded-xl bg-gradient-to-br from-emerald-400 via-teal-400 to-green-400 flex items-center justify-center shadow-md shadow-emerald-950/50 ring-1 ring-white/25">
              <svg className="h-5 w-5 text-emerald-950" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M5 21c0-6.5 4.5-11 11-11h3v3c0 6.5-4.5 11-11 11H5z" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M5 21c2.5-4 6-7 11-9" />
              </svg>
            </div>
            <div className="min-w-0">
              <div className="text-base font-bold text-white tracking-tight truncate">Nirmaan One</div>
              <div className="text-[11px] text-emerald-200 font-medium truncate">Beneficiary lifecycle</div>
            </div>
          </div>
          <button
            type="button"
            className="md:hidden text-emerald-100 hover:text-white p-1 rounded-lg hover:bg-white/10 transition"
            onClick={() => setMenuOpen(false)}
            aria-label="Close menu"
          >
            ✕
          </button>
        </div>

        <nav className="flex-1 py-3 px-2.5 space-y-0.5 overflow-y-auto">
          {nav.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.end}
              onClick={() => setMenuOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 px-3 py-2.5 md:py-2 rounded-xl text-[13px] transition-all duration-150 ${isActive
                  ? "bg-white text-emerald-900 font-semibold shadow-md shadow-emerald-950/25"
                  : "text-emerald-50/90 hover:bg-white/10 hover:text-white"
                }`
              }
            >
              <NavIcon to={n.to} />
              <span className="truncate">{n.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="p-3 m-2.5 rounded-xl bg-emerald-950/45 border border-emerald-200/15 text-xs text-emerald-100 space-y-2">
          <div className="flex items-center gap-2.5">
            <div className="h-8 w-8 shrink-0 rounded-full bg-gradient-to-br from-emerald-300 to-teal-400 text-emerald-950 font-bold text-xs flex items-center justify-center ring-2 ring-white/20">
              {initials}
            </div>
            <div className="min-w-0 flex-1">
              <div className="truncate font-semibold text-white">{user?.name || user?.email}</div>
              <div className="truncate text-[11px] text-emerald-200/90">{user?.email}</div>
            </div>
          </div>
          <div className="flex items-center justify-between pt-1 border-t border-emerald-200/15">
            <Badge tone={role === "admin" ? "indigo" : role === "project_manager" ? "blue" : "green"}>
              {user?.role_label || role.replace("_", " ")}
            </Badge>
            <button
              className="inline-flex items-center gap-1 text-emerald-100 hover:text-white transition text-xs font-medium py-1 md:py-0 cursor-pointer"
              onClick={logout}
            >
              <span>Sign out</span>
              <svg className="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1" />
              </svg>
            </button>
          </div>
        </div>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        {/* Desktop Top Header Bar */}
        <div className="hidden md:flex sticky top-0 z-20 items-center justify-between bg-white/80 backdrop-blur-md border-b border-slate-200/70 px-6 py-3">
          <div className="flex items-center gap-2.5 text-sm">
            <span className="font-semibold text-slate-800">{currentNav?.label || "Nirmaan One"}</span>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20 px-2 py-0.5 text-[11px] font-medium">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse" />
              Live
            </span>
          </div>
          <div className="flex items-center gap-3">
            <div className="text-right">
              <div className="text-xs font-semibold text-slate-800 leading-tight">{user?.name || user?.email}</div>
              <div className="text-[11px] text-slate-500 leading-tight">{user?.role_label || role.replace("_", " ")}</div>
            </div>
            <div className="h-8 w-8 rounded-full bg-gradient-to-br from-blue-600 to-indigo-600 text-white text-xs font-semibold flex items-center justify-center shadow-xs ring-2 ring-blue-100">
              {initials}
            </div>
          </div>
        </div>

        <main className="flex-1 min-w-0 p-4 md:p-6">
          <div key={pathname} className="animate-page-in">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}

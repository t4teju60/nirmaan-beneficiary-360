import { StrictMode, lazy, Suspense, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "./index.css";
import { AuthProvider, homeRouteForRole, normalizeRole, useAuth } from "./lib/auth";
import Layout from "./components/Layout";
import Login from "./pages/Login";

const Dashboard = lazy(() => import("./pages/Dashboard"));
const AdminDashboard = lazy(() => import("./pages/AdminDashboard"));
const PmDashboard = lazy(() => import("./pages/PmDashboard"));
const FieldDashboard = lazy(() => import("./pages/FieldDashboard"));
const Users = lazy(() => import("./pages/Users"));
const Projects = lazy(() => import("./pages/Projects"));
const MergeRequests = lazy(() => import("./pages/MergeRequests"));
const Beneficiaries = lazy(() => import("./pages/Beneficiaries"));
const Profile = lazy(() => import("./pages/Profile"));
const Ingest = lazy(() => import("./pages/Ingest"));
const OcrList = lazy(() => import("./pages/OcrList"));
const OcrVerify = lazy(() => import("./pages/OcrVerify"));
const ReviewQueue = lazy(() => import("./pages/ReviewQueue"));
const Suggestions = lazy(() => import("./pages/Suggestions"));
const Campaigns = lazy(() => import("./pages/Campaigns"));
const Geography = lazy(() => import("./pages/Geography"));
const Settings = lazy(() => import("./pages/Settings"));
const AuditLog = lazy(() => import("./pages/AuditLog"));

const qc = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1, staleTime: 5_000 } } });

function RequireAuth({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return user ? <>{children}</> : <Navigate to="/login" replace />;
}

function RoleRedirect() {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={homeRouteForRole(user.role)} replace />;
}

function RequireRole({ roles, children }: { roles: string[]; children: ReactNode }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  const r = normalizeRole(user.role);
  if (!roles.includes(r)) {
    return (
      <div className="card p-6 max-w-md mx-auto mt-10 space-y-3 text-center">
        <div className="text-lg font-semibold text-rose-700">403 — Access Denied</div>
        <p className="text-sm text-slate-600">
          Your role ({user.role_label || r}) does not have permission to access this route.
        </p>
        <Link className="btn-primary inline-flex" to={homeRouteForRole(r)}>
          Go to my dashboard
        </Link>
      </div>
    );
  }
  return <>{children}</>;
}

const Loading = () => <div className="p-6 text-slate-400">Loading...</div>;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <BrowserRouter>
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route element={<RequireAuth><Layout /></RequireAuth>}>
                <Route index element={<RoleRedirect />} />
                <Route path="dashboard/admin" element={<RequireRole roles={["admin"]}><Dashboard /></RequireRole>} />
                <Route path="admin" element={<RequireRole roles={["admin"]}><AdminDashboard /></RequireRole>} />
                <Route path="dashboard/pm" element={<RequireRole roles={["project_manager", "admin"]}><PmDashboard /></RequireRole>} />
                <Route path="dashboard/field" element={<RequireRole roles={["field_operator", "admin"]}><FieldDashboard /></RequireRole>} />
                <Route path="users" element={<RequireRole roles={["admin"]}><Users /></RequireRole>} />
                <Route path="projects" element={<RequireRole roles={["admin", "project_manager"]}><Projects /></RequireRole>} />
                <Route path="merge-requests" element={<RequireRole roles={["admin", "project_manager"]}><MergeRequests /></RequireRole>} />
                <Route path="beneficiaries" element={<RequireRole roles={["admin", "project_manager", "field_operator"]}><Beneficiaries /></RequireRole>} />
                <Route path="beneficiaries/:id" element={<RequireRole roles={["admin", "project_manager", "field_operator"]}><Profile /></RequireRole>} />
                <Route path="geography" element={<RequireRole roles={["admin", "project_manager", "field_operator"]}><Geography /></RequireRole>} />
                <Route path="ingest" element={<RequireRole roles={["admin", "project_manager"]}><Ingest /></RequireRole>} />
                <Route path="ocr" element={<RequireRole roles={["admin", "project_manager"]}><OcrList /></RequireRole>} />
                <Route path="ocr/:id" element={<RequireRole roles={["admin", "project_manager"]}><OcrVerify /></RequireRole>} />
                <Route path="review" element={<RequireRole roles={["admin", "project_manager"]}><ReviewQueue /></RequireRole>} />
                <Route path="suggestions" element={<RequireRole roles={["admin", "project_manager"]}><Suggestions /></RequireRole>} />
                <Route path="campaigns" element={<RequireRole roles={["admin"]}><Campaigns /></RequireRole>} />
                <Route path="settings" element={<RequireRole roles={["admin"]}><Settings /></RequireRole>} />
                <Route path="audit" element={<RequireRole roles={["admin"]}><AuditLog /></RequireRole>} />
              </Route>
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);

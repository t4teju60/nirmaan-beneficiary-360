/** Tests for the 3 role dashboards and RBAC management views. */
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import AdminDashboard from "../pages/AdminDashboard";
import PmDashboard from "../pages/PmDashboard";
import FieldDashboard from "../pages/FieldDashboard";
import Users from "../pages/Users";
import Projects from "../pages/Projects";
import MergeRequests from "../pages/MergeRequests";

beforeAll(() => {
  (globalThis as any).ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const path = String(input).split("?")[0];
      const map: Record<string, any> = {
        "/api/dashboard/admin": {
          kpis: { multi_program: 1, open_suggestions: 2, review_queue: 1 },
          summary: {
            total_beneficiaries: 5,
            total_projects: 3,
            total_users: 3,
            users_by_role: { admin: 1, project_manager: 1, field_operator: 1 },
            pending_merge_requests: 1,
            pending_review_queue: 0,
            dropout_rate: 20.0,
            dropped_out_beneficiaries: 1,
          },
          program_funnel: [{ code: "SA", name: "School Adoption", beneficiaries: 2, completed: 1, dropped_out: 1, dropout_rate: 50 }],
          funnel: { flows: { "SA->SD": 1, "SA->IH (direct)": 0, "SA dropped out": 1, "SA still active": 0, "SA completed, not yet in SD": 0, "SD->IH": 0, "SD dropped out": 0, "SD active / completed, not yet in IH": 0 } },
          trend: [{ month: "2025-01", SA: 2, SD: 1, IH: 0 }],
          status: { SA: { active: 1, completed: 1 } },
          recent_app_logs: [{ id: 1, actor: "admin@nirmaan.local", action: "seed", table_name: "projects", record_id: null, created_at: "2025-06-30T10:00:00" }],
          programs: [{ code: "SA", name: "School Adoption" }],
          districts: ["Bengaluru North"],
        },
        "/api/dashboard/pm": {
          kpis: { managed_projects: 2, total_beneficiaries: 3, pending_merge_approvals: 1, dropout_alerts: 1, eligibility_alerts: 1, assigned_field_operators: 1, beneficiaries_added_this_week: 2 },
          projects: [{ id: 1, name: "Bengaluru North School Cohort 2025", program_code: "SA", centre: "Bengaluru North", cohort: "2025-A", beneficiaries: 2 }],
          pending_merge_approvals: [{ id: 1, match_score: 0.95, reason: "Exact phone and DOB match", created_at: "2025-06-30T10:00:00", primary_name: "Asha Kumari", primary_id: 1, duplicate_name: "Asha K", duplicate_id: 4 }],
          funnel_per_project: [{ project_id: 1, project_name: "Bengaluru North School Cohort 2025", total_beneficiaries: 2, active: 1, completed: 1, dropped_out: 0, dropout_rate: 0 }],
          dropout_alerts: [{ beneficiary_id: 2, full_name: "Kiran Gowda", project_name: "Bengaluru North School Cohort 2025", exit_date: "2025-06-15" }],
          eligibility_alerts: [{ id: 1, beneficiary_id: 1, full_name: "Asha Kumari", to_program: "SD", reasons: ["Completed School Adoption"] }],
          assigned_field_operators: [{ user_id: 3, name: "Ravi Field", email: "field@nirmaan.local", project_name: "Bengaluru North School Cohort 2025" }],
        },
        "/api/dashboard/field": {
          kpis: { assigned_projects: 1, total_beneficiaries: 2, entered_today: 1, incomplete_profiles: 0, pending_entries: 1 },
          assigned_projects: [{ id: 1, name: "Bengaluru North School Cohort 2025", program_code: "SA", centre: "Bengaluru North", cohort: "2025-A" }],
          entered_today: [{ id: 1, nirmaan_id: "NOP-000001", full_name: "Asha Kumari", created_at: "2025-06-30T10:00:00" }],
          incomplete_profiles: [],
          pending_entries: [{ id: 4, full_name: "Asha K", reason: "Pending duplicate check by Project Manager" }],
          recent_beneficiaries: [],
        },
        "/api/beneficiaries": { items: [{ id: 1, nirmaan_id: "NOP-000001", full_name: "Asha Kumari", dob: "2007-04-12", gender: "F", phone: "xxxxxx1101", programs: ["SA"] }], total: 1 },
        "/api/users": { items: [{ id: 1, name: "System Admin", email: "admin@nirmaan.local", role: "admin", role_label: "Admin", created_at: "2025-06-30T10:00:00" }] },
        "/api/projects": { items: [{ id: 1, name: "Bengaluru North School Cohort 2025", program_code: "SA", centre: "Bengaluru North", cohort: "2025-A", status: "active", beneficiary_count: 2, assignments: [] }], programs: [{ code: "SA", name: "School Adoption" }], field_operators: [] },
        "/api/merge-requests": { items: [], total: 0, counts: { pending: 0, approved: 0, rejected: 0 } },
      };
      return new Response(JSON.stringify(map[path] ?? { items: [], total: 0 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
});

function renderPage(el: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Role dashboards and RBAC pages", () => {
  it("renders AdminDashboard", async () => {
    renderPage(<AdminDashboard />);
    await waitFor(() => expect(screen.getByText(/Admin Dashboard/)).toBeInTheDocument());
    expect(screen.getByText(/Pending merge requests/)).toBeInTheDocument();
  });

  it("renders PmDashboard", async () => {
    renderPage(<PmDashboard />);
    await waitFor(() => expect(screen.getByText(/Project Manager Dashboard/)).toBeInTheDocument());
    expect(screen.getAllByText(/Pending merge approvals/).length).toBeGreaterThan(0);
  });

  it("renders FieldDashboard", async () => {
    renderPage(<FieldDashboard />);
    await waitFor(() => expect(screen.getByText(/Field Operator Dashboard/)).toBeInTheDocument());
    expect(screen.getByText(/Quick add beneficiary/)).toBeInTheDocument();
  });

  it("renders Users, Projects, and MergeRequests", async () => {
    renderPage(<Users />);
    await waitFor(() => expect(screen.getByText(/User & Role Management/)).toBeInTheDocument());
    renderPage(<Projects />);
    await waitFor(() => expect(screen.getByText(/Projects & Field Assignments/)).toBeInTheDocument());
    renderPage(<MergeRequests />);
    await waitFor(() => expect(screen.getByText(/Merge Approvals/)).toBeInTheDocument());
  });
});


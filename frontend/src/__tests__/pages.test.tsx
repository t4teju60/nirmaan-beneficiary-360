/** Smoke test: every page renders against real API responses captured from the seeded demo (synthetic data). */
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactElement } from "react";
import fixtures from "./fixtures/api.json";
import Dashboard from "../pages/Dashboard";
import Beneficiaries from "../pages/Beneficiaries";
import Profile from "../pages/Profile";
import ReviewQueue from "../pages/ReviewQueue";
import Suggestions from "../pages/Suggestions";
import Campaigns from "../pages/Campaigns";
import Ingest from "../pages/Ingest";
import OcrList from "../pages/OcrList";
import Settings from "../pages/Settings";
import AuditLog from "../pages/AuditLog";

const F = fixtures as Record<string, any>;

beforeAll(() => {
  // Recharts' ResponsiveContainer needs ResizeObserver
  (globalThis as any).ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
  vi.stubGlobal("fetch", vi.fn(async (input: string) => {
    const path = String(input).split("?")[0];
    const body = F[path] ?? (path.startsWith("/api/review-queue/") ? F[`/api/review-queue/${F.__review_first}`] : { items: [], total: 0 });
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});

function renderAt(path: string, route: string, el: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false } } });
  const errors: unknown[] = [];
  const spy = vi.spyOn(console, "error").mockImplementation((...a) => { errors.push(a); });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}><Routes><Route path={route} element={el} /></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
  return { errors, restore: () => spy.mockRestore() };
}

const CASES: [string, string, string, ReactElement, RegExp][] = [
  ["dashboard", "/", "/", <Dashboard />, /The journey/],
  ["beneficiaries", "/beneficiaries", "/beneficiaries", <Beneficiaries />, /NOP-\d+/],
  ["profile", "/beneficiaries/12", "/beneficiaries/:id", <Profile />, /Journey across programs/],
  ["review", "/review", "/review", <ReviewQueue />, /Evidence/],
  ["suggestions", "/suggestions", "/suggestions", <Suggestions />, /Next-stage suggestions/],
  ["campaigns", "/campaigns", "/campaigns", <Campaigns />, /Opt-out list/],
  ["ingest", "/ingest", "/ingest", <Ingest />, /Choose portal and file/],
  ["ocr", "/ocr", "/ocr", <OcrList />, /Upload scans/],
  ["settings rules", "/settings?tab=rules", "/settings", <Settings />, /Test against beneficiary/],
  ["settings matching", "/settings?tab=matching", "/settings", <Settings />, /Evidence weights/],
  ["settings templates", "/settings?tab=templates", "/settings", <Settings />, /Variables/],
  ["audit", "/audit", "/audit", <AuditLog />, /Audit log/],
];

describe.each(CASES)("page %s", (_name, path, route, el, expected) => {
  it("renders data without runtime errors", async () => {
    const { errors, restore } = renderAt(path, route, el);
    await waitFor(() => expect(screen.getAllByText(expected).length).toBeGreaterThan(0), { timeout: 3000 });
    restore();
    const real = errors.filter((e) => !/width\(0\) and height\(0\)|act\(|ResponsiveContainer|not wrapped/.test(String((e as unknown[])[0])));
    expect(real).toEqual([]);
  });
});

it("shows an enrollment status pie chart on the dashboard", async () => {
  const { restore } = renderAt("/", "/", <Dashboard />);
  await waitFor(() => expect(screen.getByRole("img", { name: /Enrollment status distribution/ })).toBeInTheDocument());
  restore();
});

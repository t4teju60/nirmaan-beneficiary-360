/** Tests for /geography: India choropleth rendering, hover/click, filters, Gap mode, Compare mode, and Reset View. */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import geojsonRaw from "../assets/india_states.geojson?raw";
import { projectIndiaGeoJson, type GeoFeatureCollection } from "../lib/geo";
import Geography from "../pages/Geography";

const STATES_RESP = {
  states: [
    {
      state: "Karnataka",
      total_beneficiaries: 2304,
      by_program: { school_adoption: 1470, skill_development: 838, impact_hiring: 578 },
      active_projects: 4,
      schools_adopted: 326,
      milestones_completed: 3251,
      districts_covered: 11,
      transition_rate: 21.5,
      gap_metrics: { zero_project_districts: 27, low_milestone_pct: 15.0, low_coverage_pct: 64.5 },
    },
    {
      state: "Telangana",
      total_beneficiaries: 113,
      by_program: { school_adoption: 62, skill_development: 56, impact_hiring: 29 },
      active_projects: 12,
      schools_adopted: 37,
      milestones_completed: 174,
      districts_covered: 9,
      transition_rate: 23.9,
      gap_metrics: { zero_project_districts: 3, low_milestone_pct: 18.0, low_coverage_pct: 0.0 },
    },
  ],
  india_totals: {
    state: "India",
    total_beneficiaries: 2417,
    by_program: { school_adoption: 1532, skill_development: 894, impact_hiring: 607 },
    active_projects: 16,
    schools_adopted: 363,
    milestones_completed: 3425,
    districts_covered: 20,
    transition_rate: 21.7,
    states_covered: 2,
    has_district_data: true,
    top_districts: [{ district: "Bengaluru Urban", beneficiaries: 740, active_projects: 2, milestones_completed: 900 }],
    bottom_districts: [{ district: "Khammam", beneficiaries: 6, active_projects: 0, milestones_completed: 8 }],
    projects: [{ name: "Bengaluru North School Cohort 2025", program: "SA", program_name: "School Adoption", status: "active", beneficiaries: 2 }],
    gaps: [{ title: "Districts with zero active projects", detail: "30 district(s) lack an active project presence.", severity: "high", metric: "zero_projects", value: 30 }],
    suggested_next_districts: [{ district: "Khammam", reason: "6 beneficiaries present with 0 active projects", beneficiaries: 6, active_projects: 0 }],
    gap_metrics: { zero_project_districts: 30, low_milestone_pct: 15.2, low_coverage_pct: 0.0 },
  },
  aliases: {
    karnataka: "Karnataka",
    telangana: "Telangana",
    orissa: "Odisha",
    odisha: "Odisha",
    uttaranchal: "Uttarakhand",
    uttarakhand: "Uttarakhand",
    "andaman and nicobar islands": "Andaman and Nicobar Islands",
    "andhra pradesh": "Andhra Pradesh",
    "arunachal pradesh": "Arunachal Pradesh",
    assam: "Assam",
    bihar: "Bihar",
    chandigarh: "Chandigarh",
    chhattisgarh: "Chhattisgarh",
    "dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    delhi: "Delhi",
    goa: "Goa",
    gujarat: "Gujarat",
    haryana: "Haryana",
    "himachal pradesh": "Himachal Pradesh",
    "jammu and kashmir": "Jammu and Kashmir",
    jharkhand: "Jharkhand",
    kerala: "Kerala",
    lakshadweep: "Lakshadweep",
    "madhya pradesh": "Madhya Pradesh",
    maharashtra: "Maharashtra",
    manipur: "Manipur",
    meghalaya: "Meghalaya",
    mizoram: "Mizoram",
    nagaland: "Nagaland",
    puducherry: "Puducherry",
    punjab: "Punjab",
    rajasthan: "Rajasthan",
    sikkim: "Sikkim",
    "tamil nadu": "Tamil Nadu",
    tripura: "Tripura",
    "uttar pradesh": "Uttar Pradesh",
    "west bengal": "West Bengal",
  },
  filters: { program: null, time_range: "all" },
};

const TELANGANA_DETAIL = {
  ...STATES_RESP.states[1],
  has_district_data: true,
  top_districts: [{ district: "Warangal", beneficiaries: 18, active_projects: 2, milestones_completed: 28 }],
  bottom_districts: [{ district: "Khammam", beneficiaries: 6, active_projects: 0, milestones_completed: 8 }],
  projects: [{ name: "TS-SD-24", program: "SD", program_name: "Skill Development", status: "active", beneficiaries: 10 }],
  gaps: [{ title: "Districts with zero active projects", detail: "3 district(s) lack an active project presence.", severity: "high", metric: "zero_projects", value: 3 }],
  suggested_next_districts: [{ district: "Khammam", reason: "6 beneficiaries present with 0 active projects", beneficiaries: 6, active_projects: 0 }],
};

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = String(input);
      const path = url.split("?")[0];
      if (path === "/api/geo/states/Telangana") {
        return new Response(JSON.stringify(TELANGANA_DETAIL), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (path.startsWith("/api/geo/states/")) {
        const st = decodeURIComponent(path.replace("/api/geo/states/", ""));
        const base = STATES_RESP.states.find((s) => s.state === st) || {
          ...STATES_RESP.states[0],
          state: st,
          total_beneficiaries: 0,
        };
        return new Response(
          JSON.stringify({
            ...base,
            has_district_data: base.total_beneficiaries > 0,
            top_districts: [],
            bottom_districts: [],
            projects: [],
            gaps: [],
            suggested_next_districts: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify(STATES_RESP), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
});

function wrap(el: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Geography page", () => {
  it("renders India map, India totals, hover tooltip, state selection, Gap mode, Compare mode, and Reset View", async () => {
    wrap(<Geography />);

    await waitFor(() => expect(screen.getByText("India Totals")).toBeInTheDocument());
    expect(screen.getByText("2,417")).toBeInTheDocument();
    expect(screen.getByLabelText("India states choropleth map")).toBeInTheDocument();

    // Hover on Telangana shows tooltip with value and rank
    const tsPath = document.querySelector('path[data-state="Telangana"]')!;
    expect(tsPath).toBeTruthy();
    fireEvent.mouseEnter(tsPath, { clientX: 120, clientY: 160 });
    expect(screen.getByRole("tooltip")).toHaveTextContent("Telangana");
    expect(screen.getByRole("tooltip")).toHaveTextContent("Rank #2 of 2");

    // Click Telangana updates details panel
    fireEvent.click(tsPath);
    await waitFor(() => expect(screen.getByRole("heading", { name: "Telangana" })).toBeInTheDocument());
    expect(screen.getByText("113")).toBeInTheDocument();

    // Districts and Projects tabs
    fireEvent.click(screen.getByRole("tab", { name: "Districts" }));
    expect(screen.getByText("Warangal")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Projects" }));
    expect(screen.getByText("TS-SD-24")).toBeInTheDocument();

    // Switch back to Overview and toggle Gap mode
    fireEvent.click(screen.getByRole("tab", { name: "Overview" }));
    fireEvent.click(screen.getByRole("button", { name: "Gap" }));
    expect(screen.getByText("Top Gaps — Telangana")).toBeInTheDocument();
    expect(screen.getByText("Suggested Next Districts")).toBeInTheDocument();

    // Enable Compare mode with Karnataka
    fireEvent.click(screen.getByRole("button", { name: "Compare" }));
    fireEvent.change(screen.getByLabelText("Second state to compare"), { target: { value: "Karnataka" } });
    expect(screen.getByText("State Comparison")).toBeInTheDocument();
    expect(screen.getByText("2,304")).toBeInTheDocument();

    // Reset View returns to India totals
    fireEvent.click(screen.getByRole("button", { name: "Reset View" }));
    await waitFor(() => expect(screen.getByText("India Totals")).toBeInTheDocument());
  });

  it("projects India GeoJSON with full vertical and horizontal aspect ratio", () => {
    const fc = JSON.parse(geojsonRaw) as GeoFeatureCollection;
    const { shapes, width, height } = projectIndiaGeoJson(fc, STATES_RESP.aliases);
    expect(shapes.length).toBe(36);
    const ys = shapes.map((s) => s.centroid[1]);
    const xs = shapes.map((s) => s.centroid[0]);
    const ySpan = Math.max(...ys) - Math.min(...ys);
    const xSpan = Math.max(...xs) - Math.min(...xs);
    expect(ySpan).toBeGreaterThan(height * 0.55);
    expect(xSpan).toBeGreaterThan(width * 0.45);
  });
});


/** "Add person" form (incl. people in no program) and the "Bulk upload" dialog. */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import { AddPersonButton, BulkUploadButton } from "../components/AddData";

const calls: { path: string; body: any }[] = [];

beforeEach(() => {
  calls.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const path = String(input).split("?")[0];
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    calls.push({ path, body });
    const map: Record<string, any> = {
      "/api/ingest/manual/check": { matches: [{ beneficiary_id: 7, full_name: "Shruthi Hegde", nirmaan_id: "NOP-000007", dob: "2006-07-11", district: "Uttara Kannada", score: 12, decision: "auto", evidence: [] }], warnings: [] },
      "/api/ingest/manual": { job_id: 1, beneficiary_id: 9, match_status: "new_master", warnings: [] },
      "/api/portals": [{ id: 4, code: "DIRECT", name: "Direct entry", field_schema: { fields: [{ name: "full_name", label: "Full name" }] } },
                       { id: 1, code: "SCHOOL", name: "School Portal", field_schema: { fields: [{ name: "full_name", label: "Student Name" }] } }],
    };
    return new Response(JSON.stringify(map[path] ?? {}), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});

function wrap(el: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter>{el}</MemoryRouter></QueryClientProvider>);
}

it("adds a person who is not in any program, showing likely matches while typing", async () => {
  wrap(<AddPersonButton />);
  fireEvent.click(screen.getByText("+ Add person"));
  expect(screen.getByText("Not in a program yet")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Full name *"), { target: { value: "Shruti Hegde" } });
  fireEvent.change(screen.getByLabelText("Date of birth"), { target: { value: "11/07/2006" } });
  await waitFor(() => expect(screen.getByText("Shruthi Hegde")).toBeInTheDocument(), { timeout: 3000 });
  expect(screen.queryByLabelText("Start date")).toBeNull(); // no enrollment fields without a program
  fireEvent.click(screen.getByText("Save person"));
  await waitFor(() => expect(screen.getByText(/Added as a new person/)).toBeInTheDocument());
  const save = calls.find((c) => c.path === "/api/ingest/manual");
  expect(save?.body).toEqual({ portal_code: "DIRECT", fields: { full_name: "Shruti Hegde", dob: "11/07/2006" } });
});

it("asks for enrollment details when a program is chosen", async () => {
  wrap(<AddPersonButton />);
  fireEvent.click(screen.getByText("+ Add person"));
  fireEvent.click(screen.getByText("Skill Development"));
  expect(screen.getByLabelText("Start date")).toBeInTheDocument();
});

it("opens the bulk upload dialog with program choice and a template", async () => {
  wrap(<BulkUploadButton />);
  fireEvent.click(screen.getByText("Bulk upload"));
  expect(screen.getByText("Choose a CSV or Excel file")).toBeInTheDocument();
  expect(screen.getByText("Continue")).toBeDisabled();
  const file = new File(["Student Name\nAsha\n"], "people.csv", { type: "text/csv" });
  fireEvent.change(screen.getByLabelText("Spreadsheet file"), { target: { files: [file] } });
  expect(screen.getByText("people.csv")).toBeInTheDocument();
  expect(screen.getByText("Continue")).toBeEnabled();
});

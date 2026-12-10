import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import Layout from "../components/Layout";
import { AuthProvider } from "../lib/auth";
import { Pagination, StatusBadge, fmtDate } from "../components/ui";
import { qs } from "../lib/api";

describe("ui helpers", () => {
  it("formats dates in Indian style", () => {
    expect(fmtDate("2024-03-05")).toMatch(/05 Mar 2024/);
    expect(fmtDate(null)).toBe("-");
  });

  it("renders status badges with readable text", () => {
    render(<StatusBadge status="dropped_out" />);
    expect(screen.getByText("dropped out")).toBeInTheDocument();
  });

  it("paginates and disables at the edges", () => {
    const onPage = vi.fn();
    render(<Pagination page={1} pageSize={25} total={60} onPage={onPage} />);
    expect(screen.getByText("1-25 of 60")).toBeInTheDocument();
    expect(screen.getByText("Previous")).toBeDisabled();
    fireEvent.click(screen.getByText("Next"));
    expect(onPage).toHaveBeenCalledWith(2);
  });

  it("builds query strings and skips empty values", () => {
    expect(qs({ a: 1, b: "", c: undefined, d: ["x", "y"] })).toBe("?a=1&d=x&d=y");
    expect(qs({})).toBe("");
  });

  it("toggles mobile drawer in Layout without altering desktop sidebar classes", () => {
    localStorage.setItem("nirmaan_token", "tok");
    localStorage.setItem("nirmaan_user", JSON.stringify({ id: 1, email: "admin@nirmaan.local", role: "admin" }));
    const { container } = render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/dashboard/admin"]}>
          <Routes>
            <Route element={<Layout />}>
              <Route path="dashboard/admin" element={<div>Admin content</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthProvider>,
    );
    const toggle = screen.getByRole("button", { name: /open navigation menu/i });
    const aside = container.querySelector("aside")!;
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(aside.className).toContain("-translate-x-full");
    expect(aside.className).toContain("md:translate-x-0");
    expect(aside.className).toContain("md:static");
    expect(aside.className).toContain("md:w-56");

    fireEvent.click(toggle);
    expect(screen.getByRole("button", { name: /close navigation menu/i })).toHaveAttribute("aria-expanded", "true");
    expect(aside.className).toContain("translate-x-0");

    fireEvent.click(screen.getByRole("button", { name: /close menu/i }));
    expect(aside.className).toContain("-translate-x-full");
    localStorage.clear();
  });
});

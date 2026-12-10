import { createContext, useContext, useState, type ReactNode } from "react";
import { api, getToken, setToken } from "./api";

export type User = {
  id: number;
  name?: string;
  email: string;
  role: string;
  role_label?: string;
  dashboard_path?: string;
  assigned_projects?: { id: number; name: string; centre: string; cohort: string }[];
};

export function normalizeRole(role?: string | null): string {
  if (!role) return "";
  const k = role.trim().toLowerCase().replace(/-/g, "_");
  if (k === "admin") return "admin";
  if (k === "project_manager" || k === "project manager" || k === "pm") return "project_manager";
  if (k === "field_operator" || k === "field operator" || k === "field") return "field_operator";
  return k;
}

export function homeRouteForRole(role?: string | null): string {
  const r = normalizeRole(role);
  if (r === "admin") return "/dashboard/admin";
  if (r === "project_manager") return "/dashboard/pm";
  if (r === "field_operator") return "/dashboard/field";
  return "/login";
}

type AuthCtx = {
  user: User | null;
  login: (email: string, password: string) => Promise<User>;
  logout: () => void;
};

const Ctx = createContext<AuthCtx | null>(null);
const USER_KEY = "nirmaan_user";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(() => {
    const raw = localStorage.getItem(USER_KEY);
    return raw && getToken() ? (JSON.parse(raw) as User) : null;
  });

  async function login(email: string, password: string): Promise<User> {
    const res = await api<{ access_token: string; user: User }>("/api/auth/login", { body: { email, password } });
    setToken(res.access_token);
    localStorage.setItem(USER_KEY, JSON.stringify(res.user));
    setUser(res.user);
    return res.user;
  }

  function logout() {
    setToken(null);
    localStorage.removeItem(USER_KEY);
    setUser(null);
  }

  return <Ctx.Provider value={{ user, login, logout }}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth outside AuthProvider");
  return c;
}

export function useOptionalAuth(): AuthCtx {
  const c = useContext(Ctx);
  return (
    c ?? {
      user: null,
      login: async () => ({ id: 0, email: "", role: "" }),
      logout: () => {},
    }
  );
}

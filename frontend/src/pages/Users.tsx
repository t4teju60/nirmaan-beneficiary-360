import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Avatar, Badge, Card, Empty, ErrorBox, Spinner, fmtDateTime } from "../components/ui";

const ROLES = [
  { value: "admin", label: "Admin" },
  { value: "project_manager", label: "Project Manager" },
  { value: "field_operator", label: "Field Operator" },
];

export default function Users() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["users"], queryFn: () => api<any>("/api/users") });
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("field_operator");

  const create = useMutation({
    mutationFn: () => api("/api/users", { method: "POST", body: { name, email, password, role } }),
    onSuccess: () => {
      setName("");
      setEmail("");
      setPassword("");
      qc.invalidateQueries({ queryKey: ["users"] });
    },
  });

  const changeRole = useMutation({
    mutationFn: ({ id, role }: { id: number; role: string }) =>
      api(`/api/users/${id}`, { method: "PATCH", body: { role } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
  });

  const remove = useMutation({
    mutationFn: (id: number) => api(`/api/users/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    create.mutate();
  }

  return (
    <div className="space-y-4">
      <h1 className="h1">User & Role Management</h1>

      <Card title="Create User">
        <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-5 gap-3 items-end">
          <div>
            <label className="label">Name</label>
            <input className="input" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Full name" />
          </div>
          <div>
            <label className="label">Email</label>
            <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="user@nirmaan.local" />
          </div>
          <div>
            <label className="label">Password</label>
            <input className="input" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="min 4 chars" />
          </div>
          <div>
            <label className="label">Role</label>
            <select className="input" value={role} onChange={(e) => setRole(e.target.value)}>
              {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
          </div>
          <button className="btn-primary justify-center" disabled={create.isPending}>
            {create.isPending ? "Creating..." : "Add User"}
          </button>
        </form>
        <div className="mt-2"><ErrorBox error={create.error || changeRole.error || remove.error} /></div>
      </Card>

      <Card title="All Users">
        {q.isLoading ? (
          <Spinner />
        ) : !q.data?.items?.length ? (
          <Empty>No users found.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr><th className="th">ID</th><th className="th">Name</th><th className="th">Email</th><th className="th">Role</th><th className="th">Created</th><th className="th"></th></tr>
              </thead>
              <tbody>
                {q.data.items.map((u: any) => (
                  <tr key={u.id}>
                    <td className="td text-slate-400 font-mono text-xs">{u.id}</td>
                    <td className="td font-medium">
                      <div className="flex items-center gap-2.5">
                        <Avatar name={u.name || u.email} seed={u.id} />
                        <span className="text-slate-900">{u.name}</span>
                      </div>
                    </td>
                    <td className="td font-mono text-xs text-slate-600">{u.email}</td>
                    <td className="td">
                      <select
                        className="input w-36 md:w-44"
                        value={u.role}
                        onChange={(e) => changeRole.mutate({ id: u.id, role: e.target.value })}
                        aria-label={`Role for ${u.email}`}
                      >
                        {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                      </select>
                    </td>
                    <td className="td text-xs text-slate-500 whitespace-nowrap">{fmtDateTime(u.created_at)}</td>
                    <td className="td text-right whitespace-nowrap">
                      <Badge tone={u.role === "admin" ? "indigo" : u.role === "project_manager" ? "blue" : "green"}>{u.role_label}</Badge>
                      <button className="ml-3 rounded-md px-2 py-1 text-xs font-medium text-rose-600 hover:bg-rose-50 transition cursor-pointer" onClick={() => remove.mutate(u.id)}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}


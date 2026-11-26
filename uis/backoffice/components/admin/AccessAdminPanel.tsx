"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Select";
import {
  assignUserAccess,
  fetchAdminDepartments,
  fetchAdminRoles,
  fetchAdminUsers,
  type DepartmentCatalogEntry,
  type RoleCatalogEntry,
} from "@/lib/services/adminAccessApi";
import { HealthcoreApiError } from "@/lib/services/healthcoreClient";
import {
  ALL_DEPARTMENTS,
  ALL_ROLES,
  DEPARTMENT_LABELS,
  ROLE_LABELS,
} from "@/lib/access";
import type { Department, UserPublic, UserRole } from "@/types/auth";

const ROLE_OPTIONS = ALL_ROLES.map((role) => ({
  value: role,
  label: ROLE_LABELS[role],
}));

const DEPARTMENT_OPTIONS = [
  { value: "", label: "— none —" },
  ...ALL_DEPARTMENTS.map((dept) => ({
    value: dept,
    label: DEPARTMENT_LABELS[dept],
  })),
];

export function AccessAdminPanel() {
  const [roles, setRoles] = useState<RoleCatalogEntry[]>([]);
  const [departments, setDepartments] = useState<DepartmentCatalogEntry[]>([]);
  const [users, setUsers] = useState<UserPublic[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [savingId, setSavingId] = useState<number | null>(null);
  const [drafts, setDrafts] = useState<
    Record<number, { role: UserRole; department: string }>
  >({});

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [roleRows, deptRows, userRows] = await Promise.all([
        fetchAdminRoles(),
        fetchAdminDepartments(),
        fetchAdminUsers(),
      ]);
      setRoles(roleRows);
      setDepartments(deptRows);
      setUsers(userRows);
      const next: Record<number, { role: UserRole; department: string }> = {};
      for (const user of userRows) {
        next[user.id] = {
          role: (user.role as UserRole) || "employee",
          department: (user.department as string) || "",
        };
      }
      setDrafts(next);
    } catch (err) {
      setError(
        err instanceof HealthcoreApiError
          ? err.message
          : "Could not load access administration data.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function saveUser(userId: number) {
    const draft = drafts[userId];
    if (!draft) return;
    setSavingId(userId);
    setError(null);
    setInfo(null);
    try {
      const body =
        draft.department === ""
          ? { role: draft.role, clear_department: true as const }
          : {
              role: draft.role,
              department: draft.department as Department,
            };
      const updated = await assignUserAccess(userId, body);
      setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
      setInfo(
        `Updated user #${userId}: role and department saved independently.`,
      );
    } catch (err) {
      setError(
        err instanceof HealthcoreApiError
          ? err.message
          : "Could not save assignment.",
      );
    } finally {
      setSavingId(null);
    }
  }

  if (loading) {
    return (
      <p className="text-sm text-slate-500 dark:text-slate-400">
        Loading roles and departments…
      </p>
    );
  }

  if (error && users.length === 0) {
    return (
      <p className="text-sm text-red-600 dark:text-red-400" role="alert">
        {error}
      </p>
    );
  }

  return (
    <div className="space-y-8">
      {error ? (
        <p className="text-sm text-red-600 dark:text-red-400" role="alert">
          {error}
        </p>
      ) : null}
      {info ? (
        <p
          className="text-sm text-emerald-700 dark:text-emerald-300"
          role="status"
        >
          {info}
        </p>
      ) : null}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-50">
          Roles (capability axis)
        </h2>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Empleado, Supervisor, and Admin — hierarchy of what someone may do.
          Changing a role never rewrites their department.
        </p>
        <ul className="grid gap-3 md:grid-cols-3">
          {roles.map((role) => (
            <li
              key={role.id}
              className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-900"
            >
              <p className="font-semibold text-slate-900 dark:text-slate-50">
                {role.label}{" "}
                <span className="text-xs font-normal text-slate-500">
                  ({role.id})
                </span>
              </p>
              <p className="mt-1 text-xs text-slate-500">Rank {role.rank}</p>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-slate-600 dark:text-slate-300">
                {role.capabilities.map((cap) => (
                  <li key={cap}>{cap}</li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-50">
          Departments (data-scope axis)
        </h2>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Official HealthCore areas from the company briefing. Department decides
          which modules’ data concern the person — not their action capabilities.
        </p>
        <ul className="grid gap-3 sm:grid-cols-2">
          {departments.map((dept) => (
            <li
              key={dept.id}
              className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-900"
            >
              <p className="font-semibold text-slate-900 dark:text-slate-50">
                {dept.label}
              </p>
              <p className="text-xs text-slate-500">{dept.id}</p>
              <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">
                Modules:{" "}
                {dept.modules.length > 0 ? dept.modules.join(", ") : "—"}
              </p>
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-50">
          User assignments
        </h2>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Assign role and department separately. An Operations Supervisor and a
          Finance Supervisor share Supervisor capabilities but not the same data.
        </p>
        <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-700">
          <table className="min-w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500 dark:bg-slate-800 dark:text-slate-400">
              <tr>
                <th className="px-3 py-2">User</th>
                <th className="px-3 py-2">Role</th>
                <th className="px-3 py-2">Department</th>
                <th className="px-3 py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => {
                const draft = drafts[user.id] ?? {
                  role: "employee" as UserRole,
                  department: "",
                };
                return (
                  <tr
                    key={user.id}
                    className="border-t border-slate-100 dark:border-slate-800"
                  >
                    <td className="px-3 py-2 align-top">
                      <p className="font-medium text-slate-900 dark:text-slate-50">
                        {user.email}
                      </p>
                      <p className="text-xs text-slate-500">id {user.id}</p>
                    </td>
                    <td className="px-3 py-2 align-top">
                      <Select
                        label={`Role for ${user.email}`}
                        name={`role-${user.id}`}
                        options={ROLE_OPTIONS}
                        value={draft.role}
                        onChange={(event) =>
                          setDrafts((prev) => ({
                            ...prev,
                            [user.id]: {
                              ...draft,
                              role: event.target.value as UserRole,
                            },
                          }))
                        }
                      />
                    </td>
                    <td className="px-3 py-2 align-top">
                      <Select
                        label={`Department for ${user.email}`}
                        name={`department-${user.id}`}
                        options={DEPARTMENT_OPTIONS}
                        value={draft.department}
                        onChange={(event) =>
                          setDrafts((prev) => ({
                            ...prev,
                            [user.id]: {
                              ...draft,
                              department: event.target.value,
                            },
                          }))
                        }
                      />
                    </td>
                    <td className="px-3 py-2 align-top">
                      <Button
                        variant="secondary"
                        disabled={savingId === user.id}
                        onClick={() => void saveUser(user.id)}
                      >
                        {savingId === user.id ? "Saving…" : "Save"}
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

import { healthcoreRequest } from "@/lib/services/healthcoreClient";
import type { Department, UserPublic, UserRole } from "@/types/auth";

export interface RoleCatalogEntry {
  id: UserRole | string;
  label: string;
  rank: number;
  capabilities: string[];
}

export interface DepartmentCatalogEntry {
  id: Department | string;
  label: string;
  modules: string[];
}

export function fetchAdminRoles(): Promise<RoleCatalogEntry[]> {
  return healthcoreRequest<RoleCatalogEntry[]>("/admin/access/roles");
}

export function fetchAdminDepartments(): Promise<DepartmentCatalogEntry[]> {
  return healthcoreRequest<DepartmentCatalogEntry[]>("/admin/access/departments");
}

export function fetchAdminUsers(): Promise<UserPublic[]> {
  return healthcoreRequest<UserPublic[]>("/admin/access/users");
}

export function assignUserAccess(
  userId: number,
  body: {
    role?: UserRole;
    department?: Department;
    clear_department?: boolean;
  },
): Promise<UserPublic> {
  return healthcoreRequest<UserPublic>(`/admin/access/users/${userId}`, {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

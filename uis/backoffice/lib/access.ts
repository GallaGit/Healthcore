import type { Department, UserRole } from "@/types/auth";

/** Official HealthCore department labels (CONTEXT.md). */
export const DEPARTMENT_LABELS: Record<Department, string> = {
  clinical_operations: "Operaciones Clínicas",
  patient_access: "Experiencia del Paciente y Acceso",
  revenue_finance: "Ciclo de Ingresos y Facturación",
  compliance: "Cumplimiento y Gobierno del Dato",
  people: "Personas y Fuerza Laboral",
  technology: "Tecnología",
  executive: "Dirección Ejecutiva",
};

export const ROLE_LABELS: Record<UserRole, string> = {
  employee: "Empleado",
  supervisor: "Supervisor",
  admin: "Admin",
};

const ROLE_RANK: Record<string, number> = {
  employee: 1,
  user: 1,
  supervisor: 2,
  manager: 2,
  admin: 3,
};

export function normalizeRole(role: string | undefined | null): UserRole {
  const key = String(role || "employee").toLowerCase();
  if (key === "admin") return "admin";
  if (key === "supervisor" || key === "manager") return "supervisor";
  return "employee";
}

export function roleAtLeast(
  role: string | undefined | null,
  minimum: UserRole,
): boolean {
  const current = ROLE_RANK[String(role || "employee").toLowerCase()] ?? 1;
  return current >= ROLE_RANK[minimum];
}

export function canMutateModules(role: string | undefined | null): boolean {
  return roleAtLeast(role, "supervisor");
}

export function isAdminRole(role: string | undefined | null): boolean {
  return normalizeRole(role) === "admin";
}

export const ALL_DEPARTMENTS = Object.keys(DEPARTMENT_LABELS) as Department[];
export const ALL_ROLES: UserRole[] = ["employee", "supervisor", "admin"];

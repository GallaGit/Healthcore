import type { LucideIcon } from "lucide-react";
import {
  Activity,
  BarChart3,
  BookOpen,
  Boxes,
  FileText,
  LayoutDashboard,
  Shield,
  Siren,
  Truck,
  Users,
} from "lucide-react";

export interface NavLinkItem {
  href: string;
  label: string;
  icon?: LucideIcon;
}

export interface NavGroup {
  id: string;
  label: string;
  /** When set and items is empty/omitted, the group label itself is a link. */
  href?: string;
  icon: LucideIcon;
  items: NavLinkItem[];
  /** One-line summary shown on the dashboard module grid. */
  description?: string;
}

export const DASHBOARD_HREF = "/" as const;

export const DASHBOARD_ICON = LayoutDashboard;

export const WORK_NAV_GROUPS: NavGroup[] = [
  {
    id: "incidents",
    description: "Register, triage, and resolve incidents across clinics.",
    label: "Incidents",
    icon: Siren,
    items: [
      { href: "/incidents", label: "List" },
      { href: "/incidents/new", label: "New incident" },
      { href: "/incidents/summary", label: "Summary" },
      { href: "/incidents/analyze", label: "Analyze CSV" },
    ],
  },
  {
    id: "suppliers",
    description: "Supplier directory, rates, contracts, and status.",
    label: "Suppliers",
    href: "/suppliers",
    icon: Truck,
    items: [],
  },
  {
    id: "inventory",
    description: "Medical supplies stock, deliveries, and consumption.",
    label: "Inventory",
    icon: Boxes,
    items: [
      { href: "/inventory/products", label: "Supplies" },
      { href: "/inventory/orders/inbound", label: "Log delivery" },
      { href: "/inventory/orders/outbound", label: "Log usage" },
      { href: "/inventory/orders", label: "Order history" },
    ],
  },
  {
    id: "reporting",
    description: "Monthly clinic supply performance KPIs.",
    label: "Reporting",
    href: "/reporting",
    icon: BarChart3,
    items: [],
  },
  {
    id: "telemetry",
    description: "Platform events, error rates, and latency.",
    label: "Telemetry",
    href: "/telemetry",
    icon: Activity,
    items: [],
  },
  {
    id: "knowledge",
    description: "Ask the internal knowledge assistant.",
    label: "Knowledge",
    href: "/knowledge",
    icon: BookOpen,
    items: [],
  },
  {
    id: "rfp-intake",
    description: "Upload and track RFP documents through review.",
    label: "RFP Intake",
    href: "/rfp",
    icon: FileText,
    items: [],
  },
  {
    id: "people-talent",
    description: "Candidate pipeline tracker.",
    label: "People & Talent",
    href: "/applications",
    icon: Users,
    items: [],
  },
  {
    id: "admin-access",
    description: "Assign Empleado / Supervisor / Admin and HealthCore departments.",
    label: "Roles & departments",
    href: "/admin/access",
    icon: Shield,
    items: [],
  },
];

export const ACCOUNT_MENU_ITEMS: NavLinkItem[] = [
  { href: "/account/profile", label: "Profile" },
  { href: "/account/change-password", label: "Change password" },
];

/** UX-only module → departments map (API still enforces 403). */
const NAV_MODULE_DEPARTMENTS: Record<string, readonly string[]> = {
  incidents: ["clinical_operations"],
  inventory: ["clinical_operations", "revenue_finance"],
  suppliers: ["revenue_finance"],
  reporting: ["clinical_operations", "executive"],
  "people-talent": ["people"],
  "rfp-intake": ["revenue_finance"],
};

/**
 * Hide nav entries the caller cannot use.
 * Employees only keep Knowledge (agent); Telemetry is Admin-only.
 * Supervisors see modules owned by their department. Admin sees all.
 */
export function filterWorkNavGroups(
  role: string | undefined | null,
  department: string | undefined | null,
): NavGroup[] {
  const normalizedRole = String(role || "employee").toLowerCase();
  const isAdmin = normalizedRole === "admin";
  const isEmployee =
    normalizedRole === "employee" || normalizedRole === "user";
  const dept = String(department || "").toLowerCase();

  return WORK_NAV_GROUPS.filter((group) => {
    if (group.id === "admin-access") {
      return isAdmin;
    }
    if (group.id === "telemetry") {
      return isAdmin;
    }
    if (group.id === "knowledge") {
      return true;
    }
    if (isEmployee) {
      return false;
    }
    if (isAdmin) {
      return true;
    }
    const owners = NAV_MODULE_DEPARTMENTS[group.id];
    if (!owners) {
      return true;
    }
    return Boolean(dept) && owners.includes(dept);
  });
}

export function isPathActive(pathname: string, href: string): boolean {
  if (href === "/") {
    return pathname === "/";
  }
  if (href === "/incidents") {
    return pathname === "/incidents";
  }
  if (href === "/inventory/orders") {
    return pathname === "/inventory/orders";
  }
  if (href === "/applications") {
    return pathname === "/applications" || pathname.startsWith("/candidates/");
  }
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function isGroupActive(pathname: string, group: NavGroup): boolean {
  if (group.href && isPathActive(pathname, group.href)) {
    return true;
  }
  return group.items.some((item) => isPathActive(pathname, item.href));
}

/** Presentation-only: human label of the section that owns `pathname` (header title). */
export function getSectionLabel(pathname: string): string {
  if (pathname === DASHBOARD_HREF) {
    return "Dashboard";
  }
  const group = WORK_NAV_GROUPS.find((candidate) => isGroupActive(pathname, candidate));
  if (group) {
    return group.label;
  }
  if (pathname.startsWith("/account")) {
    return "Account";
  }
  if (pathname === "/playground") {
    return "Playground";
  }
  return "HealthCore";
}

export function linkClassName(active: boolean): string {
  return active
    ? "bg-blue-50 text-blue-700 font-semibold dark:bg-blue-950/60 dark:text-blue-300"
    : "text-slate-700 hover:bg-slate-100 hover:text-blue-700 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-blue-300";
}

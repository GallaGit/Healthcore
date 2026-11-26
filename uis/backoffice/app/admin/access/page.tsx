"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { AccessAdminPanel } from "@/components/admin/AccessAdminPanel";
import { useAuthMe } from "@/hooks/useAuthMe";
import { isAdminRole } from "@/lib/access";

export default function AdminAccessPage() {
  const me = useAuthMe();
  const router = useRouter();
  const ready = me !== null;
  const allowed = isAdminRole(me?.role);

  useEffect(() => {
    if (ready && !allowed) {
      router.replace("/");
    }
  }, [ready, allowed, router]);

  if (!ready) {
    return (
      <p className="text-sm text-slate-500 dark:text-slate-400">
        Checking admin access…
      </p>
    );
  }

  if (!allowed) {
    return (
      <p className="text-sm text-red-600 dark:text-red-400" role="alert">
        Admin role required.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-50">
          Roles &amp; departments
        </h1>
        <p className="max-w-3xl text-sm text-slate-600 dark:text-slate-300">
          Admin-only console. Role (capability) and department (data scope) are
          independent axes — never collapsed into one permissions table.
        </p>
      </header>
      <AccessAdminPanel />
    </div>
  );
}

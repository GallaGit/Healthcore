"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { LazyWhenVisible } from "@/components/ui/LazyWhenVisible";
import { PanelPlaceholder } from "@/components/ui/PanelPlaceholder";
import { useAuthMe } from "@/hooks/useAuthMe";
import { canMutateModules } from "@/lib/access";

const IncidentListPanel = dynamic(
  () =>
    import("@/components/incidents/IncidentListPanel").then((mod) => ({
      default: mod.IncidentListPanel,
    })),
  {
    loading: () => (
      <PanelPlaceholder minHeight={400} label="Loading incident list…" />
    ),
  },
);

export default function IncidentsPage() {
  const me = useAuthMe();
  const canMutate = canMutateModules(me?.role);

  return (
    <div className="space-y-6">
      <header className="space-y-2">
        <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-50 sm:text-3xl">
          Incident Manager
        </h1>
        <p className="max-w-3xl text-sm text-slate-600 dark:text-slate-300 sm:text-base">
          Browse, filter, and update HealthCore incidents across clinics. Register
          new reports from the form, or open the summary for executive metrics.
        </p>
        <div className="flex flex-wrap gap-2 pt-1 text-sm">
          {canMutate ? (
            <Link
              href="/incidents/new"
              className="rounded-md border border-blue-200 dark:border-blue-800 bg-blue-50 dark:bg-blue-950/40 px-3 py-1.5 font-medium text-blue-800 dark:text-blue-200 hover:bg-blue-100 dark:hover:bg-blue-900/40"
            >
              Register incident
            </Link>
          ) : (
            <span
              className="rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5 font-medium text-slate-400 dark:border-slate-700 dark:bg-slate-900"
              title="Supervisor role required"
            >
              Register incident
            </span>
          )}
          <Link
            href="/incidents/summary"
            className="rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-1.5 font-medium text-slate-700 dark:text-slate-200 hover:border-blue-200 dark:hover:border-blue-500 hover:text-blue-700 dark:hover:text-blue-300"
          >
            Summary
          </Link>
          {canMutate ? (
            <Link
              href="/incidents/analyze"
              className="rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-1.5 font-medium text-slate-700 dark:text-slate-200 hover:border-blue-200 dark:hover:border-blue-500 hover:text-blue-700 dark:hover:text-blue-300"
            >
              CSV analyzer
            </Link>
          ) : (
            <span
              className="rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5 font-medium text-slate-400 dark:border-slate-700 dark:bg-slate-900"
              title="Supervisor role required"
            >
              CSV analyzer
            </span>
          )}
        </div>
      </header>

      {canMutate ? (
        <LazyWhenVisible
          fallback={
            <PanelPlaceholder minHeight={400} label="Loading incident list…" />
          }
          minHeight={400}
        >
          <IncidentListPanel />
        </LazyWhenVisible>
      ) : (
        <p className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-100">
          Detail list and mutations require Supervisor or Admin. Open Summary for
          department metrics, or ask an Admin to raise your role.
        </p>
      )}
    </div>
  );
}

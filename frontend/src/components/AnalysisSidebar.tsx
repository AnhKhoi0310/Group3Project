import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { ApiClient } from "../api/client";
import { listTargets, type AnalysisTarget } from "../api/targets";
import { colorFor, initials } from "./Avatar";

interface Props {
  api: ApiClient;
  activeTargetId: number;
  /** Change to reload the list, for example after a rename. */
  refreshKey?: string | number;
}

/**
 * The analysis sidebar (S3-001, S3-004): every saved analysis the user owns,
 * by name, newest first. Clicking one reopens it in the workspace.
 */
export default function AnalysisSidebar({
  api,
  activeTargetId,
  refreshKey,
}: Props) {
  const [analyses, setAnalyses] = useState<AnalysisTarget[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    setFailed(false);
    listTargets(api)
      .then((items) => {
        if (active) setAnalyses(Array.isArray(items) ? items : []);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [api, activeTargetId, refreshKey]);

  return (
    <nav
      aria-label="Your analyses"
      className="space-y-3 rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-700 dark:bg-slate-900"
    >
      <div className="flex items-center justify-between px-1">
        <h2 className="text-sm font-semibold text-slate-700 dark:text-slate-100">
          Your analyses
        </h2>
        <Link
          to="/targets/new"
          className="rounded-md px-2 py-1 text-xs font-medium 	text-indigo-700 hover:bg-indigo-50 dark:text-indigo-300 dark:hover:bg-slate-800"
        >
          + New
        </Link>
      </div>

      {failed && (
        <p className="px-1 text-xs text-slate-500 dark:text-slate-400">
          We couldn't load your analyses.
        </p>
      )}
      {!failed && analyses === null && (
        <p className="px-1 text-xs text-slate-500 dark:text-slate-400">
          Loading…
        </p>
      )}

      {analyses && analyses.length > 0 && (
        <ul className="max-h-[calc(100vh-12rem)] space-y-0.5 overflow-y-auto">
          {analyses.map((analysis) => {
            const current = analysis.id === activeTargetId;
            return (
              <li key={analysis.id}>
                <Link
                  to={`/targets/${analysis.id}`}
                  aria-current={current ? "page" : undefined}
                  title={analysis.name}
                  className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-sm transition ${
                    current
                      ? "bg-indigo-50 font-semibold text-indigo-800 ring-1 ring-indigo-200 dark:bg-indigo-950 dark:text-indigo-200 dark:ring-indigo-700"
                      : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className={`${colorFor(analysis.name)} flex h-6 w-6 shrink-0 items-center justify-center rounded text-[10px] font-bold`}
                  >
                    {initials(analysis.name)}
                  </span>
                  <span className="truncate">{analysis.name}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </nav>
  );
}

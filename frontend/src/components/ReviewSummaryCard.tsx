import { useEffect, useRef, useState } from "react";
import { ApiError, type ApiClient } from "../api/client";
import { getReviewSummary, type ReviewSummary } from "../api/reviews";
import ErrorMessage from "./ErrorMessage";

const UNEXPECTED = "We couldn't load the review summary. Please try again.";
const STAR_LEVELS = [5, 4, 3, 2, 1] as const;

interface Props {
  api: ApiClient;
  targetId: string;
  targetName: string;
  refreshKey: number;
  /** Reports the review count once loaded, or null if it couldn't be loaded. */
  onReviewCount?: (count: number | null) => void;
}

interface SummaryState {
  targetId: string;
  summary: ReviewSummary | null;
  error: string;
}

export default function ReviewSummaryCard({
  api,
  targetId,
  targetName,
  refreshKey,
  onReviewCount,
}: Props) {
  // Kept in a ref so a new callback from the parent doesn't trigger a refetch.
  const reportCount = useRef(onReviewCount);
  useEffect(() => {
    reportCount.current = onReviewCount;
  }, [onReviewCount]);

  const [state, setState] = useState<SummaryState>({
    targetId,
    summary: null,
    error: "",
  });

  useEffect(() => {
    let active = true;

    // Immediately stop displaying data from the previously active target.
    setState({
      targetId,
      summary: null,
      error: "",
    });

    getReviewSummary(api, targetId)
      .then((data) => {
        if (!active) return;

        // Never display a summary returned for a different target.
        if (data.target_id !== Number(targetId)) {
          reportCount.current?.(null);
          setState({
            targetId,
            summary: null,
            error: UNEXPECTED,
          });
          return;
        }

        reportCount.current?.(data.review_count);
        setState({
          targetId,
          summary: data,
          error: "",
        });
      })
      .catch((caught: unknown) => {
        if (!active) return;

        reportCount.current?.(null);
        setState({
          targetId,
          summary: null,
          error: caught instanceof ApiError ? caught.message : UNEXPECTED,
        });
      });

    return () => {
      active = false;
    };
  }, [api, targetId, refreshKey]);

  // This check also protects the render that occurs before the effect runs.
  const isCurrentTarget = state.targetId === targetId;
  const summary = isCurrentTarget ? state.summary : null;
  const error = isCurrentTarget ? state.error : "";

  return (
    <section
      aria-labelledby="review-summary-heading"
      className="space-y-4 rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-700 dark:bg-slate-900"
    >
      <h2 id="review-summary-heading" className="text-lg font-semibold">
        Review summary for {targetName}
      </h2>

      {error && <ErrorMessage message={error} />}

      {!error && !summary && (
        <p className="text-sm text-slate-600 dark:text-slate-400">
          Loading review summary…
        </p>
      )}

      {summary && (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-md border border-slate-200 bg-slate-50 p-4 dark:border-slate-700 dark:bg-slate-800">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
                Ingested reviews
              </p>
              <p
                data-testid="summary-review-count"
                className="mt-1 text-2xl font-semibold text-slate-900 dark:text-slate-100"
              >
                {summary.review_count}
              </p>
            </div>

            <div className="rounded-md border border-slate-200 bg-slate-50 p-4 dark:border-slate-700 dark:bg-slate-800">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
                Average rating
              </p>
              <p
                data-testid="summary-average-rating"
                className="mt-1 text-2xl font-semibold text-slate-900 dark:text-slate-100"
              >
                {summary.average_rating !== null
                  ? `${summary.average_rating.toFixed(1)} / 5`
                  : "No ratings yet"}
              </p>
            </div>
          </div>

          <div>
            <h3 className="text-sm font-medium text-slate-700 dark:text-slate-200">
              Rating distribution
            </h3>

            <ul className="mt-2 space-y-1 text-sm text-slate-700 dark:text-slate-300">
              {STAR_LEVELS.map((star) => {
                const count = summary.rating_distribution[String(star)] ?? 0;

                return (
                  <li
                    key={star}
                    className="flex items-center justify-between border-b border-slate-100 dark:border-slate-700 py-1 last:border-b-0"
                  >
                    <span>{star} ★</span>
                    <span className="font-medium">{count}</span>
                  </li>
                );
              })}
            </ul>
          </div>
        </>
      )}
    </section>
  );
}

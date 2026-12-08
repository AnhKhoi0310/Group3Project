import { useEffect, useId, useMemo, useRef, useState } from "react";
import { ApiError, type ApiClient } from "../api/client";
import { exportReviews, listReviews, type Review } from "../api/reviews";
import { getTarget } from "../api/targets";
import Avatar from "./Avatar";
import ErrorMessage from "./ErrorMessage";
import PhotoLightbox, { type Photo } from "./PhotoLightbox";
import Stars from "./Stars";
import {
  EMPTY_REVIEW_FILTERS,
  filterReviews,
  validateReviewFilters,
  type ReviewFilters,
} from "./reviewFilters";

const THUMBNAILS = 4;
const HIGHLIGHT_MS = 2400;
const UNEXPECTED = "We couldn't load the saved reviews. Please try again.";
export const FOCUS_REVIEW_EVENT = "reviewlens:focus-review";

type SortKey = "newest" | "highest" | "lowest" | "photos";

const SORTS: Record<SortKey, string> = {
  newest: "Newest first",
  highest: "Highest rating",
  lowest: "Lowest rating",
  photos: "Most photos",
};

export function focusReview(reviewId: number): void {
  window.dispatchEvent(
    new CustomEvent<number>(FOCUS_REVIEW_EVENT, { detail: reviewId }),
  );
}

interface Props {
  api: ApiClient;
  targetId: string;
  refreshKey: number;
}

interface OpenPhotos {
  photos: Photo[];
  index: number;
}

export function ReviewPhotos({
  review,
  onOpen,
}: {
  review: Pick<Review, "image_urls" | "reviewer_name" | "rating">;
  onOpen: (photos: Photo[], index: number) => void;
}) {
  const urls = review.image_urls ?? [];
  if (urls.length === 0) return null;
  const by = review.reviewer_name ?? "A reviewer";
  const photos = urls.map((url) => ({
    url,
    caption: `${by}, ${review.rating} out of 5`,
  }));
  const shown = photos.slice(0, THUMBNAILS);
  const extra = photos.length - shown.length;

  return (
    <ul className="flex flex-wrap gap-2 pt-1">
      {shown.map((photo, index) => (
        <li key={photo.url}>
          <button
            type="button"
            onClick={() => onOpen(photos, index)}
            aria-label={`Open photo ${index + 1} of ${photos.length} from ${by}`}
            className="group relative block h-16 w-16 overflow-hidden rounded-md bg-slate-100 focus-visible:outline-2 focus-visible:outline-indigo-600"
          >
            <img
              src={photo.url}
              alt=""
              loading="lazy"
              referrerPolicy="no-referrer"
              className="h-full w-full object-cover transition duration-200 group-hover:scale-110"
            />
            {index === shown.length - 1 && extra > 0 && (
              <span className="absolute inset-0 flex items-center justify-center bg-slate-900/60 text-sm font-semibold text-white">
                +{extra}
              </span>
            )}
          </button>
        </li>
      ))}
    </ul>
  );
}

export function Highlight({ text, query }: { text: string; query: string }) {
  const term = query.trim();
  if (!term) return <>{text}</>;
  const escaped = term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const parts = text.split(new RegExp(`(${escaped})`, "gi"));
  return (
    <>
      {parts.map((part, index) =>
        part.toLowerCase() === term.toLowerCase() ? (
          <mark key={index} className="rounded bg-amber-200 px-0.5">
            {part}
          </mark>
        ) : (
          part
        ),
      )}
    </>
  );
}

function sortReviews(reviews: Review[], sort: SortKey): Review[] {
  const copy = [...reviews];
  if (sort === "highest") copy.sort((a, b) => b.rating - a.rating);
  else if (sort === "lowest") copy.sort((a, b) => a.rating - b.rating);
  else if (sort === "photos") {
    copy.sort(
      (a, b) => (b.image_urls?.length ?? 0) - (a.image_urls?.length ?? 0),
    );
  }
  return copy;
}

function filenameSlug(name: string, targetId: string): string {
  const slug = name
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  return slug || `analysis-${targetId}`;
}

/**
 * Explore saved reviews for one target. The target name is loaded from the
 * owned target endpoint so the CSV filename remains meaningful after renames.
 */
export default function ReviewList({ api, targetId, refreshKey }: Props) {
  const searchId = useId();
  const sortId = useId();
  const [reviews, setReviews] = useState<Review[] | null>(null);
  const [targetName, setTargetName] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [stars, setStars] = useState<number | null>(null);
  const [sort, setSort] = useState<SortKey>("newest");
  const [draftFilters, setDraftFilters] = useState<ReviewFilters>({
    ...EMPTY_REVIEW_FILTERS,
  });
  const [appliedFilters, setAppliedFilters] = useState<ReviewFilters>({
    ...EMPTY_REVIEW_FILTERS,
  });
  const [filterError, setFilterError] = useState("");
  const [open, setOpen] = useState<OpenPhotos | null>(null);
  const [focused, setFocused] = useState<number | null>(null);
  const items = useRef(new Map<number, HTMLLIElement>());

  useEffect(() => {
    let active = true;
    setError("");
    listReviews(api, targetId)
      .then((data) => {
        if (active) setReviews(Array.isArray(data) ? data : []);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setError(caught instanceof ApiError ? caught.message : UNEXPECTED);
      });
    return () => {
      active = false;
    };
  }, [api, targetId, refreshKey]);

  useEffect(() => {
    let active = true;
    setTargetName("");
    getTarget(api, targetId)
      .then((target) => {
        if (active) setTargetName(target.name);
      })
      .catch(() => {
        if (active) setTargetName("");
      });
    return () => {
      active = false;
    };
  }, [api, targetId]);

  useEffect(() => {
    setDraftFilters({ ...EMPTY_REVIEW_FILTERS });
    setAppliedFilters({ ...EMPTY_REVIEW_FILTERS });
    setFilterError("");
    setQuery("");
    setStars(null);
    setSort("newest");
  }, [targetId]);

  useEffect(() => {
    function onFocus(event: Event) {
      const id = (event as CustomEvent<number>).detail;
      setQuery("");
      setStars(null);
      setDraftFilters({ ...EMPTY_REVIEW_FILTERS });
      setAppliedFilters({ ...EMPTY_REVIEW_FILTERS });
      setFilterError("");
      setFocused(id);
    }
    window.addEventListener(FOCUS_REVIEW_EVENT, onFocus);
    return () => window.removeEventListener(FOCUS_REVIEW_EVENT, onFocus);
  }, []);

  useEffect(() => {
    if (focused === null) return;
    items.current
      .get(focused)
      ?.scrollIntoView?.({ behavior: "smooth", block: "center" });
    const timer = window.setTimeout(() => setFocused(null), HIGHLIGHT_MS);
    return () => window.clearTimeout(timer);
  }, [focused]);

  const counts = useMemo(() => {
    const result: Record<number, number> = { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 };
    for (const review of reviews ?? []) {
      const star = Math.max(1, Math.min(5, Math.round(review.rating)));
      result[star] += 1;
    }
    return result;
  }, [reviews]);

  const visible = useMemo(() => {
    const term = query.trim().toLowerCase();
    const advancedFiltered = filterReviews(reviews ?? [], appliedFilters);
    const filtered = advancedFiltered.filter((review) => {
      if (stars !== null && Math.round(review.rating) !== stars) return false;
      if (!term) return true;
      return (
        review.text.toLowerCase().includes(term) ||
        (review.reviewer_name ?? "").toLowerCase().includes(term)
      );
    });
    return sortReviews(filtered, sort);
  }, [reviews, appliedFilters, query, stars, sort]);

  const total = reviews?.length ?? 0;
  const advancedFiltering =
    appliedFilters.minRating !== null ||
    appliedFilters.maxRating !== null ||
    appliedFilters.startDate !== "" ||
    appliedFilters.endDate !== "";
  const filtering = query.trim() !== "" || stars !== null || advancedFiltering;

  function applyFilters() {
    const validationError = validateReviewFilters(draftFilters);
    if (validationError) {
      setFilterError(validationError);
      return;
    }
    setAppliedFilters({ ...draftFilters });
    setFilterError("");
  }

  function cancelFilters() {
    setDraftFilters({ ...appliedFilters });
    setFilterError("");
  }

  function clearFilters() {
    setDraftFilters({ ...EMPTY_REVIEW_FILTERS });
    setAppliedFilters({ ...EMPTY_REVIEW_FILTERS });
    setQuery("");
    setStars(null);
    setFilterError("");
  }

  async function handleExport() {
    if (exporting) return;
    setExporting(true);
    setExportError("");
    try {
      const blob = await exportReviews(api, targetId);
      const url = URL.createObjectURL(blob);
      try {
        const link = document.createElement("a");
        link.href = url;
        link.download = `${filenameSlug(
          targetName || `analysis-${targetId}`,
          targetId,
        )}-reviews.csv`;
        document.body.appendChild(link);
        link.click();
        link.remove();
      } finally {
        URL.revokeObjectURL(url);
      }
    } catch (caught: unknown) {
      setExportError(
        caught instanceof ApiError
          ? caught.message
          : "We couldn't export the reviews. Please try again.",
      );
    } finally {
      setExporting(false);
    }
  }

  const chip = (active: boolean) =>
    `rounded-full border px-2.5 py-1 text-xs font-medium transition ${
      active
        ? "border-indigo-600 bg-indigo-600 text-white"
        : "border-slate-300 bg-white text-slate-700 hover:border-indigo-300 hover:bg-indigo-50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200 dark:hover:border-indigo-500 dark:hover:bg-slate-700"
    }`;

  return (
    <section
      aria-labelledby="saved-reviews"
      className="flex flex-col rounded-lg border border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900"
    >
      <div className="space-y-3 border-b border-slate-200 p-6 pb-4 dark:border-slate-700">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="saved-reviews" className="text-lg font-semibold">
            Saved reviews{reviews ? ` (${reviews.length})` : ""}
          </h2>
          {!error && reviews !== null && (
            <button
              type="button"
              onClick={handleExport}
              disabled={exporting}
              className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {exporting ? "Exporting..." : "Export CSV"}
            </button>
          )}
        </div>

        {exportError && (
          <p role="alert" className="text-sm text-red-700">
            {exportError}
          </p>
        )}

        {!error && reviews !== null && (
          <section
            aria-label="Review Preview"
            className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-700 dark:bg-slate-800"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-100">
                Review Preview
              </h3>
              <span className="text-xs text-slate-600">
                {visible.length} matching of {total} total
              </span>
            </div>
            {visible.length === 0 ? (
              <p className="text-sm text-slate-600 dark:text-slate-400">
                No matching reviews to preview.
              </p>
            ) : (
              <ul className="space-y-2">
                {visible.slice(0, 3).map((review) => (
                  <li
                    key={review.id}
                    className="rounded-md border border-slate-200 bg-white p-3 dark:border-slate-700 dark:bg-slate-900"
                  >
                    <p className="text-xs font-medium text-slate-700 dark:text-slate-300">
                      Preview #{review.id} · {review.rating} out of 5 stars
                    </p>
                    <p className="mt-1 line-clamp-2 text-sm text-slate-600 dark:text-slate-400">
                      Excerpt: {review.text}
                    </p>
                  </li>
                ))}
              </ul>
            )}
            {visible.length > 3 && (
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Showing the first 3 matching reviews here. Browse all matching
                reviews below.
              </p>
            )}
          </section>
        )}

        {advancedFiltering && (
          <div
            role="status"
            aria-label="Active review filters"
            className="rounded-md border border-indigo-200 bg-indigo-50 p-3"
          >
            <p className="text-sm font-semibold text-indigo-900">
              Active filters
            </p>
            <p className="mt-1 text-sm text-indigo-800">
              {[
                appliedFilters.minRating !== null
                  ? `Minimum ${appliedFilters.minRating} stars`
                  : null,
                appliedFilters.maxRating !== null
                  ? `Maximum ${appliedFilters.maxRating} stars`
                  : null,
                appliedFilters.startDate
                  ? `From ${appliedFilters.startDate}`
                  : null,
                appliedFilters.endDate
                  ? `Through ${appliedFilters.endDate}`
                  : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
        )}

        {total > 0 && (
          <>
            <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-700 dark:bg-slate-800">
              <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-100">
                Advanced review filters
              </h3>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="min-review-rating"
                    className="block text-sm font-medium"
                  >
                    Minimum rating
                  </label>
                  <select
                    id="min-review-rating"
                    value={draftFilters.minRating ?? ""}
                    onChange={(event) =>
                      setDraftFilters((current) => ({
                        ...current,
                        minRating: event.target.value
                          ? Number(event.target.value)
                          : null,
                      }))
                    }

                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100"
                  >
                    <option value="">Any rating</option>
                    {[1, 2, 3, 4, 5].map((rating) => (
                      <option key={rating} value={rating}>
                        {rating} stars
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label
                    htmlFor="max-review-rating"
                    className="block text-sm font-medium"
                  >
                    Maximum rating
                  </label>
                  <select
                    id="max-review-rating"
                    value={draftFilters.maxRating ?? ""}
                    onChange={(event) =>
                      setDraftFilters((current) => ({
                        ...current,
                        maxRating: event.target.value
                          ? Number(event.target.value)
                          : null,
                      }))
                    }

                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100"
                  >
                    <option value="">Any rating</option>
                    {[1, 2, 3, 4, 5].map((rating) => (
                      <option key={rating} value={rating}>
                        {rating} stars
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label
                    htmlFor="start-review-date"
                    className="block text-sm font-medium"
                  >
                    Start date
                  </label>
                  <input
                    id="start-review-date"
                    type="date"
                    value={draftFilters.startDate}
                    onChange={(event) =>
                      setDraftFilters((current) => ({
                        ...current,
                        startDate: event.target.value,
                      }))
                    }

                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label
                    htmlFor="end-review-date"
                    className="block text-sm font-medium"
                  >
                    End date
                  </label>
                  <input
                    id="end-review-date"
                    type="date"
                    value={draftFilters.endDate}
                    onChange={(event) =>
                      setDraftFilters((current) => ({
                        ...current,
                        endDate: event.target.value,
                      }))
                    }

                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100"
                  />
                </div>
              </div>
              {filterError && (
                <p role="alert" className="text-sm text-red-700">
                  {filterError}
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={applyFilters}
                  className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-700"
                >
                  Apply filters
                </button>
                <button
                  type="button"
                  onClick={cancelFilters}
                  className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-100 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={clearFilters}
                  className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:bg-slate-100 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-700"
                >
                  Clear all filters
                </button>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Date ranges are inclusive. Reviews without a recognized calendar
                date are excluded when date filtering is active.
              </p>
            </div>

            <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
              <div className="flex-1">
                <label htmlFor={searchId} className="block text-sm font-medium">
                  Search reviews
                </label>
                <input
                  id={searchId}
                  type="search"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Try a word like crust, wait or price"
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100"
                />
              </div>
              <div>
                <label htmlFor={sortId} className="block text-sm font-medium">
                  Sort by
                </label>
                <select
                  id={sortId}
                  value={sort}
                  onChange={(event) => setSort(event.target.value as SortKey)}
                  className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100"
                >
                  {Object.entries(SORTS).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div
              role="group"
              aria-label="Filter by rating"
              className="flex flex-wrap gap-1.5"
            >
              <button
                type="button"
                aria-pressed={stars === null}
                onClick={() => setStars(null)}
                className={chip(stars === null)}
              >
                All ({total})
              </button>
              {[5, 4, 3, 2, 1].map((star) => (
                <button
                  key={star}
                  type="button"
                  aria-pressed={stars === star}
                  aria-label={`${star}-star reviews (${counts[star]})`}
                  disabled={counts[star] === 0}
                  onClick={() => setStars(stars === star ? null : star)}
                  className={`${chip(stars === star)} disabled:cursor-not-allowed disabled:opacity-40`}
                >
                  {star}★ {counts[star]}
                </button>
              ))}
            </div>

            <p
              aria-live="polite"
              className="text-xs text-slate-500 dark:text-slate-400"
            >
              Showing {visible.length} of {total}{" "}
              {total === 1 ? "review" : "reviews"}
            </p>
          </>
        )}
      </div>

      <div
        data-testid="review-scroll"
        className="max-h-[42rem] overflow-y-auto overscroll-contain px-6"
      >
        {error && (
          <div className="py-4">
            <ErrorMessage message={error} />
          </div>
        )}
        {!error && reviews === null && (
          <p className="py-4 text-sm text-slate-600 dark:text-slate-400">
            Loading saved reviews…
          </p>
        )}
        {reviews?.length === 0 && (
          <p className="py-4 text-sm text-slate-600 dark:text-slate-400">
            No reviews saved yet. Use Collect reviews to get them from the
            source.
          </p>
        )}
        {total > 0 && visible.length === 0 && filtering && (
          <div className="space-y-2 py-8 text-center">
            <p className="text-sm text-slate-600 dark:text-slate-400">
              No reviews match
              {query.trim() ? ` "${query.trim()}"` : ""}
              {stars !== null ? ` with ${stars} stars` : ""}.
            </p>
            <button
              type="button"
              onClick={clearFilters}
              className="text-sm font-medium text-indigo-700 hover:underline"
            >
              Clear filters
            </button>
          </div>
        )}
        {visible.length > 0 && (
          <ul className="divide-y divide-slate-200">
            {visible.map((review) => (
              <li
                key={review.id}
                ref={(node) => {
                  if (node) items.current.set(review.id, node);
                  else items.current.delete(review.id);
                }}
                data-focused={focused === review.id || undefined}
                className={`-mx-3 flex gap-3 rounded-lg px-3 py-4 transition-colors duration-700 ${
                  focused === review.id
                    ? "bg-amber-50 ring-2 ring-amber-300 dark:bg-amber-950/40 dark:ring-amber-500"
                    : ""
                }`}
              >
                <Avatar
                  name={review.reviewer_name}
                  src={review.reviewer_avatar_url}
                />
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                    <span className="font-medium text-slate-800 dark:text-slate-100">
                      <Highlight
                        text={review.reviewer_name ?? "Anonymous"}
                        query={query}
                      />
                    </span>
                    <Stars rating={review.rating} />
                    {review.review_date && (
                      <span className="text-slate-500">
                        {review.review_date}
                      </span>
                    )}
                  </div>
                  <p className="whitespace-pre-line text-slate-700 dark:text-slate-200">
                    <Highlight text={review.text} query={query} />
                  </p>
                  <ReviewPhotos
                    review={review}
                    onOpen={(photos, index) => setOpen({ photos, index })}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      {open && (
        <PhotoLightbox
          photos={open.photos}
          index={open.index}
          onClose={() => setOpen(null)}
          onNavigate={(index) => setOpen({ ...open, index })}
        />
      )}
    </section>
  );
}

//Overview: creates filtering logic without changing any database records, backend endpoints, or teammate components.
import type { Review } from "../api/reviews";

export interface ReviewFilters {
  minRating: number | null;
  maxRating: number | null;
  startDate: string;
  endDate: string;
}

export const EMPTY_REVIEW_FILTERS: ReviewFilters = {
  minRating: null,
  maxRating: null,
  startDate: "",
  endDate: "",
};

/**
 * Convert an unambiguous calendar date to YYYY-MM-DD.
 *
 * Relative dates such as "3 months ago" are not converted because
 * their meaning depends on a reference date we do not have.
 */
export function normalizeReviewDate(value: string | null): string | null {
  if (!value) return null;

  const trimmed = value.trim();

  // Supports ISO calendar dates and ISO timestamps.
  const match = /^(\d{4}-\d{2}-\d{2})(?:$|T)/.exec(trimmed);

  if (!match) return null;

  const date = match[1];
  const parsed = new Date(`${date}T00:00:00Z`);

  if (
    Number.isNaN(parsed.getTime()) ||
    parsed.toISOString().slice(0, 10) !== date
  ) {
    return null;
  }

  return date;
}

export function filterReviews(
  reviews: Review[],
  filters: ReviewFilters,
): Review[] {
  return reviews.filter((review) => {
    if (filters.minRating !== null && review.rating < filters.minRating) {
      return false;
    }

    if (filters.maxRating !== null && review.rating > filters.maxRating) {
      return false;
    }

    if (filters.startDate || filters.endDate) {
      const date = normalizeReviewDate(review.review_date);

      // Never invent a date for undated or relative-date reviews.
      if (!date) return false;

      if (filters.startDate && date < filters.startDate) {
        return false;
      }

      if (filters.endDate && date > filters.endDate) {
        return false;
      }
    }

    return true;
  });
}

export function validateReviewFilters(filters: ReviewFilters): string | null {
  if (
    filters.minRating !== null &&
    filters.maxRating !== null &&
    filters.minRating > filters.maxRating
  ) {
    return "Minimum rating cannot exceed maximum rating.";
  }

  if (
    filters.startDate &&
    filters.endDate &&
    filters.startDate > filters.endDate
  ) {
    return "Start date cannot be after end date.";
  }

  return null;
}

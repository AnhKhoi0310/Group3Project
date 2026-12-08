// Sprint 3: S3-016 review filter rules (rating and date).
// Search a story ID (for example S3-016) to find its tests. Map: docs/testing.md
import type { Review } from "../api/reviews";
import {
  EMPTY_REVIEW_FILTERS,
  filterReviews,
  normalizeReviewDate,
  validateReviewFilters,
} from "./reviewFilters";

/**
 * S3-016: Review dataset filtering tests.
 *
 * Verifies inclusive rating and date ranges, combined filtering,
 * missing-date handling, and validation of invalid filter inputs.
 *
 * All reviews are mock data, no real database is modified.
 */

// Create a mock review with the fields required by the filtering logic.
function review(id: number, rating: number, date: string | null): Review {
  return {
    id,
    target_id: 1,
    source_review_id: `r-${id}`,
    source_platform: "google_maps",
    reviewer_name: `Reviewer ${id}`,
    rating,
    text: `Review ${id}`,
    review_date: date,
    created_at: "2026-11-10T00:00:00",
  };
}

// Test dataset includes different ratings, date boundaries,
// a missing date, and an ambiguous relative date.
const reviews = [
  review(1, 1, "2026-01-01"),
  review(2, 3, "2026-06-15"),
  review(3, 4, "2026-10-31"),
  review(4, 5, "2026-12-31"),
  review(5, 5, null),
  review(6, 4, "3 months ago"),
];

describe("S3-016 review filtering", () => {
  // With no filters selected, the entire review dataset remains visible.
  it("returns all reviews when no filters are applied", () => {
    expect(filterReviews(reviews, EMPTY_REVIEW_FILTERS)).toHaveLength(6);
  });

  // Minimum ratings are inclusive: a minimum of 4 includes 4- and 5-star reviews.
  it("filters by inclusive minimum rating", () => {
    const result = filterReviews(reviews, {
      ...EMPTY_REVIEW_FILTERS,
      minRating: 4,
    });

    expect(result.map((item) => item.id)).toEqual([3, 4, 5, 6]);
  });

  // Maximum ratings are inclusive: a maximum of 3 includes 1-, 2-, and 3-star reviews.
  it("filters by inclusive maximum rating", () => {
    const result = filterReviews(reviews, {
      ...EMPTY_REVIEW_FILTERS,
      maxRating: 3,
    });

    expect(result.map((item) => item.id)).toEqual([1, 2]);
  });

  // Both rating boundaries apply together to restrict the allowed rating range.
  it("combines minimum and maximum ratings", () => {
    const result = filterReviews(reviews, {
      ...EMPTY_REVIEW_FILTERS,
      minRating: 3,
      maxRating: 4,
    });

    expect(result.map((item) => item.id)).toEqual([2, 3, 6]);
  });

  // Start and end dates are inclusive, so reviews on either boundary remain visible.
  it("includes start and end date boundaries", () => {
    const result = filterReviews(reviews, {
      ...EMPTY_REVIEW_FILTERS,
      startDate: "2026-01-01",
      endDate: "2026-10-31",
    });

    expect(result.map((item) => item.id)).toEqual([1, 2, 3]);
  });

  // A review must satisfy all active rating and date requirements (AND logic).
  it("combines rating and date filters with AND logic", () => {
    const result = filterReviews(reviews, {
      minRating: 3,
      maxRating: 4,
      startDate: "2026-06-15",
      endDate: "2026-10-31",
    });

    expect(result.map((item) => item.id)).toEqual([2, 3]);
  });

  // Unknown and relative dates cannot be safely compared to a calendar range.
  // They are excluded when a date filter is active, not assigned an invented date.
  it("excludes missing or relative dates when a date filter is active", () => {
    const result = filterReviews(reviews, {
      ...EMPTY_REVIEW_FILTERS,
      startDate: "2026-01-01",
    });

    expect(result.map((item) => item.id)).toEqual([1, 2, 3, 4]);
  });

  // Invalid calendar dates and relative dates are rejected during normalization.
  it("rejects impossible and ambiguous dates", () => {
    expect(normalizeReviewDate("2026-02-30")).toBeNull();
    expect(normalizeReviewDate("3 months ago")).toBeNull();
    expect(normalizeReviewDate("2026-06-15")).toBe("2026-06-15");
  });

  // Invalid ranges must produce a validation error before filters are applied.
  it("rejects invalid filter ranges", () => {
    expect(
      validateReviewFilters({
        ...EMPTY_REVIEW_FILTERS,
        minRating: 5,
        maxRating: 2,
      }),
    ).not.toBeNull();

    expect(
      validateReviewFilters({
        ...EMPTY_REVIEW_FILTERS,
        startDate: "2026-12-31",
        endDate: "2026-01-01",
      }),
    ).not.toBeNull();
  });
});

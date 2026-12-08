// Sprint 1: S1-022 saved reviews. Sprint 2 extra: scrolling list (tagged below).
// Search a story ID (for example S2-016) to find its tests. Map: docs/testing.md
// Sprint 3: S3-015 browser, S3-016 filters, S3-017 CSV export (tagged below).
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { ApiError } from "../api/client";
import type { Review } from "../api/reviews";
import { createFakeApi } from "../test/fakeAuth";
import ReviewList from "./ReviewList";

function review(id: number, overrides: Partial<Review> = {}): Review {
  return {
    id,
    target_id: 1,
    source_review_id: `r-${id}`,
    source_platform: "google_maps",
    reviewer_name: `Reviewer ${id}`,
    rating: 4,
    text: `Review text ${id}`,
    review_date: "3 months ago",
    created_at: "2026-11-10T00:00:00",
    ...overrides,
  };
}

function renderList(api = createFakeApi(), refreshKey = 0) {
  const view = render(
    <ReviewList api={api} targetId="1" refreshKey={refreshKey} />,
  );
  return { api, view };
}

describe("ReviewList", () => {
  it("loads saved reviews for this target with text, rating and metadata", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      review(1, { rating: 5, text: "Best pizza in town" }),
      review(2, { rating: 2, reviewer_name: null, review_date: null }),
    ]);
    renderList(api);

    expect(await screen.findByText("Best pizza in town")).toBeVisible();
    expect(api.request).toHaveBeenCalledWith("/api/targets/1/reviews");
    expect(
      screen.getByRole("heading", { name: "Saved reviews (2)" }),
    ).toBeVisible();
    expect(screen.getByRole("img", { name: "5 out of 5 stars" })).toBeVisible();
    expect(screen.getByRole("img", { name: "2 out of 5 stars" })).toBeVisible();
    expect(screen.getByText("Reviewer 1")).toBeVisible();
    expect(screen.getByText("3 months ago")).toBeVisible();
    expect(screen.getByText("Anonymous")).toBeVisible();
  });

  // Reviews: every review lists in a scrolling panel
  it("lists every review inside its own scrolling panel", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue(
      Array.from({ length: 12 }, (_, i) => review(i + 1)),
    );
    renderList(api);

    expect(await screen.findByText("Review text 12")).toBeVisible();
    expect(screen.getByTestId("review-scroll")).toHaveClass("overflow-y-auto");
    expect(screen.getByText("Showing 12 of 12 reviews")).toBeVisible();
  });

  it("explains what to do when nothing has been collected", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([]);
    renderList(api);

    expect(await screen.findByText(/No reviews saved yet/)).toBeVisible();
  });

  it("shows a friendly error and no reviews when access is denied", async () => {
    const api = createFakeApi();
    api.request.mockRejectedValue(
      new ApiError(404, "target_not_found", "We couldn't find that target."),
    );
    renderList(api);

    expect(
      await screen.findByText("We couldn't find that target."),
    ).toBeVisible();
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
  });

  it("never shows raw error text from an unexpected failure", async () => {
    const api = createFakeApi();
    api.request.mockRejectedValue(new Error("SQL exploded: secret-sql"));
    renderList(api);

    expect(
      await screen.findByText(
        "We couldn't load the saved reviews. Please try again.",
      ),
    ).toBeVisible();
    expect(screen.queryByText(/secret-sql/)).not.toBeInTheDocument();
  });

  it("reloads from the backend when asked to refresh", async () => {
    const api = createFakeApi();

    api.request.mockImplementation(async (url: string) => {
      if (url === "/api/targets/1/reviews") {
        return [review(1)];
      }

      if (url === "/api/targets/1") {
        return {
          id: 1,
          name: "Target A",
          platform: "google",
          source_url: "https://example.com",
          created_at: "2025-01-01T00:00:00Z",
        };
      }

      return [];
    });

    const { view } = renderList(api);

    expect(await screen.findByText("Review text 1")).toBeVisible();

    view.rerender(<ReviewList api={api} targetId="1" refreshKey={1} />);

    expect(await screen.findByText("Review text 1")).toBeVisible();

    expect(
      api.request.mock.calls.filter(
        ([url]) => url === "/api/targets/1/reviews",
      ),
    ).toHaveLength(2);
  });

  // S3-016: Pending changes must not affect reviews until Apply is clicked.
  it("applies rating filters only after clicking Apply", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      review(1, { rating: 5 }),
      review(2, { rating: 3 }),
      review(3, { rating: 1 }),
    ]);

    renderList(api);
    await screen.findByText("Showing 3 of 3 reviews");

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "4" },
    });

    // Results remain unchanged until Apply is clicked.
    expect(screen.getByText("Showing 3 of 3 reviews")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(screen.getByText("Showing 1 of 3 reviews")).toBeVisible();
    expect(screen.getByText("Review text 1")).toBeVisible();
    expect(screen.queryByText("Review text 2")).not.toBeInTheDocument();
  });

  // S3-016: Cancel restores pending selections without changing active filters.
  it("cancels pending filter changes", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      review(1, { rating: 5 }),
      review(2, { rating: 2 }),
    ]);

    renderList(api);
    await screen.findByText("Showing 2 of 2 reviews");

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "5" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.getByLabelText("Minimum rating")).toHaveValue("");
    expect(screen.getByText("Showing 2 of 2 reviews")).toBeVisible();
  });

  // S3-016: Clear removes applied filters and restores the complete dataset.
  it("clears applied rating filters", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      review(1, { rating: 5 }),
      review(2, { rating: 2 }),
    ]);

    renderList(api);
    await screen.findByText("Showing 2 of 2 reviews");

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "5" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(screen.getByText("Showing 1 of 2 reviews")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Clear all filters" }));

    expect(screen.getByText("Showing 2 of 2 reviews")).toBeVisible();
    expect(screen.getByLabelText("Minimum rating")).toHaveValue("");
  });

  // S3-016: Invalid rating ranges must not change displayed reviews.
  it("rejects a minimum rating greater than the maximum", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([review(1), review(2)]);

    renderList(api);
    await screen.findByText("Showing 2 of 2 reviews");

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "5" },
    });

    fireEvent.change(screen.getByLabelText("Maximum rating"), {
      target: { value: "2" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Minimum rating cannot exceed maximum rating.",
    );

    // Invalid selections must not affect the current results.
    expect(screen.getByText("Showing 2 of 2 reviews")).toBeVisible();
  });

  // S3-016: Date boundaries are inclusive and combine with rating filters.
  it("applies combined rating and date filters", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      review(1, { rating: 4, review_date: "2026-01-01" }),
      review(2, { rating: 5, review_date: "2026-06-15" }),
      review(3, { rating: 2, review_date: "2026-10-31" }),
      review(4, { rating: 5, review_date: null }),
    ]);

    renderList(api);
    await screen.findByText("Showing 4 of 4 reviews");

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "4" },
    });

    fireEvent.change(screen.getByLabelText("Start date"), {
      target: { value: "2026-01-01" },
    });

    fireEvent.change(screen.getByLabelText("End date"), {
      target: { value: "2026-06-15" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(screen.getByText("Showing 2 of 4 reviews")).toBeVisible();
    expect(screen.getByText("Review text 1")).toBeVisible();
    expect(screen.getByText("Review text 2")).toBeVisible();
    expect(screen.queryByText("Review text 3")).not.toBeInTheDocument();
    expect(screen.queryByText("Review text 4")).not.toBeInTheDocument();
  });

  // S3-016: Switching AnalysisTargets must reset filters and load new reviews.
  it("resets filters when switching to another AnalysisTarget", async () => {
    const api = createFakeApi();

    api.request.mockImplementation(async (url: string) => {
      if (url === "/api/targets/1/reviews") {
        return [
          review(1, { rating: 5, text: "Target A review" }),
          review(2, { rating: 2, text: "Another Target A review" }),
        ];
      }

      if (url === "/api/targets/2/reviews") {
        return [
          review(3, {
            target_id: 2,
            rating: 1,
            text: "Target B review",
          }),
        ];
      }

      if (url === "/api/targets/1") {
        return {
          id: 1,
          name: "Target A",
          platform: "google",
          source_url: "https://example.com",
          created_at: "2025-01-01T00:00:00Z",
        };
      }

      if (url === "/api/targets/2") {
        return {
          id: 2,
          name: "Target B",
          platform: "google",
          source_url: "https://example.com",
          created_at: "2025-01-01T00:00:00Z",
        };
      }

      return [];
    });

    const { view } = renderList(api);
    await screen.findByText("Showing 2 of 2 reviews");

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "5" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
    expect(screen.getByText("Showing 1 of 2 reviews")).toBeVisible();

    view.rerender(<ReviewList api={api} targetId="2" refreshKey={0} />);

    expect(await screen.findByText("Target B review")).toBeVisible();
    expect(screen.getByText("Showing 1 of 1 review")).toBeVisible();
    expect(screen.getByLabelText("Minimum rating")).toHaveValue("");

    expect(api.request).toHaveBeenCalledWith("/api/targets/2/reviews");
    expect(screen.queryByText("Target A review")).not.toBeInTheDocument();
  });

  // S3-016: The preview must use the same filtered dataset as the full list.
  it("shows only matching reviews in the Review Preview", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      review(1, { rating: 5, text: "Excellent service" }),
      review(2, { rating: 2, text: "Slow service" }),
      review(3, { rating: 4, text: "Friendly staff" }),
    ]);

    renderList(api);

    const preview = await screen.findByRole("region", {
      name: "Review Preview",
    });

    expect(within(preview).getAllByRole("listitem")).toHaveLength(3);

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "4" },
    });

    // Pending changes must not affect the preview.
    expect(within(preview).getAllByRole("listitem")).toHaveLength(3);

    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(within(preview).getAllByRole("listitem")).toHaveLength(2);
    expect(within(preview).getByText(/Excellent service/)).toBeVisible();
    expect(within(preview).getByText(/Friendly staff/)).toBeVisible();
    expect(within(preview).queryByText(/Slow service/)).toBeNull();

    expect(screen.getByText("Showing 2 of 3 reviews")).toBeVisible();
  });

  // S3-016: Applied filters must be visible and Clear must remove them.
  it("displays the active filter summary and clears it", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      review(1, { rating: 5 }),
      review(2, { rating: 2 }),
    ]);

    renderList(api);
    await screen.findByText("Showing 2 of 2 reviews");

    expect(
      screen.queryByRole("status", { name: "Active review filters" }),
    ).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "4" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(
      screen.getByRole("status", { name: "Active review filters" }),
    ).toHaveTextContent("Minimum 4 stars");

    fireEvent.click(screen.getByRole("button", { name: "Clear all filters" }));

    expect(
      screen.queryByRole("status", { name: "Active review filters" }),
    ).not.toBeInTheDocument();

    expect(screen.getByText("Showing 2 of 2 reviews")).toBeVisible();
  });

  // S3-016: A filter with zero matches must update both review views.
  it("shows a clear empty state when no reviews match", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      review(1, { rating: 1 }),
      review(2, { rating: 2 }),
    ]);

    renderList(api);
    await screen.findByText("Showing 2 of 2 reviews");

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "5" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));

    const preview = screen.getByRole("region", {
      name: "Review Preview",
    });

    expect(
      within(preview).getByText("No matching reviews to preview."),
    ).toBeVisible();

    expect(screen.getByText("Showing 0 of 2 reviews")).toBeVisible();

    // The complete browser should not render any review entries.
    expect(
      within(screen.getByTestId("review-scroll")).queryAllByRole("listitem"),
    ).toHaveLength(0);
  });

  // S3-015: Verify datasets with more than 50 reviews are fully displayed.
  it("displays all reviews when the dataset contains more than 50", async () => {
    const api = createFakeApi();

    api.request.mockResolvedValue(
      Array.from({ length: 75 }, (_, i) => review(i + 1)),
    );

    renderList(api);

    expect(await screen.findByText("Review text 75")).toBeVisible();
    expect(screen.getByText("Showing 75 of 75 reviews")).toBeVisible();
    expect(
      screen.getByRole("heading", { name: "Saved reviews (75)" }),
    ).toBeVisible();
  });

  // S3-017: Exporting downloads the CSV for the selected AnalysisTarget.
  it("downloads the selected target's reviews as CSV", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([review(1), review(2)]);

    const csv = "review_id,rating,text\n1,5,Great service\n";
    const download = vi.fn(async () => new Blob([csv], { type: "text/csv" }));
    api.download = download;

    const createObjectURL = vi.fn(() => "blob:test-export");
    const revokeObjectURL = vi.fn();

    vi.stubGlobal(
      "URL",
      Object.assign(class extends URL {}, {
        createObjectURL,
        revokeObjectURL,
      }),
    );

    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});

    try {
      renderList(api);

      fireEvent.click(
        await screen.findByRole("button", { name: "Export CSV" }),
      );

      await waitFor(() => {
        expect(download).toHaveBeenCalledWith("/api/targets/1/reviews/export");
      });

      expect(createObjectURL).toHaveBeenCalledTimes(1);
      expect(revokeObjectURL).toHaveBeenCalledWith("blob:test-export");
      expect(clickSpy).toHaveBeenCalledTimes(1);
    } finally {
      clickSpy.mockRestore();
      vi.unstubAllGlobals();
    }
  });

  // S3-017: Exporting is independent of the applied review filters.
  it("exports the full dataset even when reviews are filtered", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      review(1, { rating: 5 }),
      review(2, { rating: 2 }),
    ]);

    const download = vi.fn(() => new Promise<Blob>(() => {}));
    api.download = download;

    renderList(api);

    await screen.findByText("Showing 2 of 2 reviews");

    fireEvent.change(screen.getByLabelText("Minimum rating"), {
      target: { value: "5" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(screen.getByText("Showing 1 of 2 reviews")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));

    expect(download).toHaveBeenCalledWith("/api/targets/1/reviews/export");

    expect(screen.getByRole("button", { name: "Exporting..." })).toBeDisabled();
  });

  // S3-017: Failed downloads display a friendly error.
  it("shows an error when CSV export fails", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([review(1)]);

    api.download = vi.fn(async () => {
      throw new ApiError(
        500,
        "unexpected",
        "We couldn't export reviews right now.",
      );
    });

    renderList(api);

    fireEvent.click(await screen.findByRole("button", { name: "Export CSV" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "We couldn't export reviews right now.",
    );

    expect(screen.getByRole("button", { name: "Export CSV" })).toBeEnabled();
  });
});

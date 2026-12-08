// Sprint 3 team feature: S3-EXT-02 review media gallery.
// Search a story ID (for example S3-016) to find its tests. Map: docs/testing.md
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../api/client";
import type { MediaGalleryItem } from "../api/media";
import ReviewMediaPanel from "./ReviewMediaPanel";

const SAMPLE_ITEMS: MediaGalleryItem[] = [
  {
    review_id: 10,
    image_url: "https://lh3.googleusercontent.com/p/latte=w800",
    reviewer_name: "Alice",
    rating: 5,
    review_date: "2026-03-01",
    review_text: "Great latte art and friendly staff.",
    source_url: "https://www.google.com/maps/place/Sample+Cafe",
    is_pinned: false,
    pin_id: null,
    analyst_note: null,
  },
  {
    review_id: 11,
    image_url: "https://lh3.googleusercontent.com/p/patio=w800",
    reviewer_name: "Bob",
    rating: 3,
    review_date: "2026-03-05",
    review_text: "Nice patio but very crowded at lunch.",
    source_url: "https://www.google.com/maps/place/Sample+Cafe",
    is_pinned: true,
    pin_id: 42,
    analyst_note: "Crowded seating area",
  },
];

function makeApi(handlers: {
  get?: () => Promise<MediaGalleryItem[]>;
  post?: () => Promise<unknown>;
  patch?: () => Promise<unknown>;
  del?: () => Promise<void>;
}): ApiClient {
  const request = vi.fn(async (_path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (method === "GET") return handlers.get ? handlers.get() : [];
    if (method === "POST") return handlers.post ? handlers.post() : null;
    if (method === "PATCH") return handlers.patch ? handlers.patch() : null;
    if (method === "DELETE") return handlers.del ? handlers.del() : undefined;
    return null;
  }) as unknown as ApiClient["request"];

  return {
    request,
    download: vi.fn(),
  };
}

describe("ReviewMediaPanel", () => {
  // S3-EXT-02: shows photos, details, safe source links and tabs
  it("renders review photos, metadata, safe source links, and filter tabs", async () => {
    const api = makeApi({ get: async () => SAMPLE_ITEMS });

    render(
      <ReviewMediaPanel
        api={api}
        targetId="1"
        targetName="Sample Cafe"
        refreshKey={0}
      />,
    );

    expect(await screen.findByText("Alice")).toBeInTheDocument();
    expect(screen.getByText("Bob")).toBeInTheDocument();
    expect(
      screen.getByText("Great latte art and friendly staff."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Nice patio but very crowded at lunch."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Crowded seating area/)).toBeInTheDocument();

    const sourceLinks = screen.getAllByRole("link", {
      name: "View on Google Maps",
    });
    expect(sourceLinks[0]).toHaveAttribute(
      "href",
      "https://www.google.com/maps/place/Sample+Cafe",
    );
    expect(sourceLinks[0]).toHaveAttribute("target", "_blank");
    expect(sourceLinks[0]).toHaveAttribute("rel", "noopener noreferrer");

    fireEvent.click(screen.getByRole("tab", { name: /Pinned evidence/i }));
    expect(screen.queryByText("Alice")).not.toBeInTheDocument();
    expect(screen.getByText("Bob")).toBeInTheDocument();
  });

  // S3-EXT-02: photos can be pinned, annotated and unpinned
  it("pins, annotates, and unpins review photos", async () => {
    const api = makeApi({
      get: async () => [SAMPLE_ITEMS[0]],
      post: async () => ({
        id: 99,
        target_id: 1,
        review_id: 10,
        image_url: SAMPLE_ITEMS[0].image_url,
        analyst_note: null,
        created_at: "2026-03-10T00:00:00Z",
      }),
      patch: async () => ({
        id: 99,
        target_id: 1,
        review_id: 10,
        image_url: SAMPLE_ITEMS[0].image_url,
        analyst_note: "Signature drink",
        created_at: "2026-03-10T00:00:00Z",
      }),
      del: async () => undefined,
    });

    render(
      <ReviewMediaPanel
        api={api}
        targetId="1"
        targetName="Sample Cafe"
        refreshKey={0}
      />,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "Pin evidence" }),
    );

    const noteInput = await screen.findByLabelText("Analyst note");
    fireEvent.change(noteInput, { target: { value: "Signature drink" } });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));

    await waitFor(() => {
      expect(screen.queryByLabelText("Analyst note")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Signature drink")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Unpin" }));
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Pin evidence" }),
      ).toBeInTheDocument();
    });
  });

  // S3-EXT-02: empty state and API errors are shown safely
  it("shows a clean empty state and surfaces API errors safely", async () => {
    const emptyApi = makeApi({ get: async () => [] });
    const { rerender } = render(
      <ReviewMediaPanel
        api={emptyApi}
        targetId="1"
        targetName="Empty Cafe"
        refreshKey={0}
      />,
    );

    expect(
      await screen.findByText("No review photos available yet"),
    ).toBeInTheDocument();

    const failingApi = makeApi({
      get: async () => {
        throw new ApiError(500, "unexpected", "Could not load photos.");
      },
    });
    rerender(
      <ReviewMediaPanel
        api={failingApi}
        targetId="2"
        targetName="Broken Cafe"
        refreshKey={0}
      />,
    );

    expect(
      await screen.findByText("Could not load photos."),
    ).toBeInTheDocument();
  });
});

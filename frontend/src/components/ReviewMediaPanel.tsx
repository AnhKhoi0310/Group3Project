import { useEffect, useState } from "react";
import { ApiError, type ApiClient } from "../api/client";
import {
  isSafeHttpUrl,
  listTargetMedia,
  pinTargetMedia,
  unpinTargetMedia,
  updateTargetMediaPinNote,
  type MediaGalleryItem,
} from "../api/media";
import Button from "./Button";
import ErrorMessage from "./ErrorMessage";
import PhotoLightbox, { type Photo } from "./PhotoLightbox";
import Stars from "./Stars";

const UNEXPECTED =
  "We couldn't load review photos right now. Please try again.";
const ACTION_ERROR = "We couldn't update that photo pin. Please try again.";

type FilterMode = "all" | "pinned";

interface Props {
  api: ApiClient;
  targetId: string;
  targetName: string;
  refreshKey: number;
}

function itemKey(
  item: Pick<MediaGalleryItem, "review_id" | "image_url">,
): string {
  return `${item.review_id}:${item.image_url}`;
}

export default function ReviewMediaPanel({
  api,
  targetId,
  targetName,
  refreshKey,
}: Props) {
  const [items, setItems] = useState<MediaGalleryItem[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [filter, setFilter] = useState<FilterMode>("all");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    setItems(null);
    setLoadError("");
    setActionError("");
    setFilter("all");
    setEditingKey(null);
    setLightboxIndex(null);

    listTargetMedia(api, targetId)
      .then((data) => {
        if (!active) return;
        const safeItems = Array.isArray(data)
          ? data.filter((item) => isSafeHttpUrl(item.image_url))
          : [];
        setItems(safeItems);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setLoadError(caught instanceof ApiError ? caught.message : UNEXPECTED);
      });

    return () => {
      active = false;
    };
  }, [api, targetId, refreshKey]);

  async function handlePin(item: MediaGalleryItem) {
    const key = itemKey(item);
    if (busyKey) return;
    setBusyKey(key);
    setActionError("");

    try {
      const pin = await pinTargetMedia(api, targetId, {
        review_id: item.review_id,
        image_url: item.image_url,
      });
      setItems((current) =>
        current
          ? current.map((entry) =>
              itemKey(entry) === key
                ? {
                    ...entry,
                    is_pinned: true,
                    pin_id: pin.id,
                    analyst_note: pin.analyst_note,
                  }
                : entry,
            )
          : current,
      );
      setEditingKey(key);
      setNoteDraft(pin.analyst_note ?? "");
    } catch (caught) {
      setActionError(
        caught instanceof ApiError ? caught.message : ACTION_ERROR,
      );
    } finally {
      setBusyKey(null);
    }
  }

  async function handleUnpin(item: MediaGalleryItem) {
    if (item.pin_id === null || busyKey) return;
    const key = itemKey(item);
    setBusyKey(key);
    setActionError("");

    try {
      await unpinTargetMedia(api, targetId, item.pin_id);
      setItems((current) =>
        current
          ? current.map((entry) =>
              itemKey(entry) === key
                ? {
                    ...entry,
                    is_pinned: false,
                    pin_id: null,
                    analyst_note: null,
                  }
                : entry,
            )
          : current,
      );
      if (editingKey === key) {
        setEditingKey(null);
        setNoteDraft("");
      }
    } catch (caught) {
      setActionError(
        caught instanceof ApiError ? caught.message : ACTION_ERROR,
      );
    } finally {
      setBusyKey(null);
    }
  }

  async function handleSaveNote(item: MediaGalleryItem) {
    if (item.pin_id === null || busyKey) return;
    const key = itemKey(item);
    setBusyKey(key);
    setActionError("");

    try {
      const updated = await updateTargetMediaPinNote(
        api,
        targetId,
        item.pin_id,
        noteDraft.trim() || null,
      );
      setItems((current) =>
        current
          ? current.map((entry) =>
              itemKey(entry) === key
                ? { ...entry, analyst_note: updated.analyst_note }
                : entry,
            )
          : current,
      );
      setEditingKey(null);
    } catch (caught) {
      setActionError(
        caught instanceof ApiError ? caught.message : ACTION_ERROR,
      );
    } finally {
      setBusyKey(null);
    }
  }

  const allItems = items ?? [];
  const pinnedItems = allItems.filter((item) => item.is_pinned);
  const visibleItems = filter === "pinned" ? pinnedItems : allItems;

  const lightboxPhotos: Photo[] = visibleItems.map((item) => ({
    url: item.image_url,
    caption: `${item.reviewer_name ?? "Anonymous"}, ${item.rating} out of 5`,
  }));

  return (
    <section
      aria-labelledby="review-media-heading"
      className="space-y-4 rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-700 dark:bg-slate-900"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="review-media-heading" className="text-lg font-semibold">
            Review media for {targetName}
          </h2>
          <p className="text-sm text-slate-600 dark:text-slate-400">
            Browse customer-uploaded photos, pin key visual evidence, and verify
            the original listing.
          </p>
        </div>

        {items && items.length > 0 && (
          <div
            role="tablist"
            aria-label="Filter review media"
            className="inline-flex rounded-lg border border-slate-200 bg-slate-50 dark:border-slate-700 dark:bg-slate-800 p-1 text-sm dark:border-slate-700 dark:bg-slate-800"
          >
            <button
              type="button"
              role="tab"
              aria-selected={filter === "all"}
              onClick={() => {
                setFilter("all");
                setLightboxIndex(null);
              }}
              className={`rounded-md px-3 py-1 font-medium transition ${
                filter === "all"
                  ? "bg-white text-slate-900 shadow-xs dark:bg-indigo-950 dark:text-indigo-200"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
              }`}
            >
              All photos ({allItems.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={filter === "pinned"}
              onClick={() => {
                setFilter("pinned");
                setLightboxIndex(null);
              }}
              className={`rounded-md px-3 py-1 font-medium transition ${
                filter === "pinned"
                  ? "bg-white text-slate-900 shadow-xs dark:bg-indigo-950 dark:text-indigo-200"
                  : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
              }`}
            >
              Pinned evidence ({pinnedItems.length})
            </button>
          </div>
        )}
      </div>

      {loadError && <ErrorMessage message={loadError} />}
      {actionError && <ErrorMessage message={actionError} />}

      {!loadError && items === null && (
        <p className="text-sm text-slate-600 dark:text-slate-400">
          Loading review photos…
        </p>
      )}

      {items && items.length === 0 && (
        <div className="rounded-md border border-dashed border-slate-200 bg-slate-50 p-5 text-sm text-slate-600 dark:text-slate-400">
          <p className="font-medium text-slate-800 dark:text-slate-100">
            No review photos available yet
          </p>
          <p className="mt-1">
            Customer-uploaded photos from ingested reviews will appear here so
            you can pin visual evidence.
          </p>
        </div>
      )}

      {items && items.length > 0 && visibleItems.length === 0 && (
        <p className="rounded-md border border-slate-200 bg-slate-50 dark:border-slate-700 dark:bg-slate-800 p-4 text-sm text-slate-600 dark:text-slate-400">
          No pinned evidence yet. Switch to All photos to pin key customer
          photos.
        </p>
      )}

      {visibleItems.length > 0 && (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {visibleItems.map((item, index) => {
            const key = itemKey(item);
            const isBusy = busyKey === key;
            const isEditing = editingKey === key;
            const safeSource = isSafeHttpUrl(item.source_url)
              ? item.source_url
              : null;

            return (
              <li
                key={key}
                className={`flex flex-col justify-between overflow-hidden rounded-lg border bg-white dark:bg-slate-800 ${
                  item.is_pinned
                    ? "border-indigo-300 ring-1 ring-indigo-200 dark:border-indigo-600 dark:ring-indigo-700"
                    : "border-slate-200 dark:border-slate-700"
                }`}
              >
                <div>
                  <div className="relative h-44 w-full bg-slate-100">
                    <button
                      type="button"
                      onClick={() => setLightboxIndex(index)}
                      aria-label={`Inspect photo from ${item.reviewer_name ?? "Anonymous"}`}
                      className="group h-full w-full overflow-hidden focus-visible:outline-2 focus-visible:outline-indigo-600"
                    >
                      <img
                        src={item.image_url}
                        alt={`Review photo by ${item.reviewer_name ?? "Anonymous"}`}
                        loading="lazy"
                        referrerPolicy="no-referrer"
                        className="h-full w-full object-cover transition duration-200 group-hover:scale-105"
                      />
                    </button>
                    {item.is_pinned && (
                      <span className="absolute left-2.5 top-2.5 rounded-full bg-indigo-600 px-2.5 py-0.5 text-xs font-medium text-white shadow-xs">
                        Pinned
                      </span>
                    )}
                  </div>

                  <div className="space-y-2 p-3.5 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium text-slate-900 dark:text-slate-100">
                        {item.reviewer_name ?? "Anonymous"}
                      </span>
                      <Stars rating={item.rating} className="text-xs" />
                    </div>

                    {item.review_date && (
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        {item.review_date}
                      </p>
                    )}

                    {item.review_text && (
                      <p className="line-clamp-2 text-xs text-slate-600 dark:text-slate-300">
                        {item.review_text}
                      </p>
                    )}

                    {item.is_pinned && !isEditing && item.analyst_note && (
                      <p className="rounded-md bg-indigo-50/70 p-2 text-xs text-slate-700 dark:bg-indigo-950/50 dark:text-slate-200">
                        <span className="font-semibold text-indigo-950 dark:text-indigo-200">
                          Note:{" "}
                        </span>
                        {item.analyst_note}
                      </p>
                    )}

                    {item.is_pinned && isEditing && (
                      <div className="space-y-2 pt-1">
                        <label
                          htmlFor={`note-${key}`}
                          className="block text-xs font-medium text-slate-700 dark:text-slate-300"
                        >
                          Analyst note
                        </label>
                        <textarea
                          id={`note-${key}`}
                          rows={2}
                          maxLength={500}
                          value={noteDraft}
                          onChange={(e) => setNoteDraft(e.target.value)}
                          placeholder="Add context for this photo…"
                          className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-xs dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100 focus:border-indigo-500 focus:outline-none"
                        />
                        <div className="flex items-center gap-2">
                          <Button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleSaveNote(item)}
                          >
                            Save note
                          </Button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => setEditingKey(null)}
                            className="text-xs font-medium text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 bg-slate-50/70 px-3.5 py-2.5 text-xs dark:border-slate-700 dark:bg-slate-900/60">
                  <div className="flex items-center gap-2">
                    {!item.is_pinned ? (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handlePin(item)}
                        className="font-medium text-indigo-700 hover:underline disabled:opacity-50 dark:text-indigo-300 dark:hover:text-indigo-200"
                      >
                        Pin evidence
                      </button>
                    ) : (
                      <>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleUnpin(item)}
                          className="font-medium text-rose-700 hover:underline disabled:opacity-50 dark:text-rose-300"
                        >
                          Unpin
                        </button>
                        {!isEditing && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => {
                              setEditingKey(key);
                              setNoteDraft(item.analyst_note ?? "");
                            }}
                            className="font-medium text-slate-700 hover:underline disabled:opacity-50 dark:text-slate-300"
                          >
                            {item.analyst_note ? "Edit note" : "Add note"}
                          </button>
                        )}
                      </>
                    )}
                  </div>

                  {safeSource && (
                    <a
                      href={safeSource}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-medium text-slate-700 hover:text-indigo-700 hover:underline dark:text-slate-300 dark:hover:text-indigo-200"
                    >
                      View on Google Maps
                    </a>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {lightboxIndex !== null && (
        <PhotoLightbox
          photos={lightboxPhotos}
          index={lightboxIndex}
          onClose={() => setLightboxIndex(null)}
          onNavigate={setLightboxIndex}
        />
      )}
    </section>
  );
}

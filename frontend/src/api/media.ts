import type { ApiClient } from "./client";

export interface MediaGalleryItem {
  review_id: number;
  image_url: string;
  reviewer_name: string | null;
  rating: number;
  review_date: string | null;
  review_text: string;
  source_url: string;
  is_pinned: boolean;
  pin_id: number | null;
  analyst_note: string | null;
}

export interface MediaPin {
  id: number;
  target_id: number;
  review_id: number;
  image_url: string;
  analyst_note: string | null;
  created_at: string;
}

export function isSafeHttpUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export function listTargetMedia(
  api: ApiClient,
  targetId: string,
): Promise<MediaGalleryItem[]> {
  return api.request<MediaGalleryItem[]>(`/api/targets/${targetId}/media`);
}

export function pinTargetMedia(
  api: ApiClient,
  targetId: string,
  payload: {
    review_id: number;
    image_url: string;
    analyst_note?: string | null;
  },
): Promise<MediaPin> {
  return api.request<MediaPin>(`/api/targets/${targetId}/media/pins`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateTargetMediaPinNote(
  api: ApiClient,
  targetId: string,
  pinId: number,
  analystNote: string | null,
): Promise<MediaPin> {
  return api.request<MediaPin>(`/api/targets/${targetId}/media/pins/${pinId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ analyst_note: analystNote }),
  });
}

export function unpinTargetMedia(
  api: ApiClient,
  targetId: string,
  pinId: number,
): Promise<void> {
  return api.request<void>(`/api/targets/${targetId}/media/pins/${pinId}`, {
    method: "DELETE",
  });
}

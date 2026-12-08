import type { ApiClient } from "./client";

export interface AnalysisTarget {
  id: number;
  name: string;
  platform: string;
  source_url: string;
  website_url?: string | null;
  website_status?: "found" | "not_found";
  created_at: string;
}

export interface NewTarget {
  name: string;
  source_url: string;
}

export function createTarget(
  api: ApiClient,
  input: NewTarget,
): Promise<AnalysisTarget> {
  return api.request<AnalysisTarget>("/api/targets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export function listTargets(api: ApiClient): Promise<AnalysisTarget[]> {
  return api.request<AnalysisTarget[]>("/api/targets");
}

export function getTarget(
  api: ApiClient,
  targetId: string,
): Promise<AnalysisTarget> {
  return api.request<AnalysisTarget>(
    `/api/targets/${encodeURIComponent(targetId)}`,
  );
}

/** Rename an analysis. Only the display name changes (S3-002). */
export function renameTarget(
  api: ApiClient,
  targetId: number,
  name: string,
): Promise<AnalysisTarget> {
  return api.request<AnalysisTarget>(
    `/api/targets/${encodeURIComponent(String(targetId))}/name`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    },
  );
}

/** Delete an owned analysis with its reviews and ingestion history (S3-005). */
export function deleteTarget(api: ApiClient, targetId: number): Promise<void> {
  return api.request<void>(
    `/api/targets/${encodeURIComponent(String(targetId))}`,
    { method: "DELETE" },
  );
}

/** Save As: a separate copy of an analysis under a new name (S3-003). */
export function copyTarget(
  api: ApiClient,
  targetId: number,
  name: string,
): Promise<AnalysisTarget> {
  return api.request<AnalysisTarget>(
    `/api/targets/${encodeURIComponent(String(targetId))}/copy`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    },
  );
}

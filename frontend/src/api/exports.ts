import type { ApiClient } from "./client";

/** Download the human-readable Markdown export for an owned saved analysis. */
export function exportAnalysisMarkdown(
  api: ApiClient,
  targetId: number,
): Promise<Blob> {
  return api.download(
    `/api/targets/${encodeURIComponent(String(targetId))}/analysis/export`,
  );
}

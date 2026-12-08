import type { ApiClient } from "./client";

export type AnswerStatus = "answered" | "insufficient_evidence" | "declined";

export interface EvidenceReview {
  id: number;
  rating: number;
  text: string;
  reviewer_name: string | null;
  review_date: string | null;
  reviewer_avatar_url?: string | null;
  image_urls?: string[];
}

export interface QuestionAnswer {
  id?: number;
  target_id: number;
  target_name: string;
  status: AnswerStatus;
  answer: string;
  reviews_used: number;
  reviews_total: number;
  evidence: EvidenceReview[];
  created_at?: string;
}

export interface PersistedQuestionExchange extends QuestionAnswer {
  id: number;
  question: string;
  created_at: string;
}

export function listQuestionHistory(
  api: ApiClient,
  targetId: string,
): Promise<PersistedQuestionExchange[]> {
  return api.request<PersistedQuestionExchange[]>(
    `/api/targets/${encodeURIComponent(targetId)}/questions`,
  );
}

export function clearQuestionHistory(
  api: ApiClient,
  targetId: string,
): Promise<void> {
  return api.request<void>(
    `/api/targets/${encodeURIComponent(targetId)}/questions`,
    {
      method: "DELETE",
    },
  );
}

export function askQuestion(
  api: ApiClient,
  targetId: string,
  question: string,
  useWebsiteContext = false,
): Promise<QuestionAnswer> {
  return api.request<QuestionAnswer>(
    `/api/targets/${encodeURIComponent(targetId)}/questions`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(
        useWebsiteContext
          ? { question, use_website_context: true }
          : { question },
      ),
    },
  );
}

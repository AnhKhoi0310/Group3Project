// Sprint 2: S2-009 Q&A interface basics, S2-011/012 answer display.
// Sprint 3: S3-007 restore persisted Q&A history when reopening or switching targets.
// Search a story ID (for example S2-016) to find its tests. Map: docs/testing.md
import { fireEvent, render, screen } from "@testing-library/react";
import { ApiError } from "../api/client";
import type { QuestionAnswer } from "../api/questions";
import { createFakeApi } from "../test/fakeAuth";
import QuestionPanel from "./QuestionPanel";

function answer(overrides: Partial<QuestionAnswer> = {}): QuestionAnswer {
  return {
    target_id: 1,
    target_name: "Example Cafe",
    status: "answered",
    answer: "Customers love the espresso.",
    reviews_used: 2,
    reviews_total: 2,
    evidence: [
      {
        id: 7,
        rating: 5,
        text: "Best espresso in town.",
        reviewer_name: "Sam",
        review_date: null,
      },
    ],
    ...overrides,
  };
}

function renderPanel(
  api = createFakeApi(),
  options: { history?: unknown[]; websiteAvailable?: boolean } = {},
) {
  if (!api.request.getMockImplementation()) {
    api.request.mockImplementation(
      async (_path: string, init?: RequestInit) => {
        if (!init?.method || init.method === "GET") {
          return options.history ?? [];
        }
        return answer();
      },
    );
  }
  render(
    <QuestionPanel
      api={api}
      targetId="1"
      targetName="Example Cafe"
      reviewCount={2}
      websiteAvailable={options.websiteAvailable}
    />,
  );
  return api;
}

function ask(text: string) {
  fireEvent.change(screen.getByLabelText("Your question"), {
    target: { value: text },
  });
  fireEvent.click(screen.getByRole("button", { name: "Ask ReviewLens" }));
}

describe("QuestionPanel", () => {
  it("includes website context only when the user checks the opt-in box", async () => {
    const api = createFakeApi();
    renderPanel(api, { websiteAvailable: true });

    const checkbox = await screen.findByRole("checkbox", {
      name: "Include business website in this answer",
    });
    expect(checkbox).not.toBeChecked();

    fireEvent.click(checkbox);
    expect(checkbox).toBeChecked();

    ask("What does the business offer?");

    expect(api.request).toHaveBeenCalledWith("/api/targets/1/questions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: "What does the business offer?",
        use_website_context: true,
      }),
    });
  });

  // S2-009, S2-017: the chat names the active target
  it("names the active target", () => {
    renderPanel();

    expect(
      screen.getByRole("heading", { name: "Ask about Example Cafe" }),
    ).toBeVisible();
  });

  // S2-009, S2-011: a question is sent and the answer shows with its evidence
  it("sends the trimmed question and shows the answer with its evidence", async () => {
    const api = createFakeApi();
    let resolve: (value: QuestionAnswer) => void = () => {};
    api.request.mockImplementation((_path: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        return new Promise((r) => (resolve = r));
      }
      return Promise.resolve([]);
    });
    renderPanel(api);

    ask("  What do people like?  ");

    expect(
      screen.getByRole("button", { name: "Reading the reviews…" }),
    ).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Reading the reviews for Example Cafe",
    );
    expect(api.request).toHaveBeenCalledWith("/api/targets/1/questions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: "What do people like?" }),
    });

    resolve(answer());

    expect(
      await screen.findByText("Customers love the espresso."),
    ).toBeVisible();
    expect(screen.getByTestId("qa-status")).toHaveTextContent(
      "Answer from the reviews",
    );
    expect(
      screen.getByText("Based on 2 reviews for Example Cafe."),
    ).toBeVisible();
    expect(screen.getByText("Best espresso in town.")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Ask ReviewLens" }),
    ).toBeEnabled();
  });

  // S2-012: insufficient evidence has its own label
  it("makes a lack of evidence clear", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue(
      answer({
        status: "insufficient_evidence",
        answer: "The reviews don't mention parking.",
        evidence: [],
      }),
    );
    renderPanel(api);

    ask("Is parking safe at night?");

    expect(await screen.findByTestId("qa-status")).toHaveTextContent(
      "Not enough evidence in the reviews",
    );
    expect(
      screen.queryByText("Reviews this answer is based on"),
    ).not.toBeInTheDocument();
  });

  // S2-020: no reviews shows its own message
  it("says when there are no successfully ingested reviews", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue(
      answer({
        status: "insufficient_evidence",
        answer:
          "No successfully ingested reviews are available for this target. Complete a successful review ingestion before asking ReviewLens questions.",
        reviews_used: 0,
        reviews_total: 0,
        evidence: [],
      }),
    );
    renderPanel(api);

    ask("What do people like?");

    expect(await screen.findByTestId("qa-status")).toHaveTextContent(
      "No reviews to analyze yet",
    );
    expect(
      await screen.findByText(
        "No successfully ingested reviews are available for this target. Complete a successful review ingestion before asking ReviewLens questions.",
      ),
    ).toBeVisible();
    expect(screen.queryByText(/^Based on/)).not.toBeInTheDocument();
  });

  // S2-014, S2-015: declined questions are labeled out of scope
  it("labels a declined question as out of scope", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue(
      answer({
        status: "declined",
        answer: "I can only discuss these reviews.",
        evidence: [],
      }),
    );
    renderPanel(api);

    ask("Who is the president?");

    expect(await screen.findByTestId("qa-status")).toHaveTextContent(
      "Outside ReviewLens's scope",
    );
  });

  // S2-010: the answer says when only the newest reviews were used
  it("notes when only the most recent reviews were used", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue(
      answer({ reviews_used: 200, reviews_total: 260 }),
    );
    renderPanel(api);

    ask("What do people like?");

    expect(
      await screen.findByText(
        "Based on the 200 most recent of 260 reviews for Example Cafe.",
      ),
    ).toBeVisible();
  });

  // S2-009: a blank question isn't sent
  it("asks for a question instead of sending a blank one", () => {
    const api = renderPanel();

    ask("   ");

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Type a question about this target's reviews.",
    );
    expect(screen.getByLabelText("Your question")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    expect(api.request).not.toHaveBeenCalledWith(
      "/api/targets/1/questions",
      expect.objectContaining({ method: "POST" }),
    );
  });

  // S2-009: the server's validation message shows on the field
  it("shows the server's field message on the question", async () => {
    const api = createFakeApi();
    api.request.mockRejectedValue(
      new ApiError(422, "validation_error", "Please correct the fields.", {
        question: "Use 1000 characters or fewer.",
      }),
    );
    renderPanel(api);

    ask("Too long");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Use 1000 characters or fewer.",
    );
  });

  // S2-009: a failed AI request shows a friendly error
  it("shows a friendly error when the AI request fails", async () => {
    const api = createFakeApi();
    api.request.mockRejectedValue(
      new ApiError(504, "qa_timeout", "ReviewLens took too long to answer."),
    );
    renderPanel(api);

    ask("What do people like?");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "ReviewLens took too long to answer.",
    );
    expect(screen.queryByTestId("qa-result")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Ask ReviewLens" }),
    ).toBeEnabled();
  });

  // S2-009: unexpected failures show a generic message
  it("falls back to a generic message for unexpected failures", async () => {
    const api = createFakeApi();
    api.request.mockRejectedValue(new Error("boom"));
    renderPanel(api);

    ask("What do people like?");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "ReviewLens couldn't answer that right now. Please try again.",
    );
  });

  // S2-011: long cited reviews are shortened
  it("shortens very long evidence reviews", async () => {
    const api = createFakeApi();
    const long = "a".repeat(400);
    api.request.mockResolvedValue(
      answer({
        evidence: [
          {
            id: 1,
            rating: 4,
            text: long,
            reviewer_name: null,
            review_date: null,
          },
        ],
      }),
    );
    renderPanel(api);

    ask("What do people like?");

    expect(await screen.findByText(`${"a".repeat(220)}…`)).toBeVisible();
    expect(screen.getByText(/Anonymous/)).toBeVisible();
  });

  // S3-007 / S3-BR-010, S3-BR-011: restores saved Q&A history when reopening a target
  it("restores persisted Q&A history in chronological order when reopening", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([
      {
        id: 10,
        target_id: 1,
        target_name: "Example Cafe",
        question: "First saved question?",
        status: "answered",
        answer: "First saved answer.",
        reviews_used: 2,
        reviews_total: 2,
        evidence: [
          {
            id: 7,
            rating: 5,
            text: "Best espresso in town.",
            reviewer_name: "Sam",
            review_date: null,
          },
        ],
        created_at: "2026-12-01T10:00:00Z",
      },
      {
        id: 11,
        target_id: 1,
        target_name: "Example Cafe",
        question: "Second saved question?",
        status: "insufficient_evidence",
        answer: "No reviews mention parking.",
        reviews_used: 2,
        reviews_total: 2,
        evidence: [],
        created_at: "2026-12-01T10:05:00Z",
      },
    ]);

    renderPanel(api);

    expect(await screen.findByText("First saved question?")).toBeVisible();
    expect(screen.getByText("First saved answer.")).toBeVisible();
    expect(screen.getByText("Best espresso in town.")).toBeVisible();
    expect(screen.getByText("Second saved question?")).toBeVisible();
    expect(screen.getByText("No reviews mention parking.")).toBeVisible();
    expect(api.request).toHaveBeenCalledWith("/api/targets/1/questions");
  });

  // S3-007 / S3-BR-013: empty history shows welcome state; history failure still allows asking
  it("shows empty welcome state when no prior history exists and still allows asking if history load fails", async () => {
    const api = createFakeApi();
    api.request.mockImplementation(
      async (_path: string, init?: RequestInit) => {
        if (init?.method === "POST") {
          return answer({ answer: "Fresh answer after history error." });
        }
        throw new Error("history unavailable");
      },
    );

    renderPanel(api);

    expect(
      await screen.findByText("Previous Q&A history couldn't be loaded."),
    ).toBeVisible();
    expect(
      screen.getByText(/I've read the 2 Google Maps reviews of Example Cafe/),
    ).toBeVisible();

    ask("What do customers like?");

    expect(
      await screen.findByText("Fresh answer after history error."),
    ).toBeVisible();
  });

  // S3-007 / S3-BR-010: switching targets loads the new target's history without leaking old entries
  it("switches Q&A history cleanly when changing the active target", async () => {
    const api = createFakeApi();
    api.request.mockImplementation(async (path: string) => {
      if (path === "/api/targets/1/questions") {
        return [
          {
            id: 1,
            target_id: 1,
            target_name: "Example Cafe",
            question: "Cafe question?",
            status: "answered",
            answer: "Cafe answer.",
            reviews_used: 2,
            reviews_total: 2,
            evidence: [],
            created_at: "2026-12-01T10:00:00Z",
          },
        ];
      }
      return [
        {
          id: 2,
          target_id: 2,
          target_name: "Harbor Bakery",
          question: "Bakery question?",
          status: "answered",
          answer: "Bakery answer.",
          reviews_used: 3,
          reviews_total: 3,
          evidence: [],
          created_at: "2026-12-01T11:00:00Z",
        },
      ];
    });

    const { rerender } = render(
      <QuestionPanel
        key="1"
        api={api}
        targetId="1"
        targetName="Example Cafe"
        reviewCount={2}
      />,
    );

    expect(await screen.findByText("Cafe answer.")).toBeVisible();

    rerender(
      <QuestionPanel
        key="2"
        api={api}
        targetId="2"
        targetName="Harbor Bakery"
        reviewCount={3}
      />,
    );

    expect(await screen.findByText("Bakery answer.")).toBeVisible();
    expect(screen.queryByText("Cafe answer.")).not.toBeInTheDocument();
  });
});

// S3-008 / S3-BR-012: clears persisted Q&A history via DELETE without affecting target reviews
it("clears persisted Q&A history via DELETE and surfaces errors if clearing fails", async () => {
  const api = createFakeApi();
  let failDelete = true;
  api.request.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "DELETE") {
      if (failDelete) {
        throw new ApiError(
          500,
          "unexpected",
          "Something went wrong on our side. Please try again.",
        );
      }
      return undefined;
    }
    return [
      {
        id: 10,
        target_id: 1,
        target_name: "Example Cafe",
        question: "Saved question to clear?",
        status: "answered",
        answer: "Saved answer to clear.",
        reviews_used: 2,
        reviews_total: 2,
        evidence: [],
        created_at: "2026-12-01T10:00:00Z",
      },
    ];
  });

  renderPanel(api);

  expect(await screen.findByText("Saved answer to clear.")).toBeVisible();

  // First attempt fails: entries stay visible and error message appears
  fireEvent.click(screen.getByRole("button", { name: "Clear Q&A history" }));
  expect(
    await screen.findByText(
      "Something went wrong on our side. Please try again.",
    ),
  ).toBeVisible();
  expect(screen.getByText("Saved answer to clear.")).toBeVisible();

  // Second attempt succeeds: DELETE called and history cleared
  failDelete = false;
  fireEvent.click(screen.getByRole("button", { name: "Clear Q&A history" }));

  expect(
    await screen.findByText(
      /I've read the 2 Google Maps reviews of Example Cafe/,
    ),
  ).toBeVisible();
  expect(screen.queryByText("Saved answer to clear.")).not.toBeInTheDocument();
  expect(api.request).toHaveBeenCalledWith("/api/targets/1/questions", {
    method: "DELETE",
  });
});

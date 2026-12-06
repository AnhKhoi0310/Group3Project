// Sprint 3: S3-001 sidebar, S3-003 Save As, S3-004 reopen, S3-005 delete.
// Search a story ID (for example S3-005) to find its tests.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { ApiError } from "../api/client";
import type { AnalysisTarget } from "../api/targets";
import { AuthProvider } from "../auth/AuthContext";
import TargetsPage from "../pages/TargetsPage";
import { createFakeApi, createFakeAuth, USER_A } from "../test/fakeAuth";
import AnalysisActions from "./AnalysisActions";
import AnalysisSidebar from "./AnalysisSidebar";

function target(id: number, name: string): AnalysisTarget {
  return {
    id,
    name,
    platform: "google_maps",
    source_url: `https://www.google.com/maps/place/${id}/data=!1s0x1:0x2`,
    created_at: "2026-12-01T00:00:00",
  };
}

const JOES = target(1, "Joe's Pizza");
const CAFE = target(2, "Blue Bottle Mint Plaza");

/** Shows where navigation went, so tests can check it. */
function Landing() {
  const location = useLocation();
  return (
    <p data-testid="landed">
      {location.pathname} {JSON.stringify(location.state)}
    </p>
  );
}

function renderAt(ui: React.ReactNode, path = "/targets/1") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/targets/1" element={ui} />
        <Route path="*" element={<Landing />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("AnalysisSidebar", () => {
  // S3-001: the sidebar lists the user's analyses by name, active one marked
  it("lists analyses by name and marks the open one", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([CAFE, JOES]);
    renderAt(<AnalysisSidebar api={api} activeTargetId={1} />);

    const nav = await screen.findByRole("navigation", {
      name: "Your analyses",
    });
    const links = within(nav)
      .getAllByRole("link")
      .filter((link) => link.textContent !== "+ New");
    expect(links.map((link) => link.textContent)).toEqual([
      "BPBlue Bottle Mint Plaza",
      "JPJoe's Pizza",
    ]);
    expect(
      within(nav).getByRole("link", { current: "page" }),
    ).toHaveTextContent("Joe's Pizza");
    expect(api.request).toHaveBeenCalledWith("/api/targets");
  });

  // S3-004: clicking an analysis reopens it in the workspace
  it("reopens an analysis from the sidebar", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([CAFE, JOES]);
    renderAt(<AnalysisSidebar api={api} activeTargetId={1} />);

    fireEvent.click(
      await screen.findByRole("link", { name: /Blue Bottle Mint Plaza/ }),
    );

    expect(screen.getByTestId("landed")).toHaveTextContent("/targets/2");
  });

  // S3-001: a rename (new refresh key) reloads the list
  it("reloads when the refresh key changes", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([JOES]);
    const view = render(
      <MemoryRouter>
        <AnalysisSidebar
          api={api}
          activeTargetId={1}
          refreshKey="Joe's Pizza"
        />
      </MemoryRouter>,
    );
    await screen.findByText("Joe's Pizza");

    api.request.mockResolvedValue([{ ...JOES, name: "Joe's - weekend" }]);
    view.rerender(
      <MemoryRouter>
        <AnalysisSidebar
          api={api}
          activeTargetId={1}
          refreshKey="Joe's - weekend"
        />
      </MemoryRouter>,
    );

    expect(await screen.findByText("Joe's - weekend")).toBeVisible();
  });

  // S3-001: a failed load says so instead of showing nothing
  it("says when the list can't load", async () => {
    const api = createFakeApi();
    api.request.mockRejectedValue(new ApiError(500, "unexpected", "nope"));
    renderAt(<AnalysisSidebar api={api} activeTargetId={1} />);

    expect(
      await screen.findByText("We couldn't load your analyses."),
    ).toBeVisible();
  });
});

describe("AnalysisActions: Save As", () => {
  // S3-003: Save As creates a copy with the new name and opens it
  it("saves a copy under a new name and opens it", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue(target(9, "Joe's - experiment"));
    renderAt(<AnalysisActions api={api} target={JOES} />);

    fireEvent.click(screen.getByRole("button", { name: "Save as…" }));
    const input = screen.getByLabelText("Name for the new analysis");
    expect(input).toHaveValue("Joe's Pizza (copy)");
    fireEvent.change(input, { target: { value: "  Joe's - experiment  " } });
    fireEvent.click(
      screen.getByRole("button", { name: "Save as new analysis" }),
    );

    expect(await screen.findByTestId("landed")).toHaveTextContent(
      '/targets/9 {"copiedFrom":"Joe\'s Pizza"}',
    );
    expect(api.request).toHaveBeenCalledWith("/api/targets/1/copy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "Joe's - experiment" }),
    });
  });

  // S3-003: a blank name is rejected before calling the server
  it("rejects a blank name", () => {
    const api = createFakeApi();
    renderAt(<AnalysisActions api={api} target={JOES} />);

    fireEvent.click(screen.getByRole("button", { name: "Save as…" }));
    fireEvent.change(screen.getByLabelText("Name for the new analysis"), {
      target: { value: "  " },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Save as new analysis" }),
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Enter a name for this analysis.",
    );
    expect(api.request).not.toHaveBeenCalled();
  });

  // S3-003: server errors stay in the dialog
  it.each([
    [
      new ApiError(422, "validation_error", "Fix.", { name: "Too long." }),
      "Too long.",
    ],
    [new Error("boom"), "Something went wrong on our side. Please try again."],
  ])("shows a failed save (%#)", async (failure, message) => {
    const api = createFakeApi();
    api.request.mockRejectedValue(failure);
    renderAt(<AnalysisActions api={api} target={JOES} />);

    fireEvent.click(screen.getByRole("button", { name: "Save as…" }));
    fireEvent.click(
      screen.getByRole("button", { name: "Save as new analysis" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByRole("dialog")).toBeVisible();
  });

  // S3-003: Cancel, the backdrop and Escape close without saving
  it("closes without saving", () => {
    const api = createFakeApi();
    renderAt(<AnalysisActions api={api} target={JOES} />);

    fireEvent.click(screen.getByRole("button", { name: "Save as…" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Save as…" }));
    fireEvent.click(screen.getByRole("dialog").parentElement!);
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Save as…" }));
    fireEvent.keyDown(screen.getByLabelText("Name for the new analysis"), {
      key: "Escape",
    });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.request).not.toHaveBeenCalled();
  });
});

describe("AnalysisActions: Delete", () => {
  // S3-005: delete needs the typed name, then removes and leaves the page
  it("deletes only after the name is typed", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue(undefined);
    renderAt(<AnalysisActions api={api} target={JOES} />);

    fireEvent.click(screen.getByRole("button", { name: "Delete analysis" }));
    const dialog = screen.getByRole("dialog", {
      name: "Delete this analysis?",
    });
    const confirm = within(dialog).getByRole("button", {
      name: "Delete analysis",
    });
    expect(confirm).toBeDisabled();

    fireEvent.change(
      screen.getByLabelText("Type the analysis name to confirm"),
      {
        target: { value: "Joe's" },
      },
    );
    expect(confirm).toBeDisabled();
    fireEvent.submit(confirm.closest("form")!);
    expect(api.request).not.toHaveBeenCalled();

    fireEvent.change(
      screen.getByLabelText("Type the analysis name to confirm"),
      {
        target: { value: "Joe's Pizza" },
      },
    );
    fireEvent.click(confirm);

    expect(await screen.findByTestId("landed")).toHaveTextContent(
      '/targets {"deletedName":"Joe\'s Pizza"}',
    );
    expect(api.request).toHaveBeenCalledWith("/api/targets/1", {
      method: "DELETE",
    });
  });

  // S3-005: a failed delete keeps the user on the analysis with a message
  it.each([
    [new ApiError(404, "target_not_found", "We couldn't find that target.")],
    [new Error("boom")],
  ])("shows a failed delete (%#)", async (failure) => {
    const api = createFakeApi();
    api.request.mockRejectedValue(failure);
    renderAt(<AnalysisActions api={api} target={JOES} />);

    fireEvent.click(screen.getByRole("button", { name: "Delete analysis" }));
    fireEvent.change(
      screen.getByLabelText("Type the analysis name to confirm"),
      {
        target: { value: "Joe's Pizza" },
      },
    );
    const dialog = screen.getByRole("dialog");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Delete analysis" }),
    );

    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.queryByTestId("landed")).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  // S3-005: the targets page confirms what was deleted
  it("confirms the deletion on the targets page", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue([CAFE]);
    render(
      <MemoryRouter
        initialEntries={[
          { pathname: "/targets", state: { deletedName: "Joe's Pizza" } },
        ]}
      >
        <AuthProvider client={createFakeAuth(USER_A)} api={api}>
          <Routes>
            <Route path="/targets" element={<TargetsPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Deleted Joe's Pizza and its saved reviews.",
    );
    expect(await screen.findByText("Blue Bottle Mint Plaza")).toBeVisible();
  });
});

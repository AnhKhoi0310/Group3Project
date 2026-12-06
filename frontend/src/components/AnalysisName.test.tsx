// Sprint 3: S3-002 renaming an analysis from the workspace header.
// Search a story ID (for example S3-002) to find its tests.
import { fireEvent, render, screen } from "@testing-library/react";
import { ApiError } from "../api/client";
import type { AnalysisTarget } from "../api/targets";
import { createFakeApi } from "../test/fakeAuth";
import AnalysisName from "./AnalysisName";

const TARGET: AnalysisTarget = {
  id: 7,
  name: "Joe's Pizza",
  platform: "google_maps",
  source_url: "https://www.google.com/maps/place/Joe's/data=!1s0x1:0x2",
  created_at: "2026-12-01T00:00:00",
};

function setup(api = createFakeApi()) {
  const onRenamed = vi.fn();
  render(<AnalysisName api={api} target={TARGET} onRenamed={onRenamed} />);
  return { api, onRenamed };
}

const nameInput = () => screen.getByLabelText("Analysis name");

describe("AnalysisName", () => {
  // S3-002: the name is the page heading with a Rename action
  it("shows the name as the heading", () => {
    setup();

    expect(
      screen.getByRole("heading", { level: 1, name: "Joe's Pizza" }),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Rename" })).toBeVisible();
  });

  // S3-002: saving sends only the trimmed name and reports the result
  it("renames with the trimmed name", async () => {
    const api = createFakeApi();
    api.request.mockResolvedValue({ ...TARGET, name: "Weekend study" });
    const { onRenamed } = setup(api);

    fireEvent.click(screen.getByRole("button", { name: "Rename" }));
    fireEvent.change(nameInput(), { target: { value: "  Weekend study  " } });
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));

    await vi.waitFor(() =>
      expect(onRenamed).toHaveBeenCalledWith({
        ...TARGET,
        name: "Weekend study",
      }),
    );
    expect(api.request).toHaveBeenCalledWith("/api/targets/7/name", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "Weekend study" }),
    });
    expect(screen.getByRole("button", { name: "Rename" })).toBeVisible();
  });

  // S3-002: a blank name is rejected without calling the server
  it("rejects a blank name", () => {
    const { api } = setup();

    fireEvent.click(screen.getByRole("button", { name: "Rename" }));
    fireEvent.change(nameInput(), { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Enter a name for this analysis.",
    );
    expect(nameInput()).toHaveAttribute("aria-invalid", "true");
    expect(api.request).not.toHaveBeenCalled();
  });

  // S3-002: an unchanged name closes the editor without a request
  it("does nothing when the name is unchanged", () => {
    const { api } = setup();

    fireEvent.click(screen.getByRole("button", { name: "Rename" }));
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));

    expect(api.request).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Rename" })).toBeVisible();
  });

  // S3-002: Cancel and Escape leave the name unchanged
  it("cancels with the button or Escape", async () => {
    const { api, onRenamed } = setup();

    fireEvent.click(screen.getByRole("button", { name: "Rename" }));
    fireEvent.change(nameInput(), { target: { value: "Changed" } });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(
      screen.getByRole("heading", { level: 1, name: "Joe's Pizza" }),
    ).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Rename" }));
    expect(nameInput()).toHaveValue("Joe's Pizza");
    fireEvent.keyDown(nameInput(), { key: "Escape" });
    expect(screen.queryByLabelText("Analysis name")).not.toBeInTheDocument();
    // Let any accidental submit finish before checking nothing was sent.
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(api.request).not.toHaveBeenCalled();
    expect(onRenamed).not.toHaveBeenCalled();
  });

  // S3-002: server field errors and failures are shown in user terms
  it.each([
    [
      new ApiError(422, "validation_error", "Fix it.", {
        name: "Use 255 characters or fewer.",
      }),
      "Use 255 characters or fewer.",
    ],
    [
      new ApiError(404, "target_not_found", "We couldn't find that target."),
      "We couldn't find that target.",
    ],
    [new Error("boom"), "We couldn't rename this analysis. Please try again."],
  ])("shows the error after a failed save (%#)", async (failure, message) => {
    const api = createFakeApi();
    api.request.mockRejectedValue(failure);
    const { onRenamed } = setup(api);

    fireEvent.click(screen.getByRole("button", { name: "Rename" }));
    fireEvent.change(nameInput(), { target: { value: "New name" } });
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(nameInput()).toHaveValue("New name");
    expect(onRenamed).not.toHaveBeenCalled();
  });
});

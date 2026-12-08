import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ApiClient } from "../api/client";
import type { AnalysisTarget } from "../api/targets";
import AnalysisActions from "./AnalysisActions";

const TARGET: AnalysisTarget = {
  id: 12,
  name: "Blue Bottle Mint Plaza",
  platform: "google_maps",
  source_url: "https://www.google.com/maps/place/example/data=!1s0x1:0x2",
  created_at: "2026-12-01T00:00:00",
};

describe("AnalysisActions: Markdown export (S3-018)", () => {
  it("downloads the active analysis as a meaningful Markdown filename", async () => {
    const download = vi.fn().mockResolvedValue(
      new Blob(["# Blue Bottle Mint Plaza"], { type: "text/markdown" }),
    );
    const api = {
      request: vi.fn(),
      download,
    } as unknown as ApiClient;
    const createObjectURL = vi.fn().mockReturnValue("blob:markdown-export");
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: createObjectURL,
    });
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        expect(this.download).toBe("blue-bottle-mint-plaza-analysis.md");
        expect(this.href).toBe("blob:markdown-export");
      });

    render(
      <MemoryRouter>
        <AnalysisActions api={api} target={TARGET} />
      </MemoryRouter>,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Download Markdown" }),
    );

    await waitFor(() => {
      expect(download).toHaveBeenCalledWith(
        "/api/targets/12/analysis/export",
      );
      expect(click).toHaveBeenCalledTimes(1);
    });
    expect(createObjectURL).toHaveBeenCalledWith(expect.any(Blob));
    click.mockRestore();
  });

  it("shows a safe error when the Markdown export fails", async () => {
    const api = {
      request: vi.fn(),
      download: vi.fn().mockRejectedValue(new Error("database password leaked")),
    } as unknown as ApiClient;

    render(
      <MemoryRouter>
        <AnalysisActions api={api} target={TARGET} />
      </MemoryRouter>,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Download Markdown" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something went wrong on our side. Please try again.",
    );
    expect(screen.queryByText(/password leaked/)).not.toBeInTheDocument();
  });
});
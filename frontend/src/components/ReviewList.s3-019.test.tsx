// S3-019: verify the browser download uses the target's meaningful name.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createFakeApi } from "../test/fakeAuth";
import ReviewList from "./ReviewList";

describe("ReviewList S3-019 export filename", () => {
  // S3-019: the CSV download is named after the analysis
  it("downloads CSV using the slugified analysis name", async () => {
    const api = createFakeApi();
    api.request.mockImplementation(async (path: string) => {
      if (path === "/api/targets/1") {
        return { id: 1, name: "Blue Bottle — Mint Plaza" };
      }
      if (path === "/api/targets/1/reviews") return [];
      throw new Error(`Unexpected request: ${path}`);
    });
    api.download = vi.fn(async () => new Blob(["review_id\\n"]));

    let downloadedFilename = "";
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        downloadedFilename = this.download;
      });
    const createObjectURL = vi.fn(() => "blob:s3-019");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal(
      "URL",
      Object.assign(class extends URL {}, { createObjectURL, revokeObjectURL }),
    );

    try {
      render(<ReviewList api={api} targetId="1" refreshKey={0} />);
      fireEvent.click(
        await screen.findByRole("button", { name: "Export CSV" }),
      );

      await waitFor(() => {
        expect(api.download).toHaveBeenCalledWith(
          "/api/targets/1/reviews/export",
        );
      });
      expect(downloadedFilename).toBe("blue-bottle-mint-plaza-reviews.csv");
      expect(createObjectURL).toHaveBeenCalledTimes(1);
      expect(revokeObjectURL).toHaveBeenCalledWith("blob:s3-019");
    } finally {
      click.mockRestore();
      vi.unstubAllGlobals();
    }
  });
});

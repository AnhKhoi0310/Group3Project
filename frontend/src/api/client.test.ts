// Sprint 3: S3-017 CSV download in the API client (tagged below).
// Search a story ID (for example S3-016) to find its tests. Map: docs/testing.md
import { ApiError, createApiClient } from "./client";

function respondWith(status: number, body?: unknown) {
  const fetchMock = vi.fn<
    (url: string, init: RequestInit) => Promise<Response>
  >(
    async () =>
      new Response(body === undefined ? null : JSON.stringify(body), {
        status,
      }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("createApiClient", () => {
  it("sends the current token as a bearer credential", async () => {
    const fetchMock = respondWith(200, { ok: true });
    const api = createApiClient("http://api.test", async () => "token-a");

    await expect(api.request("/api/me")).resolves.toEqual({ ok: true });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/me");
    expect(new Headers(init.headers).get("Authorization")).toBe(
      "Bearer token-a",
    );
  });

  it("sends no credential when nobody is signed in", async () => {
    const fetchMock = respondWith(200, {});
    const api = createApiClient("http://api.test", async () => null);

    await api.request("/api/me");

    const headers = new Headers(fetchMock.mock.calls[0][1].headers);
    expect(headers.has("Authorization")).toBe(false);
  });

  it("returns nothing for an empty 204 response", async () => {
    respondWith(204);
    const api = createApiClient("http://api.test", async () => "token-a");

    await expect(api.request("/api/auth/logout")).resolves.toBeUndefined();
  });

  it("surfaces the backend's error code and message", async () => {
    respondWith(401, { code: "unauthenticated", message: "Please log in." });
    const api = createApiClient("http://api.test", async () => null);

    await expect(api.request("/api/me")).rejects.toMatchObject({
      status: 401,
      code: "unauthenticated",
      message: "Please log in.",
    });
  });

  it("uses a safe message when the error body isn't ours", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () => new Response("<html>Bad Gateway</html>", { status: 502 }),
      ),
    );
    const api = createApiClient("http://api.test", async () => "token-a");

    await expect(api.request("/api/me")).rejects.toMatchObject({
      code: "unexpected",
      message: "Something went wrong on our side. Please try again.",
    });
  });

  it("reports a network failure in user terms", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    const api = createApiClient("http://api.test", async () => "token-a");

    const error = await api.request("/api/me").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("network_error");
    expect((error as ApiError).message).not.toContain("Failed to fetch");
  });

  // S3-017: CSV downloads use the current user's authentication token.
  it("downloads CSV files with the current bearer token", async () => {
    const csv = "review_id,rating,text\n1,5,Great service\n";
    const fetchMock = vi.fn(
      async (..._args: [string, RequestInit]): Promise<Response> => {
        void _args;

        return new Response(csv, {
          status: 200,
          headers: { "Content-Type": "text/csv" },
        });
      },
    );

    vi.stubGlobal("fetch", fetchMock);

    const api = createApiClient("http://api.test", async () => "token-a");

    const blob = await api.download("/api/targets/1/reviews/export");

    // Check the actual CSV contents rather than relying on Blob identity
    // across different JavaScript environments.
    expect(blob.size).toBeGreaterThan(0);
    expect(blob.type).toContain("text/csv");
    expect(await blob.text()).toBe(csv);

    expect(fetchMock).toHaveBeenCalledTimes(1);

    const [url, init] = fetchMock.mock.calls[0];

    expect(url).toBe("http://api.test/api/targets/1/reviews/export");
    expect(new Headers(init.headers).get("Authorization")).toBe(
      "Bearer token-a",
    );
  });

  // S3-017: Access-denied downloads must not return a CSV file.
  it("rejects CSV downloads when target access is denied", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        return new Response(
          JSON.stringify({
            code: "target_not_found",
            message: "We couldn't find that target.",
          }),
          {
            status: 404,
            headers: { "Content-Type": "application/json" },
          },
        );
      }),
    );

    const api = createApiClient("http://api.test", async () => "token-b");

    await expect(
      api.download("/api/targets/1/reviews/export"),
    ).rejects.toMatchObject({
      status: 404,
      code: "target_not_found",
      message: "We couldn't find that target.",
    });
  });

  // S3-017: Network failures must produce a safe user-facing error.
  it("handles network failures during CSV downloads", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Secret network details");
      }),
    );

    const api = createApiClient("http://api.test", async () => "token-a");

    await expect(
      api.download("/api/targets/1/reviews/export"),
    ).rejects.toMatchObject({
      code: "network_error",
      message:
        "We couldn't reach ReviewLens. Check your connection and try again.",
    });
  });
});

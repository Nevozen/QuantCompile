import { describe, expect, it, vi } from "vitest";

import { setLaunchToken } from "../lib/session";
import { json, mockApi } from "../test/render";
import { ApiError, apiRequest, apiUrl } from "./client";

describe("apiRequest", () => {
  it("sends the launch token and JSON body", async () => {
    setLaunchToken("secret");
    const calls = mockApi({ "POST /api/v1/projects": () => json({ id: "p1" }, 201) });
    await expect(apiRequest("/projects", { method: "POST", json: { name: "x" } })).resolves.toEqual(
      { id: "p1" },
    );
    const request = calls[0]!;
    expect(request.headers.get("Authorization")).toBe("Bearer secret");
    expect(request.headers.get("Content-Type")).toBe("application/json");
    await expect(request.json()).resolves.toEqual({ name: "x" });
  });

  it("turns the error envelope into an ApiError", async () => {
    mockApi({
      "GET /api/v1/projects/x": () =>
        json(
          {
            error: {
              code: "project_not_found",
              message: "the project does not exist",
              details: { project_id: "x" },
              request_id: "req-1",
            },
          },
          404,
        ),
    });
    const error = await apiRequest("/projects/x").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 404,
      code: "project_not_found",
      requestId: "req-1",
      details: { project_id: "x" },
    });
  });

  it("reports an unreachable server as a network error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(apiRequest("/projects")).rejects.toMatchObject({
      code: "network_error",
      status: 0,
    });
  });

  it("returns undefined for 204 responses", async () => {
    mockApi({ "DELETE /api/v1/projects/p": () => new Response(null, { status: 204 }) });
    await expect(apiRequest("/projects/p", { method: "DELETE" })).resolves.toBeUndefined();
  });

  it("builds query strings and skips undefined values", () => {
    expect(apiUrl("/projects", { limit: 5, include_archived: false, skip: undefined })).toBe(
      "/api/v1/projects?limit=5&include_archived=false",
    );
  });
});

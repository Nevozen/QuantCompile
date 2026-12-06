import { describe, expect, it, vi } from "vitest";

import { captureLaunchToken, getLaunchToken } from "./session";

describe("captureLaunchToken", () => {
  it("moves the token from the fragment into session storage", () => {
    const replaceState = vi.fn();
    const token = captureLaunchToken(
      { hash: "#token=abc123", pathname: "/projects/1", search: "?x=1" },
      { replaceState },
    );
    expect(token).toBe("abc123");
    expect(getLaunchToken()).toBe("abc123");
    expect(replaceState).toHaveBeenCalledWith(null, "", "/projects/1?x=1");
  });

  it("falls back to the stored token and leaves the URL alone", () => {
    sessionStorage.setItem("quantcompile.launch-token", "stored");
    const replaceState = vi.fn();
    expect(captureLaunchToken({ hash: "", pathname: "/", search: "" }, { replaceState })).toBe(
      "stored",
    );
    expect(replaceState).not.toHaveBeenCalled();
  });

  it("returns null without a token", () => {
    expect(captureLaunchToken({ hash: "#other=1", pathname: "/", search: "" })).toBeNull();
  });
});

const STORAGE_KEY = "quantcompile.launch-token";

/**
 * Reads the per-launch secret from the URL fragment printed by `quantcompile serve`, keeps it in
 * session storage for this tab and removes it from the address bar. Fragments are never sent to
 * the server, so the secret does not appear in request logs.
 */
export function captureLaunchToken(
  location: Pick<Location, "hash" | "pathname" | "search"> = window.location,
  history: Pick<History, "replaceState"> = window.history,
): string | null {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  if (token) {
    sessionStorage.setItem(STORAGE_KEY, token);
    history.replaceState(null, "", `${location.pathname}${location.search}`);
    return token;
  }
  return getLaunchToken();
}

export function getLaunchToken(): string | null {
  return sessionStorage.getItem(STORAGE_KEY);
}

export function setLaunchToken(token: string): void {
  sessionStorage.setItem(STORAGE_KEY, token);
}

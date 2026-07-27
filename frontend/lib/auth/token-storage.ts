const TOKEN_KEY = "aqc_access_token";

type StoredToken = {
  token: string;
  expiresAt: number;
};

function isBrowser(): boolean {
  return typeof window !== "undefined";
}

export function saveAccessToken(token: string, expiresInSeconds: number): void {
  if (!isBrowser()) return;
  const payload: StoredToken = {
    token,
    expiresAt: Date.now() + expiresInSeconds * 1000,
  };
  window.localStorage.setItem(TOKEN_KEY, JSON.stringify(payload));
}

export function getAccessToken(): string | null {
  if (!isBrowser()) return null;
  const raw = window.localStorage.getItem(TOKEN_KEY);
  if (!raw) return null;

  try {
    const parsed = JSON.parse(raw) as StoredToken;
    if (!parsed.token || !parsed.expiresAt || parsed.expiresAt <= Date.now()) {
      clearAccessToken();
      return null;
    }
    return parsed.token;
  } catch {
    clearAccessToken();
    return null;
  }
}

export function getTokenExpiry(): number | null {
  if (!isBrowser()) return null;
  const raw = window.localStorage.getItem(TOKEN_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as StoredToken;
    return parsed.expiresAt || null;
  } catch {
    return null;
  }
}

export function clearAccessToken(): void {
  if (!isBrowser()) return;
  window.localStorage.removeItem(TOKEN_KEY);
}

export function hasAccessToken(): boolean {
  return getAccessToken() !== null;
}

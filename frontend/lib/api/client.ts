import { clearAccessToken, getAccessToken } from "@/lib/auth/token-storage";

export interface ResponseMeta {
  page?: number;
  page_size?: number;
  total?: number;
  pages?: number;
  [key: string]: unknown;
}

export interface ResponseEnvelope<T> {
  success: boolean;
  data: T;
  message?: string | null;
  meta: ResponseMeta;
}

interface ErrorEnvelope {
  success: false;
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly code = "API_ERROR",
    public readonly details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

function notifyUnauthorized(): void {
  clearAccessToken();
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("aqc:unauthorized"));
  }
}

function buildHeaders(init?: RequestInit): Headers {
  const headers = new Headers(init?.headers);
  headers.set("Accept", "application/json");
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init?.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return headers;
}

async function parseApiError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as Partial<ErrorEnvelope>;
    if (body.error?.message) {
      return new ApiError(
        body.error.message,
        response.status,
        body.error.code ?? "API_ERROR",
        body.error.details ?? {},
      );
    }
  } catch {
    // The backend may return an empty response or non-JSON proxy error.
  }

  const fallback =
    response.status === 403
      ? "Vous n’avez pas l’autorisation d’effectuer cette action."
      : response.status === 404
        ? "La ressource demandée est introuvable."
        : response.status >= 500
          ? "Le service rencontre une erreur temporaire."
          : "La requête n’a pas pu être traitée.";
  return new ApiError(fallback, response.status);
}

export async function apiRequest<T>(
  path: string,
  init?: RequestInit,
): Promise<ResponseEnvelope<T>> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: buildHeaders(init),
      cache: "no-store",
    });
  } catch (error) {
    const message = error instanceof DOMException && error.name === "AbortError"
      ? "La requête a dépassé le délai autorisé."
      : "Connexion à l’API impossible. Vérifiez que le backend est démarré.";
    throw new ApiError(message, 0, error instanceof DOMException && error.name === "AbortError" ? "REQUEST_TIMEOUT" : "NETWORK_ERROR");
  }

  if (response.status === 401) notifyUnauthorized();
  if (!response.ok) throw await parseApiError(response);

  return (await response.json()) as ResponseEnvelope<T>;
}

export async function apiVoid(path: string, init?: RequestInit): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: buildHeaders(init),
      cache: "no-store",
    });
  } catch (error) {
    const message = error instanceof DOMException && error.name === "AbortError"
      ? "La requête a dépassé le délai autorisé."
      : "Connexion à l’API impossible. Vérifiez que le backend est démarré.";
    throw new ApiError(message, 0, error instanceof DOMException && error.name === "AbortError" ? "REQUEST_TIMEOUT" : "NETWORK_ERROR");
  }

  if (response.status === 401) notifyUnauthorized();
  if (!response.ok) throw await parseApiError(response);
}

export async function apiDownload(
  path: string,
  fallbackFilename: string,
): Promise<{ blob: Blob; filename: string }> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      headers: buildHeaders(),
      cache: "no-store",
    });
  } catch {
    throw new ApiError("Impossible de télécharger le fichier.", 0, "NETWORK_ERROR");
  }

  if (response.status === 401) notifyUnauthorized();
  if (!response.ok) throw await parseApiError(response);

  const contentDisposition = response.headers.get("content-disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(contentDisposition);
  return {
    blob: await response.blob(),
    filename: match?.[1] ?? fallbackFilename,
  };
}

export function queryString(params: Record<string, string | number | boolean | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const value = search.toString();
  return value ? `?${value}` : "";
}

export function triggerBrowserDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

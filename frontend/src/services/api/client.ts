import type { ApiValidationError } from "../../types/api";

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly code: string,
    public readonly validationErrors: ApiValidationError[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isValidationError(value: unknown): value is ApiValidationError {
  return (
    isRecord(value) && typeof value.field === "string" && typeof value.type === "string"
  );
}

async function throwApiError(response: Response): Promise<never> {
  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  const body = isRecord(payload) ? payload : {};
  const message =
    typeof body.message === "string"
      ? body.message
      : `The API request failed (${response.status}).`;
  const code = typeof body.code === "string" ? body.code : "http_error";
  const validationErrors = Array.isArray(body.errors)
    ? body.errors.filter(isValidationError)
    : [];

  throw new ApiError(message, response.status, code, validationErrors);
}

async function apiRequest<TResponse>(
  path: string,
  init: RequestInit = {},
): Promise<TResponse> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  const response = await fetch(new URL(path, apiBaseUrl), {
    ...init,
    headers,
  });

  if (!response.ok) {
    return throwApiError(response);
  }

  const payload: unknown = await response.json();
  return payload as TResponse;
}

export function apiGet<TResponse>(path: string): Promise<TResponse> {
  return apiRequest<TResponse>(path);
}

export function apiPost<TResponse>(path: string, body: unknown): Promise<TResponse> {
  return apiRequest<TResponse>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function apiUpload<TResponse>(path: string, file: File): Promise<TResponse> {
  return apiRequest<TResponse>(path, {
    method: "POST",
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "X-File-Name": encodeURIComponent(file.name),
    },
    body: file,
  });
}

export interface DownloadedFile {
  blob: Blob;
  filename: string | null;
}

function filenameFromDisposition(value: string | null): string | null {
  const match = value?.match(/filename\*=UTF-8''([^;]+)/i);
  const encodedFilename = match?.[1];
  if (!encodedFilename) {
    return null;
  }
  try {
    return decodeURIComponent(encodedFilename);
  } catch {
    return null;
  }
}

export async function apiDownload(path: string, file: File): Promise<DownloadedFile> {
  const response = await fetch(new URL(path, apiBaseUrl), {
    method: "POST",
    headers: {
      Accept: "application/octet-stream",
      "Content-Type": "text/plain; charset=utf-8",
      "X-File-Name": encodeURIComponent(file.name),
    },
    body: file,
  });
  if (!response.ok) {
    return throwApiError(response);
  }
  return {
    blob: await response.blob(),
    filename: filenameFromDisposition(response.headers.get("content-disposition")),
  };
}

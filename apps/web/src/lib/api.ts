import { CSRF_HEADER, type ApiErrorBody } from "@evidencehub/shared";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(
  /\/$/,
  "",
);

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
    public requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as ApiErrorBody;
    if (body?.error) {
      return new ApiError(
        response.status,
        body.error.code,
        body.error.message,
        body.error.details,
        body.error.request_id,
      );
    }
  } catch {
    // fall through to a generic error
  }
  return new ApiError(response.status, "http_error", `Request failed (${response.status}).`);
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD") {
    headers.set(Object.keys(CSRF_HEADER)[0], Object.values(CSRF_HEADER)[0]);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, headers, credentials: "include" });
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the EvidenceHub API. Is it running?");
  }
  if (!response.ok) throw await toApiError(response);
  return response;
}

export const api = {
  async get<T>(path: string): Promise<T> {
    return (await apiFetch(path)).json() as Promise<T>;
  },
  async post<T>(path: string, body?: unknown): Promise<T> {
    const res = await apiFetch(path, {
      method: "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return (res.status === 204 ? undefined : res.json()) as Promise<T>;
  },
  async patch<T>(path: string, body: unknown): Promise<T> {
    return (await apiFetch(path, { method: "PATCH", body: JSON.stringify(body) })).json() as Promise<T>;
  },
  async delete(path: string): Promise<void> {
    await apiFetch(path, { method: "DELETE" });
  },
};

/** Upload with progress (fetch has no upload progress events). */
export function uploadFile<T>(
  path: string,
  form: FormData,
  onProgress?: (fraction: number) => void,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}${path}`);
    xhr.withCredentials = true;
    for (const [key, value] of Object.entries(CSRF_HEADER)) xhr.setRequestHeader(key, value);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded / event.total);
    };
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        body = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(body as T);
        return;
      }
      const err = (body as ApiErrorBody | null)?.error;
      reject(
        new ApiError(
          xhr.status,
          err?.code ?? "http_error",
          err?.message ?? `Upload failed (${xhr.status}).`,
          err?.details ?? {},
          err?.request_id ?? null,
        ),
      );
    };
    xhr.onerror = () =>
      reject(new ApiError(0, "network_error", "Cannot reach the EvidenceHub API."));
    xhr.send(form);
  });
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

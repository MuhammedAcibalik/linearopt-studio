import type { ApiErrorPayload } from "@/types/api";

const RAW_BACKEND_URL =
  import.meta.env.VITE_BACKEND_URL ||
  import.meta.env.REACT_APP_BACKEND_URL ||
  "http://127.0.0.1:8000";

export const BACKEND_URL = RAW_BACKEND_URL.replace(/\/+$/, "");
export const API = `${BACKEND_URL}/api`;

type TokenGetter = () => Promise<string | null>;

let tokenGetter: TokenGetter | null = null;

export const setTokenGetter = (fn: TokenGetter | null): void => {
  tokenGetter = fn;
};

export const getActiveOrg = (): string => localStorage.getItem("lo.org") || "";
export const setActiveOrg = (id: string): void => localStorage.setItem("lo.org", id);

export type QueryParamValue = string | number | boolean | null | undefined;

export interface RequestConfig {
  params?: Record<string, QueryParamValue>;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

export class ApiError extends Error {
  readonly status: number;
  readonly data: ApiErrorPayload | null;
  readonly response: { status: number; data: ApiErrorPayload | null };

  constructor(status: number, data: ApiErrorPayload | null, message?: string) {
    super(message || data?.error?.message || data?.detail || `HTTP ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
    this.response = { status, data };
  }
}

function buildUrl(path: string, params?: Record<string, QueryParamValue>): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  const url = new URL(`${API}${normalized}`);
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null) {
        url.searchParams.set(k, String(v));
      }
    }
  }
  return url.toString();
}

async function resolveHeaders(
  customHeaders?: Record<string, string>,
  hasBody = false,
): Promise<Headers> {
  const headers = new Headers();
  if (hasBody) {
    headers.set("Content-Type", "application/json");
  }
  if (customHeaders) {
    for (const [k, v] of Object.entries(customHeaders)) {
      headers.set(k, v);
    }
  }
  // Freeze the request's tenant before asynchronous session retrieval/workspace switching.
  const org = headers.get("X-Org-Id") || getActiveOrg();
  const token = tokenGetter ? await tokenGetter() : null;
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (org) {
    headers.set("X-Org-Id", org);
  }
  return headers;
}

async function parseErrorPayload(res: Response): Promise<ApiErrorPayload | null> {
  const contentType = res.headers.get("content-type") || "";
  if (!contentType.includes("json")) {
    return null;
  }
  try {
    return (await res.json()) as ApiErrorPayload;
  } catch {
    return null;
  }
}

async function request<T>(
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
  config?: RequestConfig,
): Promise<{ data: T }> {
  const hasBody = body !== undefined;
  const headers = await resolveHeaders(config?.headers, hasBody);
  const res = await fetch(buildUrl(path, config?.params), {
    method,
    headers,
    signal: config?.signal,
    ...(hasBody ? { body: JSON.stringify(body) } : {}),
  });
  if (!res.ok) {
    const payload = await parseErrorPayload(res);
    throw new ApiError(res.status, payload);
  }
  if (res.status === 204) {
    return { data: undefined as T };
  }
  const data = (await res.json()) as T;
  return { data };
}

export const api = {
  get: <T>(path: string, config?: RequestConfig) =>
    request<T>("GET", path, undefined, config),
  post: <T>(path: string, body?: unknown, config?: RequestConfig) =>
    request<T>("POST", path, body, config),
  put: <T>(path: string, body?: unknown, config?: RequestConfig) =>
    request<T>("PUT", path, body, config),
  patch: <T>(path: string, body?: unknown, config?: RequestConfig) =>
    request<T>("PATCH", path, body, config),
  delete: <T>(path: string, config?: RequestConfig) =>
    request<T>("DELETE", path, undefined, config),
};

export const errMsg = (e: unknown): string => {
  if (e instanceof ApiError) {
    const d = e.data?.error;
    if (d?.details?.length) {
      return `${d.message ?? "Validation error"}: ${d.details
        .map((x) => `${x.loc.slice(1).join(".")} ${x.msg}`)
        .join("; ")}`;
    }
    return d?.message || e.message || "Error";
  }
  if (e instanceof Error) {
    return e.message || "Error";
  }
  return "Error";
};

export const download = async (path: string, filename: string): Promise<void> => {
  const headers = await resolveHeaders(undefined, false);
  const res = await fetch(buildUrl(path), { method: "GET", headers });
  if (!res.ok) {
    const payload = await parseErrorPayload(res);
    throw new ApiError(res.status, payload);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
};

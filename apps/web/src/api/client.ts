import { getLaunchToken } from "../lib/session";
import type { components } from "./schema";

export type Schemas = components["schemas"];
export type Project = Schemas["Project"];
export type ProjectList = Schemas["ProjectList"];
export type SystemSettings = Schemas["SystemSettings"];
export type Job = Schemas["Job"];

type Query = Record<string, string | number | boolean | undefined>;

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  query?: Query;
  json?: unknown;
  body?: BodyInit;
  signal?: AbortSignal;
}

/** An error reported by the local API, or a failure to reach it. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
    readonly requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export const API_BASE = "/api/v1";

export function apiUrl(path: string, query?: Query): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined) search.set(key, String(value));
  }
  const suffix = search.size > 0 ? `?${search.toString()}` : "";
  return `${API_BASE}${path}${suffix}`;
}

async function toApiError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as { error?: Schemas["ErrorDetail"] };
    if (body.error) {
      const { code, message, details, request_id } = body.error;
      return new ApiError(response.status, code, message, details, request_id);
    }
  } catch {
    // Not a QuantCompile error envelope; fall through to a generic error.
  }
  return new ApiError(response.status, "http_error", `The request failed (${response.status}).`);
}

export async function apiFetch(path: string, options: RequestOptions = {}): Promise<Response> {
  const headers = new Headers();
  const token = getLaunchToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body = options.body;
  if (options.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.json);
  }
  let response: Response;
  try {
    response = await fetch(apiUrl(path, options.query), {
      method: options.method ?? "GET",
      headers,
      body: body ?? null,
      signal: options.signal ?? null,
      credentials: "omit",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(
      0,
      "network_error",
      "QuantCompile is not reachable. Check that `quantcompile serve` is still running.",
    );
  }
  if (!response.ok) throw await toApiError(response);
  return response;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await apiFetch(path, options);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export type Paper = Schemas["Paper"];
export type PaperList = Schemas["PaperList"];
export type PageList = Schemas["PageList"];
export type Page = Schemas["Page"];
export type ExtractionStatus = Paper["extraction"]["status"];

export type Issue = Schemas["Issue"];
export type Analysis = Schemas["Analysis"];
export type AnalysisSummary = Schemas["AnalysisSummary"];
export type Specification = Schemas["Specification"];
export type SpecificationRevision = Schemas["SpecificationRevision"];
export type ValidationResult = Schemas["ValidationResult"];

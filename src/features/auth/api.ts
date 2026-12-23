import { parseApiError } from "@/shared/api-error";
import {
  type AccessTokenResponse,
  AuthApiError,
  type AuthUser,
  type LoginPayload,
  type MessageResponse,
  type RegisterPayload,
} from "./types";

function getApiBaseUrl(): string {
  const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!baseUrl) {
    throw new AuthApiError(0, "CONFIG_ERROR", "NEXT_PUBLIC_API_BASE_URL is not configured.");
  }
  return baseUrl.replace(/\/+$/, "");
}

function getOptionalApiKeyHeader(): Record<string, string> {
  const apiKey = process.env.NEXT_PUBLIC_API_KEY;
  return apiKey ? { "X-API-Key": apiKey } : {};
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  accessToken?: string | null,
): Promise<T> {
  const headers: Record<string, string> = {
    ...getOptionalApiKeyHeader(),
    ...(options.body ? { "Content-Type": "application/json" } : {}),
    ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
  };
  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...options,
    headers: { ...headers, ...(options.headers as Record<string, string> | undefined) },
    credentials: "include",
  });
  if (!response.ok) {
    throw await parseApiError(response);
  }
  return (await response.json()) as T;
}

export function normalizeEmail(email: string): string {
  return email.replace(/\s+/g, "").toLowerCase();
}

export function registerRequest(payload: RegisterPayload): Promise<AuthUser> {
  return requestJson<AuthUser>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ ...payload, email: normalizeEmail(payload.email) }),
  });
}

export function loginRequest(payload: LoginPayload): Promise<AccessTokenResponse> {
  return requestJson<AccessTokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ ...payload, email: normalizeEmail(payload.email) }),
  });
}

export function refreshRequest(): Promise<AccessTokenResponse> {
  return requestJson<AccessTokenResponse>("/auth/refresh", {
    method: "POST",
  });
}

export function logoutRequest(accessToken?: string | null): Promise<MessageResponse> {
  return requestJson<MessageResponse>(
    "/auth/logout",
    {
      method: "POST",
    },
    accessToken,
  );
}

export function fetchMeRequest(accessToken: string): Promise<AuthUser> {
  return requestJson<AuthUser>("/auth/me", { method: "GET" }, accessToken);
}

export function deleteAccountRequest(
  accessToken: string,
  password: string,
): Promise<MessageResponse> {
  return requestJson<MessageResponse>(
    "/auth/me",
    { method: "DELETE", body: JSON.stringify({ password }) },
    accessToken,
  );
}

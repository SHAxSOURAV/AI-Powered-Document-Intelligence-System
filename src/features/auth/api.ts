import {
  type AccessTokenResponse,
  type ApiErrorDetail,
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

async function parseError(response: Response): Promise<AuthApiError> {
  let code = "REQUEST_FAILED";
  let message = `Request failed with status ${response.status}.`;
  try {
    const body = (await response.json()) as {
      detail?: ApiErrorDetail | string | Array<{ msg?: string }>;
    };
    if (body.detail && typeof body.detail === "object" && !Array.isArray(body.detail)) {
      if (body.detail.error_code) code = body.detail.error_code;
      if (body.detail.message) message = body.detail.message;
    } else if (typeof body.detail === "string") {
      message = body.detail;
    } else if (Array.isArray(body.detail) && body.detail[0]?.msg) {
      code = "VALIDATION_ERROR";
      message = body.detail[0].msg;
    }
  } catch {
    // Keep fallback status error when body is not JSON.
  }
  return new AuthApiError(response.status, code, message);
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
    throw await parseError(response);
  }
  return (await response.json()) as T;
}

export function registerRequest(payload: RegisterPayload): Promise<AuthUser> {
  return requestJson<AuthUser>("/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function loginRequest(payload: LoginPayload): Promise<AccessTokenResponse> {
  return requestJson<AccessTokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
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

export function deleteAccountRequest(accessToken: string): Promise<MessageResponse> {
  return requestJson<MessageResponse>("/auth/me", { method: "DELETE" }, accessToken);
}

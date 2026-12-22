import { AuthApiError } from "@/features/auth/types";

interface ProblemPayload {
  error_code?: string;
  detail?: string | { error_code?: string; message?: string } | Array<{ msg?: string }>;
  title?: string;
  errors?: Array<{ msg?: string }>;
}

export async function parseApiError(
  response: Response,
  fallbackMessage?: string,
): Promise<AuthApiError> {
  let code = "REQUEST_FAILED";
  let message = fallbackMessage ?? `Request failed with status ${response.status}.`;
  try {
    const body = (await response.json()) as ProblemPayload;
    if (body.error_code) code = body.error_code;
    if (typeof body.detail === "string" && body.detail.trim()) {
      message = body.detail;
    } else if (body.detail && typeof body.detail === "object" && !Array.isArray(body.detail)) {
      if (body.detail.error_code) code = body.detail.error_code;
      if (body.detail.message) message = body.detail.message;
    } else if (Array.isArray(body.detail) && body.detail[0]?.msg) {
      code = "VALIDATION_FAILED";
      message = body.detail[0].msg;
    } else if (body.errors?.[0]?.msg) {
      message = body.errors[0].msg;
    } else if (body.title) {
      message = body.title;
    }
  } catch {
    if (response.statusText) message = response.statusText;
  }
  return new AuthApiError(response.status, code, message);
}

import type {
  ClarificationAnswerItem,
  HealthResponse,
  ScoutStartRequest,
  SessionResponse,
  SessionSummary,
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

export class ApiClientError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new ApiClientError(
      "Unable to reach the Talent Market Scout backend. Confirm FastAPI is running on port 8000.",
      0
    );
  }

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}.`;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") {
        detail = payload.detail;
      } else if (Array.isArray(payload.detail) && payload.detail.length > 0) {
        detail = payload.detail
          .map((item: { msg?: string }) => item.msg ?? "Validation error")
          .join("; ");
      }
    } catch {
      // Keep default status error message
    }
    throw new ApiClientError(detail, response.status);
  }

  return (await response.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/health");
}

export function startScoutSession(payload: ScoutStartRequest): Promise<SessionResponse> {
  return requestJson<SessionResponse>("/api/sessions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function resumeScoutSession(
  threadId: string,
  answers: ClarificationAnswerItem[]
): Promise<SessionResponse> {
  return requestJson<SessionResponse>(`/api/sessions/${encodeURIComponent(threadId)}/resume`, {
    method: "POST",
    body: JSON.stringify({ answers }),
  });
}

export function fetchSessions(): Promise<SessionSummary[]> {
  return requestJson<SessionSummary[]>("/api/sessions");
}

export function fetchSession(threadId: string): Promise<SessionResponse> {
  return requestJson<SessionResponse>(`/api/sessions/${encodeURIComponent(threadId)}`);
}

export function triggerFileDownload(content: string, filename: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

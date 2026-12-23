import {
  Repository, Finding, HealthData, HistoryEvent, AnalysisStatus, CurrentUser, ChatResponse, ChatMessage,
} from "../types";
import type { RepoRef } from "../hooks/useRepoRef";

const BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${BASE_URL}${path}`, {
      ...options,
      credentials: "include",
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
  } catch {
    throw new ApiError(0, "Cannot reach the Code Oops backend. Is it running on " + BASE_URL + "?");
  }
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const body = await resp.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? detail);
    } catch {
      /* ignore */
    }
    throw new ApiError(resp.status, detail);
  }
  return resp.json();
}

/** Demo and real repositories use different API prefixes (see useRepoRef). */
const prefix = (r: RepoRef) =>
  r.mode === "demo" ? `/api/demo/${r.repo}` : `/api/repositories/${r.owner}/${r.repo}`;

export const api = {
  githubLoginUrl: () => `${BASE_URL}/api/auth/github`,
  getMe: () => request<CurrentUser>("/api/auth/me"),
  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),

  getHealthCheck: () =>
    request<{
      status: string; github_configured: boolean; gemini_configured: boolean; demo_available: boolean;
      embedding_model: string; embedding_model_loaded: boolean; gemini_model: string;
    }>("/api/health"),

  listRepositories: () => request<{ repositories: Repository[] }>("/api/repositories"),
  listDemoRepositories: () => request<{ repositories: Repository[] }>("/api/demo/repositories"),

  analyzeRepository: (r: RepoRef) =>
    request<{ status: string; repository: string }>(`${prefix(r)}/analyze`, { method: "POST" }),
  getAnalysisStatus: (r: RepoRef) => request<AnalysisStatus>(`${prefix(r)}/analysis`),
  getFindings: (r: RepoRef) =>
    request<{ repository: string; findings: Finding[]; is_demo: boolean; warnings: string[]; analysis?: { status: string; message?: string } | null }>(
      `${prefix(r)}/findings`
    ),
  getHealth: (r: RepoRef) => request<HealthData>(`${prefix(r)}/health`),
  getHistory: (r: RepoRef) =>
    request<{ repository: string; events: HistoryEvent[]; is_demo: boolean }>(`${prefix(r)}/history`),
  getProjectMap: (r: RepoRef) =>
    request<{ repository: string; map: any; is_demo: boolean }>(`${prefix(r)}/map`),

  /** Sends only the question plus the last few messages (the backend trims further). */
  ask: (r: RepoRef, question: string, history: ChatMessage[]) =>
    request<ChatResponse>(`${prefix(r)}/ask`, {
      method: "POST",
      body: JSON.stringify({
        question,
        history: history.slice(-4).map((m) => ({ role: m.role, content: m.content.slice(0, 300) })),
      }),
    }),
};

export { ApiError };

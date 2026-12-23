export interface Repository {
  name: string;
  owner: string;
  full_name: string;
  description: string | null;
  language: string | null;
  private: boolean;
  updated_at: string;
  default_branch: string;
}

export interface Evidence {
  file: string;
  start_line?: number | null;
  end_line?: number | null;
  snippet?: string | null;
  section?: string | null;
  symbol?: string | null;
}

export interface Finding {
  title: string;
  type: string;
  severity: "High" | "Medium" | "Low";
  confidence: number;
  explanation: string;
  documentation_evidence?: Evidence | null;
  code_evidence?: Evidence | null;
  suggested_update?: string | null;
  evidence_verified?: boolean;
}

export interface IndexStats {
  embedded: number;
  reused: number;
  deleted: number;
  total: number;
  history_items?: number;
  embedding_model?: string;
}

export interface StepReport {
  status: "ok" | "skipped" | "failed";
  message?: string;
  gemini_calls?: number;
  cached?: boolean;
}

export interface HealthData {
  repository: string;
  /** null when consistency analysis did not run (e.g. no Gemini key / quota exhausted). */
  health_score: number | null;
  total_findings: number;
  high: number;
  medium: number;
  low: number;
  affected_files: string[];
  documentation_coverage?: number | null;
  last_analysis_time?: string | null;
  is_demo: boolean;
  note: string;
  analysis_complete: boolean;
  analysis_message?: string | null;
  warnings: string[];
  index?: IndexStats | null;
}

export interface HistoryEvent {
  title: string;
  what_changed: string;
  when?: string | null;
  commit_sha?: string | null;
  related_pr?: string | null;
  related_issue?: string | null;
  why: string;
  why_evidence?: string | null;
  sources?: string[];
  files_changed: string[];
}

export interface ChatSource {
  file: string;
  type: string;
  start_line?: number | null;
  end_line?: number | null;
  symbol?: string | null;
  section?: string | null;
  snippet?: string | null;
}

export type ChatStatus = "answered" | "out_of_scope" | "insufficient_evidence" | "history_unavailable";

export interface ChatResponse {
  answer: string;
  sources: ChatSource[];
  status: ChatStatus;
  gemini_used: boolean;
  demo: boolean;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  sources?: ChatSource[];
  status?: ChatStatus;
}

export interface AnalysisStatus {
  repository: string;
  status: "in_progress" | "complete" | "error";
  steps: Record<string, boolean>;
  error?: string | null;
  warnings?: string[];
  index?: IndexStats | null;
}

export interface CurrentUser {
  login: string;
  name: string | null;
  avatar_url: string | null;
}

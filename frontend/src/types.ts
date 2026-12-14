export type IssueSeverity = "low" | "medium" | "high";
export type IssueCategory =
  | "complexity"
  | "duplication"
  | "solid"
  | "smell"
  | "style"
  | "error";
export type JobStatus = "pending" | "running" | "completed" | "failed";

export interface Issue {
  tool: string;
  rule_id: string;
  category: IssueCategory;
  severity: IssueSeverity;
  file_path: string;
  line: number;
  end_line: number | null;
  symbol: string | null;
  message: string;
  score: number | null;
}

export interface RefactorSuggestion {
  issue: Issue;
  explanation: string;
  suggested_code: string;
  unified_diff: string;
  context_chunk_ids: string[];
}

export interface AnalysisReport {
  target: string;
  total_chunks: number;
  total_issues: number;
  issues: Issue[];
  suggestions: RefactorSuggestion[];
}

export interface JobResponse {
  job_id: string;
  status: JobStatus;
  error: string | null;
  report: AnalysisReport | null;
  progress_done: number;
  progress_total: number;
}

export interface ServerConfig {
  allow_local_path: boolean;
  max_issues: number;
  max_python_files: number;
  demo_repo_url: string | null;
}

export interface AnalyzePayload {
  repo_url?: string;
  local_path?: string;
  min_complexity: number;
  max_issues: number;
}
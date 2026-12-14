import type { AnalyzePayload, JobResponse, ServerConfig } from "./types";

export async function getServerConfig(): Promise<ServerConfig> {
  const res = await fetch("/api/v1/config");
  if (!res.ok) {
    throw new Error(`Failed to load server config (${res.status})`);
  }
  return res.json();
}

export async function startAnalysis(payload: AnalyzePayload): Promise<JobResponse> {
  const res = await fetch("/api/v1/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail ?? `Request failed with status ${res.status}`);
  }
  return res.json();
}

export async function getJobStatus(jobId: string): Promise<JobResponse> {
  const res = await fetch(`/api/v1/jobs/${jobId}`);
  if (!res.ok) {
    throw new Error(`Failed to fetch job ${jobId} (${res.status})`);
  }
  return res.json();
}

export function getMarkdownReportUrl(jobId: string): string {
  return `/api/v1/jobs/${jobId}/report.md`;
}
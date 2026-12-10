import { type FormEvent, useEffect, useState } from "react";import { getJobStatus, getMarkdownReportUrl, startAnalysis } from "./api";
import { DiffViewer } from "./components/DiffViewer";
import type { IssueCategory, JobResponse } from "./types";

export default function App() {
  const [mode, setMode] = useState<"local" | "repo">("local");
  const [target, setTarget] = useState("D:\\Code-Analyzt\\app");
  const [minComplexity, setMinComplexity] = useState(6);
  const [maxIssues, setMaxIssues] = useState(3);
  const [job, setJob] = useState<JobResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<"all" | IssueCategory>("all");

  const isRunning = job?.status === "pending" || job?.status === "running";

  useEffect(() => {
    if (!job || !isRunning) return;

    const timer = window.setInterval(async () => {
      try {
        const updated = await getJobStatus(job.job_id);
        setJob(updated);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Polling failed");
      }
    }, 2500);

    return () => window.clearInterval(timer);
  }, [job, isRunning]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setJob(null);
    try {
      const payload =
        mode === "repo"
          ? { repo_url: target.trim(), min_complexity: minComplexity, max_issues: maxIssues }
          : { local_path: target.trim(), min_complexity: minComplexity, max_issues: maxIssues };
      const created = await startAnalysis(payload);
      setJob(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start analysis");
    }
  }

  const report = job?.report;
  const filteredIssues =
    report?.issues.filter((i) => categoryFilter === "all" || i.category === categoryFilter) ?? [];

  return (
    <div className="container">
      <header className="header">
        <div>
          <h1>Code-Insight AI</h1>
          <p className="muted">Static analysis + local Ollama RAG code review</p>
        </div>
        {job?.status === "completed" && (
          <a className="btn-secondary" href={getMarkdownReportUrl(job.job_id)} download>
            Download Report (.md)
          </a>
        )}
      </header>

      <form className="card form-grid" onSubmit={handleSubmit}>
        <div className="tabs">
          <button
            type="button"
            className={mode === "local" ? "tab active" : "tab"}
            onClick={() => setMode("local")}
          >
            Local Path
          </button>
          <button
            type="button"
            className={mode === "repo" ? "tab active" : "tab"}
            onClick={() => setMode("repo")}
          >
            Git Repo URL
          </button>
        </div>

        <input
          type="text"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          placeholder={mode === "repo" ? "https://github.com/org/repo" : "D:\\path\\to\\project"}
          required
        />

        <div className="controls">
          <label>
            Min Complexity
            <input
              type="number"
              min={1}
              max={50}
              value={minComplexity}
              onChange={(e) => setMinComplexity(Number(e.target.value))}
            />
          </label>
          <label>
            Max AI Suggestions
            <input
              type="number"
              min={1}
              max={20}
              value={maxIssues}
              onChange={(e) => setMaxIssues(Number(e.target.value))}
            />
          </label>
          <button type="submit" className="btn-primary" disabled={isRunning}>
            {isRunning ? `Analyzing (${job?.status})...` : "Analyze Code"}
          </button>
        </div>
      </form>

      {error && <div className="banner error">{error}</div>}
      {job?.status === "failed" && <div className="banner error">Job failed: {job.error}</div>}
      {isRunning && (
        <div className="banner info">
          Job <code>{job?.job_id}</code> is <strong>{job?.status}</strong> — running analyzers &
          Ollama RAG...
        </div>
      )}

      {report && (
        <>
          <section className="stats">
            <div className="card stat">
              <span>Target</span>
              <strong>{report.target}</strong>
            </div>
            <div className="card stat">
              <span>Indexed Chunks</span>
              <strong>{report.total_chunks}</strong>
            </div>
            <div className="card stat">
              <span>Total Issues</span>
              <strong>{report.total_issues}</strong>
            </div>
            <div className="card stat">
              <span>AI Suggestions</span>
              <strong>{report.suggestions.length}</strong>
            </div>
          </section>

          <section className="section">
            <h2>AI Refactoring Suggestions</h2>
            {report.suggestions.map((s, idx) => (
              <article key={idx} className="card suggestion">
                <div className="suggestion-head">
                  <code>
                    {s.issue.file_path}:{s.issue.line}
                  </code>
                  <span className={`badge ${s.issue.severity}`}>{s.issue.severity}</span>
                  <span className="badge neutral">{s.issue.category}</span>
                </div>
                <p className="finding">{s.issue.message}</p>
                <p>{s.explanation}</p>
                <DiffViewer diff={s.unified_diff} fallbackCode={s.suggested_code} />
              </article>
            ))}
          </section>

          <section className="section">
            <div className="section-head">
              <h2>All Findings ({filteredIssues.length})</h2>
              <select
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value as "all" | IssueCategory)}
              >
                <option value="all">All categories</option>
                <option value="complexity">Complexity</option>
                <option value="duplication">Duplication</option>
                <option value="solid">SOLID</option>
                <option value="smell">Smell</option>
                <option value="style">Style</option>
                <option value="error">Error</option>
              </select>
            </div>
            <div className="card table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Severity</th>
                    <th>Category</th>
                    <th>Tool / Rule</th>
                    <th>Location</th>
                    <th>Message</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredIssues.map((issue, i) => (
                    <tr key={i}>
                      <td>
                        <span className={`badge ${issue.severity}`}>{issue.severity}</span>
                      </td>
                      <td>{issue.category}</td>
                      <td>
                        {issue.tool} (<code>{issue.rule_id}</code>)
                      </td>
                      <td>
                        <code>
                          {issue.file_path}:{issue.line}
                        </code>
                      </td>
                      <td>{issue.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
import { type FormEvent, useEffect, useRef, useState } from "react";
import { getJobStatus, getMarkdownReportUrl, getServerConfig, startAnalysis } from "./api";
import { DiffViewer } from "./components/DiffViewer";
import { ColdEmailCrowdHero } from "@/components/ui/cold-email-crowd-hero";
import { withStableKeys } from "./keys";
import type { Issue, IssueCategory, JobResponse, ServerConfig } from "./types";

const issueKey = (i: Issue) => `${i.file_path}:${i.line}:${i.tool}:${i.rule_id}`;

export default function App() {
  const [mode, setMode] = useState<"local" | "repo">("local");
  const [target, setTarget] = useState(String.raw`D:\Code-Analyzt\app`);
  const [minComplexity, setMinComplexity] = useState(6);
  const [maxIssues, setMaxIssues] = useState(3);
  const [job, setJob] = useState<JobResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<"all" | IssueCategory>("all");
  const [config, setConfig] = useState<ServerConfig | null>(null);
  const targetInputRef = useRef<HTMLInputElement>(null);

  // A public server disables local paths: switch to repo mode and pre-fill its sample repo.
  useEffect(() => {
    getServerConfig()
      .then((cfg) => {
        setConfig(cfg);
        setMaxIssues((n) => Math.min(n, cfg.max_issues));
        if (!cfg.allow_local_path) {
          setMode("repo");
          setTarget(cfg.demo_repo_url ?? "");
        }
      })
      .catch(() => setConfig(null)); // older server without /config: keep local defaults
  }, []);

  const allowLocal = config?.allow_local_path ?? true;

  function scrollToAnalyzer() {
    document.getElementById("analyzer")?.scrollIntoView({ behavior: "smooth" });
    window.setTimeout(() => targetInputRef.current?.focus(), 350);
  }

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
  }, [job?.job_id, isRunning]);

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
    <>
      <ColdEmailCrowdHero onStartAnalyze={scrollToAnalyzer} />
      <main id="analyzer" className="container">
        <header className="header">
        <div>
          <h1>Analyzt AI</h1>
          <p className="muted">Static analysis and LLM-powered (RAG) code review</p>
        </div>
        {job?.status === "completed" && (
          <a className="btn-secondary" href={getMarkdownReportUrl(job.job_id)} download>
            Download Report (.md)
          </a>
        )}
      </header>

      <form className="card form-grid" onSubmit={handleSubmit}>
        {allowLocal && (
          <fieldset className="tabs">
            <legend className="sr-only">Target source type</legend>
            <button
              type="button"
              className={mode === "local" ? "tab active" : "tab"}
              aria-pressed={mode === "local"}
              onClick={() => setMode("local")}
            >
              Local Path
            </button>
            <button
              type="button"
              className={mode === "repo" ? "tab active" : "tab"}
              aria-pressed={mode === "repo"}
              onClick={() => setMode("repo")}
            >
              Git Repo URL
            </button>
          </fieldset>
        )}

        <label htmlFor="target-input" className="sr-only">
          {mode === "repo" ? "Git repository URL" : "Local directory path"}
        </label>
        <input
          ref={targetInputRef}
          id="target-input"
          type="text"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          placeholder={mode === "repo" ? "https://github.com/org/repo" : String.raw`D:\path\to\project`}
          aria-required="true"
          required
        />
        {!allowLocal && (
          <p className="muted">
            Public GitHub repositories
            {config?.max_python_files ? ` up to ${config.max_python_files} Python files` : ""}.
            This free demo server is slow: a small repo takes about 2 minutes, and the first
            request after a quiet period can take a minute longer while the server wakes up.
          </p>
        )}

        <div className="controls">
          <label htmlFor="min-complexity-input">
            <span>Min Complexity</span>
            <input
              id="min-complexity-input"
              type="number"
              min={1}
              max={50}
              value={minComplexity}
              onChange={(e) => setMinComplexity(Number(e.target.value))}
            />
          </label>
          <label htmlFor="max-issues-input">
            <span>Max AI Suggestions</span>
            <input
              id="max-issues-input"
              type="number"
              min={1}
              max={config?.max_issues ?? 20}
              value={maxIssues}
              onChange={(e) => setMaxIssues(Number(e.target.value))}
            />
          </label>
          <button type="submit" className="btn-primary" disabled={isRunning}>
            {isRunning ? `Analyzing (${job?.status})…` : "Analyze Code"}
          </button>
        </div>
      </form>

      {error && (
        <div className="banner error" role="alert">
          {error}
        </div>
      )}
      {job?.status === "failed" && (
        <div className="banner error" role="alert">
          Job failed: {job.error}
        </div>
      )}
      {isRunning && (
        <div className="banner info" role="status" aria-live="polite">
          Job <code>{job?.job_id}</code> is <strong>{job?.status}</strong>:{" "}
          {job && job.progress_total > 0
            ? `generating AI suggestions (${job.progress_done}/${job.progress_total})…`
            : "running static analysis (radon, pylint, duplication and SOLID checks)…"}
        </div>
      )}

      {report && (
        <>
          <section className="stats" aria-label="Analysis summary">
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

          <section id="suggestions" className="section">
            <h2>AI Refactoring Suggestions</h2>
            {report.suggestions.length === 0 ? (
              <p className="muted">No AI refactoring suggestions were generated for this run.</p>
            ) : (
              withStableKeys(report.suggestions, (s) => issueKey(s.issue)).map(({ item: s, key }) => (
                <article key={key} className="card suggestion">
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
              ))
            )}
          </section>

          <section id="findings" className="section">
            <div className="section-head">
              <h2>All Findings ({filteredIssues.length})</h2>
              <label htmlFor="category-filter" className="sr-only">
                Filter findings by category
              </label>
              <select
                id="category-filter"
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
                <caption className="sr-only">Static-analysis findings</caption>
                <thead>
                  <tr>
                    <th scope="col">Severity</th>
                    <th scope="col">Category</th>
                    <th scope="col">Tool / Rule</th>
                    <th scope="col">Location</th>
                    <th scope="col">Message</th>
                  </tr>
                </thead>
                <tbody>
                  {withStableKeys(filteredIssues, issueKey).map(({ item: issue, key }) => (
                    <tr key={key}>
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
      </main>
    </>
  );
}

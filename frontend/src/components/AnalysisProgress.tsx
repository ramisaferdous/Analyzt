import { useEffect, useState } from "react";
import type { JobResponse } from "../types";

interface Props {
  readonly job: JobResponse;
  readonly startedAt: number;
}

function formatElapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(total / 60);
  const seconds = String(total % 60).padStart(2, "0");
  return `${minutes}:${seconds}`;
}

/** Friendly two-step progress for a running analysis: code checks, then AI suggestions. */
export function AnalysisProgress({ job, startedAt }: Props) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const writingSuggestions = job.progress_total > 0;
  const percent = writingSuggestions
    ? Math.round((job.progress_done / job.progress_total) * 100)
    : null;

  let title: string;
  let detail: string;
  if (job.status === "pending") {
    title = "Getting ready…";
    detail = "Your analysis will start in a moment.";
  } else if (writingSuggestions) {
    title = `Writing AI suggestions: ${job.progress_done} of ${job.progress_total}`;
    detail =
      "The findings are ready below. Each suggestion takes up to a minute.";
  } else {
    title = "Checking your code…";
    detail =
      "Looking for complex, duplicated and error-prone code. This can take a few minutes.";
  }

  return (
    <div
      className="banner info progress-banner"
      role="status"
      aria-live="polite"
    >
      <div className="progress-head">
        <span className="progress-step">
          Step {writingSuggestions ? 2 : 1} of 2
        </span>
        <span className="progress-elapsed" aria-label="Elapsed time">
          {formatElapsed(now - startedAt)}
        </span>
      </div>
      <strong className="progress-title">{title}</strong>
      <div
        className={`progress-track${percent === null ? " indeterminate" : ""}`}
        role="progressbar"
        aria-label="Analysis progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent ?? undefined}
      >
        <div
          className="progress-fill"
          style={percent === null ? undefined : { width: `${percent}%` }}
        />
      </div>
      <p className="progress-detail">{detail}</p>
    </div>
  );
}

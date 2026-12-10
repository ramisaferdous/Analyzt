interface DiffViewerProps {
  diff: string;
  fallbackCode?: string;
}

function lineClass(line: string): string {
  if (line.startsWith("+++") || line.startsWith("---")) return "diff-meta";
  if (line.startsWith("@@")) return "diff-hunk";
  if (line.startsWith("+")) return "diff-add";
  if (line.startsWith("-")) return "diff-del";
  return "diff-ctx";
}

export function DiffViewer({ diff, fallbackCode }: DiffViewerProps) {
  if (!diff.trim()) {
    return fallbackCode ? (
      <pre className="code-fallback">{fallbackCode}</pre>
    ) : (
      <p className="muted">No code diff generated for this suggestion.</p>
    );
  }

  const lines = diff.split("\n");
  return (
    <div className="diff-box" role="region" aria-label="Unified diff">
      {lines.map((line, index) => (
        <div key={index} className={`diff-line ${lineClass(line)}`}>
          <code>{line || " "}</code>
        </div>
      ))}
    </div>
  );
}
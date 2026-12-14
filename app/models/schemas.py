from enum import Enum

from pydantic import BaseModel, Field, model_validator


class IssueSeverity(str, Enum):
    """Normalized severity levels across static analyzers."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class IssueCategory(str, Enum):
    """Normalized issue categories for downstream RAG prompting."""

    COMPLEXITY = "complexity"
    DUPLICATION = "duplication"
    SOLID = "solid"
    SMELL = "smell"
    STYLE = "style"
    ERROR = "error"


class Issue(BaseModel):
    """Normalized static-analysis finding for a single code location."""

    tool: str = Field(..., description="Analyzer that reported the issue (e.g. radon, pylint).")
    rule_id: str = Field(..., description="Analyzer rule or rank identifier.")
    category: IssueCategory
    severity: IssueSeverity
    file_path: str = Field(..., description="POSIX path relative to the analyzed root directory.")
    line: int = Field(..., ge=1, description="1-based start line number.")
    end_line: int | None = Field(default=None, ge=1, description="1-based end line number.")
    symbol: str | None = Field(default=None, description="Function, method, or class name.")
    language: str = Field(default="python", description="Source language of the flagged file.")
    message: str
    score: float | None = Field(
        default=None,
        description="Optional numeric metric (e.g. cyclomatic complexity).",
    )

    
class CodeChunk(BaseModel):
    """A self-contained slice of source code indexed for RAG retrieval."""

    chunk_id: str = Field(..., description="Unique ID, e.g. path:start_line-end_line.")
    file_path: str = Field(..., description="POSIX path relative to analyzed root.")
    start_line: int = Field(..., ge=1)
    end_line: int = Field(..., ge=1)
    symbol: str | None = Field(default=None, description="Function or class name.")
    kind: str = Field(..., description="Chunk origin: function, class, or window.")
    language: str = Field(default="python", description="Source language of the chunk.")
    content: str

class RefactorSuggestion(BaseModel):
    """LLM-generated explanation and code diff for a single static-analysis issue."""

    issue: Issue
    explanation: str
    suggested_code: str
    unified_diff: str
    context_chunk_ids: list[str] = Field(default_factory=list)
    related_issues: list[Issue] = Field(
        default_factory=list,
        description="Other findings in the same code chunk, addressed by the same suggestion.",
    )

class JobStatus(str, Enum):
    """Lifecycle states of an asynchronous analysis job."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ServerConfig(BaseModel):
    """What the UI needs to know about this server's limits (never secrets)."""

    allow_local_path: bool
    max_issues: int
    max_python_files: int
    demo_repo_url: str | None


class AnalyzeRequest(BaseModel):
    """Request payload for starting a repository analysis."""

    repo_url: str | None = Field(default=None, description="HTTPS or SSH Git repository URL.")
    local_path: str | None = Field(default=None, description="Local directory path to analyze.")
    min_complexity: int = Field(default=6, ge=1, le=50)
    max_issues: int | None = Field(
        default=None,
        ge=1,
        le=100,
        description="Maximum number of LLM suggestions (calls) to generate; findings in the "
        "same function share one call.",
    )

    @model_validator(mode="after")
    def validate_exactly_one_target(self) -> "AnalyzeRequest":
        """Require either repo_url or local_path, but not both."""
        has_url = bool(self.repo_url and self.repo_url.strip())
        has_path = bool(self.local_path and self.local_path.strip())
        if has_url == has_path:
            raise ValueError("Provide exactly one of 'repo_url' or 'local_path'.")
        return self


class AnalysisReport(BaseModel):
    """Final aggregated static-analysis and RAG refactoring report."""

    target: str
    total_chunks: int
    total_issues: int
    issues: list[Issue] = Field(default_factory=list)
    suggestions: list[RefactorSuggestion] = Field(default_factory=list)


class JobResponse(BaseModel):
    """Response model for job creation and status polling."""

    job_id: str
    status: JobStatus
    error: str | None = None
    report: AnalysisReport | None = None
    progress_done: int = Field(default=0, ge=0, description="LLM suggestions attempted so far.")
    progress_total: int = Field(default=0, ge=0, description="LLM suggestions planned.")
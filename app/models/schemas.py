from enum import Enum

from pydantic import BaseModel, Field


class IssueSeverity(str, Enum):
    """Normalized severity levels across static analyzers."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class IssueCategory(str, Enum):
    """Normalized issue categories for downstream RAG prompting."""

    COMPLEXITY = "complexity"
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
    content: str

class RefactorSuggestion(BaseModel):
    """LLM-generated explanation and code diff for a single static-analysis issue."""

    issue: Issue
    explanation: str
    suggested_code: str
    unified_diff: str
    context_chunk_ids: list[str] = Field(default_factory=list)
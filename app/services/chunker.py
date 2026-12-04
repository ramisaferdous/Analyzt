import ast
import logging
from pathlib import Path

from app.models.schemas import CodeChunk
from app.services.static_analyzer import discover_python_files

logger = logging.getLogger(__name__)

"code er first and last line number nei code blocks er and ei portion take extract kore as a string"
def _slice_lines(lines: list[str], start_line: int, end_line: int) -> str:
    """Return 1-based inclusive line slice joined as text."""
    return "\n".join(lines[start_line - 1 : end_line])


def _window_chunks(
    lines: list[str],
    file_path: str,
    start_line: int,
    end_line: int,
    max_lines: int,
    overlap: int = 10,
    symbol: str | None = None,
) -> list[CodeChunk]:
    """Splits a large block of code into smaller chunks of a fixed maximum size."""
    step = max(1, max_lines - overlap)
    chunks: list[CodeChunk] = []
    cursor = start_line

    while cursor <= end_line:
        window_end = min(end_line, cursor + max_lines - 1)
        chunks.append(
            CodeChunk(
                chunk_id=f"{file_path}:{cursor}-{window_end}",
                file_path=file_path,
                start_line=cursor,
                end_line=window_end,
                symbol=symbol,
                kind="window",
                content=_slice_lines(lines, cursor, window_end),
            )
        )
        if window_end == end_line:
            break
        cursor += step

    return chunks


def chunk_python_file(
    file_path: Path,
    root: Path,
    max_chunk_lines: int = 80,
) -> list[CodeChunk]:
    """Split a Python file into AST function/class chunks with line-window fallback."""
    source = file_path.read_text(encoding="utf-8", errors="replace")
    lines = source.splitlines()
    if not lines:
        return []

    rel_path = file_path.resolve().relative_to(root.resolve()).as_posix()

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        logger.warning("Falling back to line chunking for %s (%s)", rel_path, exc)
        return _window_chunks(lines, rel_path, 1, len(lines), max_chunk_lines)

    chunks: list[CodeChunk] = []
    covered_nodes = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

    for node in tree.body:
        if not isinstance(node, covered_nodes) or node.end_lineno is None:
            continue

        start = node.lineno
        end = node.end_lineno
        kind = "class" if isinstance(node, ast.ClassDef) else "function"

        if (end - start + 1) <= max_chunk_lines:
            chunks.append(
                CodeChunk(
                    chunk_id=f"{rel_path}:{start}-{end}",
                    file_path=rel_path,
                    start_line=start,
                    end_line=end,
                    symbol=node.name,
                    kind=kind,
                    content=_slice_lines(lines, start, end),
                )
            )
        else:
            chunks.extend(
                _window_chunks(
                    lines,
                    rel_path,
                    start,
                    end,
                    max_chunk_lines,
                    symbol=node.name,
                )
            )

    # If the file only has module-level statements (no functions/classes), index it as windows.
    if not chunks:
        return _window_chunks(lines, rel_path, 1, len(lines), max_chunk_lines)

    return chunks


def chunk_directory(target_dir: Path, max_chunk_lines: int = 80) -> list[CodeChunk]:
    """Discover and chunk all Python files inside target_dir."""
    root = target_dir.resolve()
    all_chunks: list[CodeChunk] = []
    for py_file in discover_python_files(root):
        all_chunks.extend(chunk_python_file(py_file, root, max_chunk_lines=max_chunk_lines))
    return all_chunks
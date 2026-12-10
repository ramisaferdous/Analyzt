import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


@dataclass(frozen=True)
class ResolvedTarget:
    """Represents a validated local directory ready for analysis."""

    path: Path
    display_name: str
    cleanup_dir: Path | None = None

    def cleanup(self) -> None:
        """Delete temporary cloned directories, never user-supplied local paths."""
        if self.cleanup_dir is not None and self.cleanup_dir.exists():
            shutil.rmtree(self.cleanup_dir, ignore_errors=True)


def _validate_repo_url(repo_url: str) -> str:
    cleaned = repo_url.strip()
    if cleaned.startswith("git@"):
        return cleaned
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("repo_url must be an http(s):// or git@ repository URL.")
    return cleaned


def resolve_target(
    repo_url: str | None,
    local_path: str | None,
    work_dir: Path,
    job_id: str,
    clone_timeout_seconds: int = 60,
) -> ResolvedTarget:
    """Resolve a local path or shallow-clone a remote Git repository."""
    if local_path:
        target = Path(local_path).expanduser().resolve()
        if not target.is_dir():
            raise ValueError(f"Local directory does not exist: {local_path}")
        return ResolvedTarget(path=target, display_name=target.name, cleanup_dir=None)

    if not repo_url:
        raise ValueError("Either repo_url or local_path must be provided.")

    safe_url = _validate_repo_url(repo_url)
    dest = (work_dir / job_id).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)

    try:
        subprocess.run(
            ["git", "clone", "--depth", "1", "--", safe_url, str(dest)],
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            timeout=clone_timeout_seconds,
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        shutil.rmtree(dest, ignore_errors=True)
        detail = (
            exc.stderr.strip()
            if isinstance(exc, subprocess.CalledProcessError) and exc.stderr
            else str(exc)
        )
        raise RuntimeError(f"Failed to clone repository: {detail}") from exc

    repo_name = safe_url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git") or job_id
    return ResolvedTarget(path=dest, display_name=repo_name, cleanup_dir=dest)
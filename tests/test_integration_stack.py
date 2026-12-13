"""End-to-end test against real Redis, PostgreSQL and a real Celery worker process.

Skipped unless RUN_INTEGRATION=1 (CI sets it). It also needs INTEGRATION_DATABASE_URL and
INTEGRATION_REDIS_URL. The API and the worker run as separate OS processes, exactly like the
Docker Compose deployment; only Ollama is replaced by a small fake HTTP server.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("RUN_INTEGRATION") != "1",
        reason="needs real Redis/PostgreSQL; set RUN_INTEGRATION=1 (see README)",
    ),
]

CHAT_DELAY_SECONDS = 1.5  # slow enough to observe results arriving one by one
FUNCTIONS = 3


class _FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *args: object) -> None:  # keep test output quiet
        pass

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/embed":
            payload = {"embeddings": [[float(len(text)), 1.0] for text in body["input"]]}
        else:
            time.sleep(CHAT_DELAY_SECONDS)
            reply = {"explanation": "Split it up.", "refactored_code": "def f():\n    pass"}
            payload = {"message": {"content": json.dumps(reply)}}
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _tail(path: Path, lines: int = 40) -> str:
    if not path.exists():
        return ""
    return "\n".join(path.read_text(errors="replace").splitlines()[-lines:])


@pytest.fixture(scope="module")
def fake_ollama() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def stack_env(tmp_path_factory: pytest.TempPathFactory, fake_ollama: str) -> dict[str, str]:
    data = tmp_path_factory.mktemp("stack")
    return {
        **os.environ,
        "REDIS_URL": os.environ["INTEGRATION_REDIS_URL"],
        "DATABASE_URL": os.environ["INTEGRATION_DATABASE_URL"],
        "CELERY_QUEUE": f"it-{uuid.uuid4().hex[:8]}",  # isolates this run from other workers
        "OLLAMA_BASE_URL": fake_ollama,
        "CHROMA_PERSIST_DIR": str(data / "chroma"),
        "WORK_DIR": str(data / "repos"),
        "ALLOW_LOCAL_PATH": "true",
        "LLM_PROVIDER": "ollama",
        "TOP_K_CONTEXT": "2",
    }


@pytest.fixture(scope="module")
def worker(stack_env: dict[str, str], tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    log = tmp_path_factory.mktemp("logs") / "worker.log"
    with log.open("w") as handle:
        proc = subprocess.Popen(
            [
                sys.executable, "-m", "celery", "-A", "app.worker.celery_app", "worker",
                "-Q", stack_env["CELERY_QUEUE"], "--concurrency=1", "-l", "info",
            ],  # fmt: skip
            env=stack_env,
            stdout=handle,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.time() + 60
            while " ready." not in log.read_text(errors="replace"):
                assert proc.poll() is None, f"worker exited early:\n{_tail(log)}"
                assert time.time() < deadline, f"worker not ready:\n{_tail(log)}"
                time.sleep(0.5)
            yield
        finally:
            proc.terminate()
            proc.wait(timeout=20)


class _Api:
    """A uvicorn process serving the FastAPI app."""

    def __init__(self, env: dict[str, str], log: Path) -> None:
        self.port = _free_port()
        self.log = log
        self._handle = log.open("w")
        self.proc = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning",
            ],  # fmt: skip
            env=env,
            stdout=self._handle,
            stderr=subprocess.STDOUT,
        )
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=30)
        deadline = time.time() + 60
        while time.time() < deadline:
            assert self.proc.poll() is None, f"API exited early:\n{_tail(log)}"
            try:
                if self.client.get("/health").status_code == 200:
                    return
            except httpx.TransportError:
                time.sleep(0.5)
        raise AssertionError(f"API did not become healthy:\n{_tail(log)}")

    def stop(self) -> None:
        self.client.close()
        self.proc.terminate()
        self.proc.wait(timeout=20)
        self._handle.close()


def _sample_repo(root: Path) -> Path:
    repo = root / "sample"
    repo.mkdir()
    code = ""
    for n in range(FUNCTIONS):
        branches = "".join(f"    if {v}:\n        return {i}\n" for i, v in enumerate("abcdef"))
        code += f"def risky{n}(a, b, c, d, e, f):\n{branches}    return 0\n\n"
    (repo / "demo.py").write_text(code, encoding="utf-8")
    return repo


def test_job_runs_on_worker_streams_results_and_survives_api_restart(
    worker: None,
    stack_env: dict[str, str],
    tmp_path: Path,
) -> None:
    repo = _sample_repo(tmp_path)
    api = _Api(stack_env, tmp_path / "api1.log")
    try:
        health = api.client.get("/health").json()
        assert (health["job_store"], health["job_runner"]) == ("sql", "celery")

        resp = api.client.post("/api/v1/analyze", json={"local_path": str(repo), "max_issues": 10})
        assert resp.status_code == 202
        job_id = resp.json()["job_id"]

        states: list[tuple[str, int, int]] = []  # (status, suggestions so far, planned)
        deadline = time.time() + 120
        job: dict = {}
        while time.time() < deadline:
            job = api.client.get(f"/api/v1/jobs/{job_id}").json()
            suggestions = len(job["report"]["suggestions"]) if job["report"] else 0
            states.append((job["status"], suggestions, job["progress_total"]))
            if job["status"] in ("completed", "failed"):
                break
            time.sleep(0.3)

        assert job["status"] == "completed", job.get("error")
        assert len(job["report"]["suggestions"]) == FUNCTIONS
        assert job["progress_done"] == job["progress_total"] == FUNCTIONS
        partial = [s for s in states if s[0] == "running" and 0 < s[1] < FUNCTIONS]
        assert partial, f"results never arrived incrementally: {states}"
    finally:
        api.stop()

    # The finished job lives in PostgreSQL, so a brand-new API process still serves it.
    restarted = _Api(stack_env, tmp_path / "api2.log")
    try:
        again = restarted.client.get(f"/api/v1/jobs/{job_id}").json()
        assert again["status"] == "completed"
        assert len(again["report"]["suggestions"]) == FUNCTIONS
        assert restarted.client.get(f"/api/v1/jobs/{job_id}/report.md").status_code == 200
    finally:
        restarted.stop()

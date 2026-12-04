from pathlib import Path

from app.services.chunker import chunk_directory, chunk_python_file


def test_chunk_python_file_extracts_functions_and_classes(tmp_path: Path) -> None:
    target = tmp_path / "module.py"
    target.write_text(
        '''def greet(name: str) -> str:
    return f"hi {name}"


class Greeter:
    def hello(self) -> str:
        return "hello"
''',
        encoding="utf-8",
    )

    chunks = chunk_python_file(target, tmp_path, max_chunk_lines=80)

    assert [(c.symbol, c.kind, c.start_line, c.end_line) for c in chunks] == [
        ("greet", "function", 1, 2),
        ("Greeter", "class", 5, 7),
    ]
    assert chunks[0].chunk_id == "module.py:1-2"


def test_chunk_python_file_splits_large_function_into_windows(tmp_path: Path) -> None:
    body = "\n".join(f"    x_{i} = {i}" for i in range(25))
    target = tmp_path / "big.py"
    target.write_text(f"def huge():\n{body}\n    return x_0\n", encoding="utf-8")

    chunks = chunk_python_file(target, tmp_path, max_chunk_lines=10)

    assert len(chunks) > 1
    assert all(c.kind == "window" and c.symbol == "huge" for c in chunks)
    assert all((c.end_line - c.start_line + 1) <= 10 for c in chunks)


def test_chunk_directory_handles_syntax_error_fallback(tmp_path: Path) -> None:
    broken = tmp_path / "broken.py"
    broken.write_text("def oops(:\n    pass\n", encoding="utf-8")

    chunks = chunk_directory(tmp_path, max_chunk_lines=50)

    assert len(chunks) == 1
    assert chunks[0].kind == "window"
    assert chunks[0].file_path == "broken.py"
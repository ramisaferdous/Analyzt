import ast
import logging
from pathlib import Path

from app.models.schemas import Issue, IssueCategory, IssueSeverity

logger = logging.getLogger(__name__)


def _relative_posix(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _base_names(node: ast.ClassDef) -> set[str]:
    names: set[str] = set()
    for base in node.bases:
        if isinstance(base, ast.Name):
            names.add(base.id)
        elif isinstance(base, ast.Attribute):
            names.add(base.attr)
    return names


def _elif_chain_length(if_node: ast.If) -> int:
    """Count consecutive if/elif branches."""
    length = 1
    current = if_node
    while len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
        length += 1
        current = current.orelse[0]
    return length


def _check_class_solid(node: ast.ClassDef, rel_path: str) -> list[Issue]:
    issues: list[Issue] = []
    methods = [
        item
        for item in node.body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not (item.name.startswith("__") and item.name.endswith("__"))
    ]

    bases = _base_names(node)
    if bases & {"ABC", "Protocol"} and len(methods) > 7:
        issues.append(
            Issue(
                tool="solid",
                rule_id="SOLID-ISP",
                category=IssueCategory.SOLID,
                severity=IssueSeverity.MEDIUM,
                file_path=rel_path,
                line=node.lineno,
                end_line=node.end_lineno,
                symbol=node.name,
                message=(
                    f"Interface '{node.name}' defines {len(methods)} methods; "
                    "consider splitting into smaller role-specific protocols (ISP)."
                ),
            )
        )
    elif len(methods) > 10:
        issues.append(
            Issue(
                tool="solid",
                rule_id="SOLID-SRP",
                category=IssueCategory.SOLID,
                severity=IssueSeverity.MEDIUM,
                file_path=rel_path,
                line=node.lineno,
                end_line=node.end_lineno,
                symbol=node.name,
                message=(
                    f"Class '{node.name}' has {len(methods)} methods; "
                    "consider separating responsibilities (SRP)."
                ),
            )
        )
    return issues


def _check_function_solid(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    rel_path: str,
) -> list[Issue]:
    issues: list[Issue] = []
    if node.end_lineno is not None:
        span = node.end_lineno - node.lineno + 1
        if span > 60:
            issues.append(
                Issue(
                    tool="solid",
                    rule_id="SOLID-SRP",
                    category=IssueCategory.SOLID,
                    severity=IssueSeverity.LOW,
                    file_path=rel_path,
                    line=node.lineno,
                    end_line=node.end_lineno,
                    symbol=node.name,
                    message=(
                        f"Function '{node.name}' spans {span} lines; "
                        "consider extracting focused helper functions (SRP)."
                    ),
                )
            )

    for child in ast.walk(node):
        if isinstance(child, ast.If) and _elif_chain_length(child) >= 4:
            branches = _elif_chain_length(child)
            issues.append(
                Issue(
                    tool="solid",
                    rule_id="SOLID-OCP",
                    category=IssueCategory.SOLID,
                    severity=IssueSeverity.MEDIUM,
                    file_path=rel_path,
                    line=child.lineno,
                    end_line=child.end_lineno,
                    symbol=node.name,
                    message=(
                        f"Function '{node.name}' has a {branches}-branch if/elif chain; "
                        "consider a dispatch mapping or polymorphism (OCP)."
                    ),
                )
            )
            break

    return issues


def check_solid_principles(root: Path, py_files: list[Path]) -> list[Issue]:
    """Run AST-based SOLID heuristic checks across Python files."""
    issues: list[Issue] = []
    for file_path in py_files:
        try:
            source = file_path.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source)
        except SyntaxError as exc:
            logger.warning("Skipping SOLID checks on %s due to SyntaxError: %s", file_path, exc)
            continue

        rel = _relative_posix(file_path, root)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                issues.extend(_check_class_solid(node, rel))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                issues.extend(_check_function_solid(node, rel))

    return issues
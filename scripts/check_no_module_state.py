"""
Regression guard: prevent new module-level mutable state in app/ that
would break under `uvicorn --workers > 1`.

Phase 2 of the scaling plan moved per-process caches/registries to Redis
so the backend is safe for multi-worker. This script keeps it that way.

Checks:
  - Top-level `name = {}`, `name = set()`, `name = []` (empty collection literals
    or constructors) in any .py under app/, unless the line (or the one above)
    contains the comment `# worker-safe: <reason>`.

Exit codes:
  0 — clean
  1 — violations found (listed to stdout)
  2 — internal error

Run manually:
  python scripts/check_no_module_state.py
Run against only staged files:
  python scripts/check_no_module_state.py --staged
Add to CI or a git pre-commit hook to enforce on every commit.
"""
from __future__ import annotations

import argparse
import ast
import subprocess
import sys
from pathlib import Path

# Files that existed before Phase 2 with known-safe (or deferred) module state.
# New additions must justify themselves with the worker-safe: tag instead of
# being added here. This list is the Phase-2 baseline — shrink it over time.
ALLOWLIST: set[str] = {
    # live_coach real-time session registries — live WS connections are
    # inherently process-local and cannot be serialized to Redis. Tracked
    # in Phase 3 for a Redis-Streams-based redesign.
    "app/routes/live_coach_api.py",
    # LLM circuit breaker singleton — per-process state is correct here
    # (one breaker per process is the intended design).
    "app/services/circuit_breaker.py",
    # Celery config dict built once at import time, then never mutated.
    # Celery worker prefork model uses its own process pool independent
    # of uvicorn --workers, so even queues/buffers inside app/workers/
    # are fine per-process.
    "app/core/task_manager.py",
    "app/workers/celery_app.py",
}

# Directories where per-process mutable state is acceptable. Celery workers
# use prefork (os.fork) and don't share the uvicorn worker model, so the
# multi-worker concerns don't apply there.
ALLOWLIST_DIRS: tuple[str, ...] = (
    "app/workers/",
)

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"

# Match constructor names that produce mutable collections
_MUTABLE_CONSTRUCTORS = {"dict", "set", "list", "defaultdict", "OrderedDict", "Counter"}


def _is_mutable_collection_assign(node: ast.Assign | ast.AnnAssign) -> bool:
    val = node.value if isinstance(node, ast.Assign) else node.value
    if val is None:
        return False
    if isinstance(val, (ast.Dict, ast.Set, ast.List)):
        return True
    if isinstance(val, ast.Call) and isinstance(val.func, ast.Name):
        if val.func.id in _MUTABLE_CONSTRUCTORS:
            # dict(foo=1) literal is fine too — still mutable
            return True
    return False


def _has_exempt_tag(source_lines: list[str], lineno: int) -> bool:
    # Walk upward from the assignment through any trailing comment/blank
    # lines and check each for the worker-safe: tag. Stops at the first
    # non-comment, non-blank line. lineno is 1-indexed; source_lines is
    # 0-indexed, so source_lines[lineno-1] is the assignment line.
    idx = lineno - 1  # the assignment itself
    if 0 <= idx < len(source_lines) and "worker-safe:" in source_lines[idx]:
        return True
    # Walk up through the preceding comment block
    idx -= 1
    while 0 <= idx < len(source_lines):
        line = source_lines[idx].strip()
        if not line:
            idx -= 1
            continue
        if line.startswith("#"):
            if "worker-safe:" in line:
                return True
            idx -= 1
            continue
        # Hit a non-comment, non-blank line → end of comment block
        break
    return False


def check_file(path: Path) -> list[tuple[int, str]]:
    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    source_lines = source.splitlines()
    violations: list[tuple[int, str]] = []

    for node in tree.body:
        target_name = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            tgt = node.targets[0]
            if isinstance(tgt, ast.Name) and _is_mutable_collection_assign(node):
                target_name = tgt.id
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if _is_mutable_collection_assign(node):
                target_name = node.target.id

        if target_name is None:
            continue

        # Skip ALL_CAPS constants and __dunder__ exports — these are
        # module-level config/manifests that are initialised once and
        # treated as read-only. The worker-unsafe pattern we want to
        # catch is lowercase private caches/queues/registries.
        if target_name.isupper():
            continue
        if target_name.startswith("__") and target_name.endswith("__"):
            continue

        if _has_exempt_tag(source_lines, node.lineno):
            continue

        snippet = source_lines[node.lineno - 1].strip() if node.lineno - 1 < len(source_lines) else ""
        violations.append((node.lineno, f"{target_name} — {snippet}"))

    return violations


def _iter_python_files(root: Path, staged_only: bool) -> list[Path]:
    if staged_only:
        # Only files staged for commit
        try:
            out = subprocess.check_output(
                ["git", "diff", "--cached", "--name-only", "--diff-filter=AM"],
                cwd=root, text=True,
            )
        except (subprocess.CalledProcessError, FileNotFoundError):
            return []
        return [root / p for p in out.splitlines() if p.startswith("app/") and p.endswith(".py")]
    return [p for p in APP.rglob("*.py") if p.is_file()]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--staged", action="store_true", help="Only check staged files")
    args = parser.parse_args()

    files = _iter_python_files(ROOT, args.staged)
    if not files:
        return 0

    total_violations = 0
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        if rel in ALLOWLIST:
            continue
        if any(rel.startswith(d) for d in ALLOWLIST_DIRS):
            continue
        violations = check_file(path)
        for lineno, msg in violations:
            print(f"{rel}:{lineno}: module-level mutable state: {msg}")
            total_violations += 1

    if total_violations:
        print()
        print(f"Found {total_violations} module-level mutable collection(s) in app/.")
        print("Module-level dicts/sets/lists are per-process and fragment")
        print("across uvicorn workers + ECS tasks. Move to Redis via")
        print("app/services/cache_service.py, or — if truly worker-safe —")
        print("add a comment on or above the line:")
        print("    # worker-safe: <reason>")
        return 1

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"check_no_module_state: internal error: {e}", file=sys.stderr)
        sys.exit(2)

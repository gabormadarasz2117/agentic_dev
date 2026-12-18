"""Repository-side helpers: path safety, scope checks, git and pytest wrappers.

All paths handed to these helpers are relative to the repository root. They are
normalized and checked so that neither the runner nor the backend can touch files
outside the repository or inside the protected set (see docs/DECISIONS.md D-006).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

FORBIDDEN_PATHS = (".agent/", ".git/", "local_agent/", "tests/test_acceptance.py")
# Reviewer-owned tests the local agent's tools must not list, read or run (docs/DECISIONS.md D-027).
AGENT_HIDDEN_PATHS = ("tests/test_acceptance.py",)
GIT_TIMEOUT_S = 60
PYTEST_ARGS = ("-q", "-rfE", "-p", "no:cacheprovider")


class WorkspaceError(RuntimeError):
    """Raised for unsafe paths or failing repository commands."""


def normalize_rel(rel: str) -> str:
    """Return a canonical POSIX relative path, or raise WorkspaceError if it is unsafe."""
    if not isinstance(rel, str) or not rel:
        raise WorkspaceError("path must be a non-empty string")
    candidate = Path(rel)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise WorkspaceError(f"unsafe path: {rel!r}")
    normalized = candidate.as_posix()
    if normalized in ("", "."):
        raise WorkspaceError(f"unsafe path: {rel!r}")
    return normalized


def resolve_inside(root: Path, rel: str) -> Path:
    """Resolve rel under root and make sure the result stays inside root (symlinks included)."""
    normalized = normalize_rel(rel)
    root_resolved = Path(root).resolve()
    target = (root_resolved / normalized).resolve()
    try:
        target.relative_to(root_resolved)
    except ValueError as exc:
        raise WorkspaceError(f"path escapes repository: {rel!r}") from exc
    return target


def is_forbidden(rel: str) -> bool:
    """True when rel belongs to the protected set that the local agent may never change."""
    normalized = normalize_rel(rel)
    for pattern in FORBIDDEN_PATHS:
        if pattern.endswith("/"):
            if normalized.startswith(pattern) or normalized == pattern.rstrip("/"):
                return True
        elif normalized == pattern:
            return True
    return False


def is_hidden_from_agent(rel: str) -> bool:
    """True when the agent's tools must not list, read or run rel (D-027)."""
    return normalize_rel(rel) in AGENT_HIDDEN_PATHS


def scope_violations(changed_files: list[str], allowed_paths: list[str]) -> list[str]:
    """Return changed files that are protected or outside the allowed list."""
    allowed = {normalize_rel(path) for path in allowed_paths}
    violations = [
        path
        for path in changed_files
        if is_forbidden(path) or normalize_rel(path) not in allowed
    ]
    return sorted(violations)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=Path(root),
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WorkspaceError(f"git {' '.join(args)} failed: {exc}") from exc


def git_changed_files(root: Path) -> list[str]:
    """List modified, deleted and untracked files (relative paths), using porcelain -z output."""
    proc = _git(root, "status", "--porcelain", "--untracked-files=all", "-z")
    if proc.returncode != 0:
        raise WorkspaceError(f"git status failed: {proc.stderr.strip()}")
    parts = proc.stdout.split("\0")
    files: list[str] = []
    index = 0
    while index < len(parts):
        entry = parts[index]
        index += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        files.append(path)
        if "R" in code or "C" in code:  # rename/copy: the next field is the source path
            if index < len(parts) and parts[index]:
                files.append(parts[index])
                index += 1
    return sorted(set(files))


def list_repo_files(root: Path) -> list[str]:
    """List tracked and untracked (non-ignored) files, excluding .agent/ and .git/."""
    proc = _git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    if proc.returncode != 0:
        raise WorkspaceError(f"git ls-files failed: {proc.stderr.strip()}")
    files = [path for path in proc.stdout.split("\0") if path]
    return sorted(path for path in files if not path.startswith((".agent/", ".git/")))


def git_diff_check(root: Path) -> tuple[bool, str]:
    """Run `git diff HEAD --check`. Returns (ok, output)."""
    proc = _git(root, "diff", "HEAD", "--check")
    return proc.returncode == 0, (proc.stdout + proc.stderr)


def git_diff_text(root: Path, changed_files: list[str], max_chars: int = 20000) -> str:
    """Return the diff against HEAD, plus the content of untracked new files, truncated to max_chars."""
    root = Path(root)
    parts = [_git(root, "diff", "HEAD").stdout]
    for rel in changed_files:
        if _git(root, "cat-file", "-e", f"HEAD:{rel}").returncode != 0:
            try:
                target = resolve_inside(root, rel)  # never read outside the repository
            except WorkspaceError:
                parts.append(f"=== SKIPPED (outside repository): {rel} ===\n")
                continue
            if target.is_file():
                try:
                    content = target.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    content = "(unreadable)"
                parts.append(f"=== NEW FILE (untracked): {rel} ===\n{content}\n")
    text = "".join(parts)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...[diff truncated]\n"
    return text


def run_pytest(
    root: Path,
    targets: list[str] | None = None,
    timeout_s: float = 120.0,
    ignore: tuple[str, ...] = (),
) -> tuple[int, str]:
    """Run pytest in root with the current interpreter. Returns (exit_code, combined output)."""
    ignore_args = [f"--ignore={path}" for path in ignore]
    cmd = [sys.executable, "-m", "pytest", *PYTEST_ARGS, *ignore_args, *(targets or [])]
    try:
        proc = subprocess.run(
            cmd,
            cwd=Path(root),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, f"pytest timed out after {timeout_s} seconds"
    except OSError as exc:
        raise WorkspaceError(f"could not start pytest: {exc}") from exc
    return proc.returncode, proc.stdout + proc.stderr


def failed_tests(output: str) -> list[str]:
    """Extract node ids from pytest's short summary lines ("FAILED <node id> - message")."""
    failed: list[str] = []
    for line in output.splitlines():
        if line.startswith("FAILED "):
            failed.append(line[len("FAILED "):].split(" - ", 1)[0].strip())
    return failed


def tail(text: str, limit: int = 4000) -> str:
    """Return the last `limit` characters of text, marked when truncated."""
    if len(text) <= limit:
        return text
    return "...[truncated]\n" + text[-limit:]


# --- Workspace snapshot and restore (RUNNING resume, D-041) -------------------------------
# A snapshot is a git tree object of the working tree, written through a temporary index so the
# repository's real index is never touched. .agent/ is excluded: runtime files are not part of
# an attempt's work and must survive a workspace reset.

_SNAPSHOT_PATHSPEC = (".", ":(exclude).agent")


def snapshot_tree(root: Path) -> str:
    """Return the git tree id of the current working tree (excluding .agent/)."""
    proc = _git(root, "rev-parse", "--git-path", "agent-snapshot.index")
    if proc.returncode != 0:
        raise WorkspaceError(f"git rev-parse failed: {proc.stderr.strip()}")
    index_path = (Path(root) / proc.stdout.strip()).resolve()
    env = {**os.environ, "GIT_INDEX_FILE": str(index_path)}
    try:
        add = subprocess.run(
            ["git", "add", "-A", "--", *_SNAPSHOT_PATHSPEC],
            cwd=Path(root), env=env, capture_output=True, text=True, timeout=GIT_TIMEOUT_S, check=False,
        )
        if add.returncode != 0:
            raise WorkspaceError(f"snapshot git add failed: {add.stderr.strip()}")
        write = subprocess.run(
            ["git", "write-tree"],
            cwd=Path(root), env=env, capture_output=True, text=True, timeout=GIT_TIMEOUT_S, check=False,
        )
        if write.returncode != 0:
            raise WorkspaceError(f"snapshot git write-tree failed: {write.stderr.strip()}")
        return write.stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WorkspaceError(f"snapshot failed: {exc}") from exc
    finally:
        index_path.unlink(missing_ok=True)


def _tree_files(root: Path, tree: str) -> set[str]:
    proc = _git(root, "ls-tree", "-r", "--name-only", "-z", tree)
    if proc.returncode != 0:
        raise WorkspaceError(f"git ls-tree failed: {proc.stderr.strip()}")
    return {path for path in proc.stdout.split("\0") if path}


def restore_tree(root: Path, base_tree: str) -> list[str]:
    """Return the working tree (excluding .agent/) to base_tree.

    Files created after the snapshot are removed, modified and deleted files are restored.
    Returns every relative path that differed from the base (created, modified or deleted).
    Raises WorkspaceError if the result does not match the base.
    """
    root = Path(root)
    current = snapshot_tree(root)
    if current == base_tree:
        return []
    diff = _git(root, "diff", "--name-only", "-z", current, base_tree)
    if diff.returncode != 0:
        raise WorkspaceError(f"git diff failed: {diff.stderr.strip()}")
    changed = sorted(path for path in diff.stdout.split("\0") if path)
    removed = sorted(_tree_files(root, current) - _tree_files(root, base_tree))
    for rel in removed:
        target = resolve_inside(root, rel)
        if target.is_symlink() or target.is_file():
            target.unlink()
    checkout = _git(root, "checkout", base_tree, "--", *_SNAPSHOT_PATHSPEC)
    if checkout.returncode != 0:
        raise WorkspaceError(f"workspace reset failed: {checkout.stderr.strip()}")
    if snapshot_tree(root) != base_tree:
        raise WorkspaceError("workspace reset did not reach the attempt's base tree")
    return changed

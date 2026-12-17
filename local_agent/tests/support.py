"""Shared test helpers.

- make_task_repo: copies the project into a fresh git repository at the TASK-001 baseline.
- init_repo: initializes a git repository with one baseline commit.
- make_review: builds a valid review dict (the reviewer's output format).
- scripted_decision: a rule-based stand-in for Claude, used ONLY in automated tests.
  The real review decision is made by Claude (see docs/DECISIONS.md D-011).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from local_agent.protocol import SCHEMA_VERSION

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Must match the TASK-001 baseline in src/text_utils.py.
BASELINE_TEXT_UTILS = '''"""Text utilities for the agentic workflow PoC (TASK-001)."""


def normalize_whitespace(text: str) -> str:
    """Collapse whitespace runs into a single ASCII space and strip the ends.

    TODO: not implemented yet. See task.md for the acceptance criteria.
    """
    raise NotImplementedError("TODO: implement normalize_whitespace (TASK-001)")
'''

_RUNTIME_IGNORE = shutil.ignore_patterns(
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    "state.json",
    "events.jsonl",
    "claude_review.json",
    "local_report.json",
    "review_evidence.json",
    "logs",
)


def _git(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=path, check=True, capture_output=True, text=True
    )


def init_repo(path: Path) -> None:
    """Make path a git repository with a single baseline commit of all non-ignored files."""
    _git(path, "init", "-q")
    _git(path, "config", "user.email", "poc@example.invalid")
    _git(path, "config", "user.name", "poc-test")
    _git(path, "config", "commit.gpgsign", "false")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "baseline")


def make_task_repo(dest: Path) -> Path:
    """Create a fresh TASK-001 repository at dest, reset to the untouched baseline."""
    shutil.copytree(PROJECT_ROOT, dest, ignore=_RUNTIME_IGNORE)
    (dest / "src" / "text_utils.py").write_text(BASELINE_TEXT_UTILS, encoding="utf-8")
    generated = dest / "tests" / "test_text_utils.py"
    if generated.exists():
        generated.unlink()
    init_repo(dest)
    return dest


def make_review(
    run_id: str,
    task_id: str,
    iteration: int,
    decision: str,
    findings: list[dict[str, Any]] | None = None,
    review_id: str | None = None,
) -> dict[str, Any]:
    """Build a review dict in the schema the runner validates."""
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "task_id": task_id,
        "review_id": review_id or f"REVIEW-{task_id}-{iteration}",
        "iteration": iteration,
        "decision": decision,
        "findings": list(findings or []),
        "next_instruction": "Address the findings and keep the acceptance tests unchanged.",
    }


def _finding(severity: str, file: str, finding: str, action: str) -> dict[str, str]:
    return {"severity": severity, "file": file, "finding": finding, "required_action": action}


def scripted_decision(evidence: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """Rule-based reviewer used only in automated tests. Returns (decision, findings)."""
    findings: list[dict[str, Any]] = []
    for path in evidence["scope_violations"]:
        findings.append(_finding("critical", path, "File changed outside the allowed scope.", "Revert changes to this file."))
    if not evidence["diff_check"]["ok"]:
        findings.append(_finding("minor", "src/text_utils.py", "git diff --check reports whitespace errors.", "Fix the whitespace errors."))
    acceptance = evidence["acceptance_tests"]
    for node in acceptance["failed"]:
        findings.append(
            _finding("major", "tests/test_acceptance.py", f"Acceptance test fails: {node}",
                     "Make normalize_whitespace satisfy this acceptance case without editing the test.")
        )
    if acceptance["exit_code"] != 0 and not acceptance["failed"]:
        findings.append(_finding("major", "tests/test_acceptance.py", "Acceptance run failed without a parsed test id.", "Run the acceptance tests and fix the reported error."))
    for node in evidence["full_test_suite"]["failed"]:
        if node not in acceptance["failed"]:
            findings.append(_finding("major", node.split("::", 1)[0], f"Test fails: {node}", "Fix the failing test or the implementation."))
    if not findings:
        return "APPROVED", []
    return "CHANGES_REQUESTED", findings

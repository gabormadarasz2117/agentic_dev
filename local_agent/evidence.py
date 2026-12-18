"""Independent evidence collection for the reviewer (Claude).

The reviewer runs this to inspect the real repository state instead of trusting the
local agent's report: changed files, scope violations, whitespace check, acceptance
and full test results, and the diff. Writes nothing except the optional --out file.

Usage:
    python -m local_agent.evidence --repo . --task-file .agent/current_task.json [--out .agent/review_evidence.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from local_agent.protocol import read_json
from local_agent.workspace import (
    WorkspaceError,
    failed_tests,
    git_changed_files,
    git_diff_check,
    git_diff_text,
    scope_violations,
    tail,
)
from local_agent.sandbox import SANDBOX_MODES, run_sandboxed_pytest
from local_agent.testcounts import claimed_passed_counts, parse_pytest_counts

ACCEPTANCE_TARGETS = ["tests/test_acceptance.py"]


def collect_evidence(repo: Path, task: dict[str, Any], sandbox: str = "docker") -> dict[str, Any]:
    """Gather all review evidence for the current repository state."""
    repo = Path(repo).resolve()
    changed = git_changed_files(repo)
    violations = scope_violations(changed, task["allowed_paths"])
    diff_ok, diff_output = git_diff_check(repo)
    acc_code, acc_output = run_sandboxed_pytest(repo, mode=sandbox, targets=ACCEPTANCE_TARGETS)
    full_code, full_output = run_sandboxed_pytest(repo, mode=sandbox)
    measured = parse_pytest_counts(full_output)
    summary = ""
    report_path = repo / ".agent" / "local_report.json"
    if report_path.exists():
        try:
            summary = str(read_json(report_path).get("summary", ""))
        except (OSError, ValueError):
            summary = ""
    mismatch = sorted({claim for claim in claimed_passed_counts(summary)
                       if measured is None or claim != measured["passed"]})
    return {
        "schema_version": 1,
        "run_id": task["run_id"],
        "task_id": task["task_id"],
        "changed_files": changed,
        "scope_violations": violations,
        "diff_check": {"ok": diff_ok, "output": tail(diff_output, 2000)},
        "acceptance_tests": {
            "exit_code": acc_code,
            "failed": failed_tests(acc_output),
            "output": tail(acc_output),
        },
        "full_test_suite": {
            "exit_code": full_code,
            "failed": failed_tests(full_output),
            "output": tail(full_output),
        },
        "diff": git_diff_text(repo, changed),
        "measured_tests": measured,
        "report_claim_mismatch": mismatch,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect review evidence for the reviewer")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--task-file", default=".agent/current_task.json")
    parser.add_argument("--out", default=None, help="write the JSON here instead of stdout")
    parser.add_argument("--sandbox", choices=SANDBOX_MODES, default="docker")
    args = parser.parse_args(argv)
    try:
        task = read_json(Path(args.repo) / args.task_file)
        evidence = collect_evidence(Path(args.repo), task, sandbox=args.sandbox)
    except (OSError, ValueError, WorkspaceError) as exc:
        print(f"evidence error: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(evidence, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

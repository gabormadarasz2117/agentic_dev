"""Pre-registered reviewer (see experiments/PROTOCOL.md). Writes .agent/claude_review.json.

Usage: python3 experiments/review.py <clone> <run_label>
Rule: APPROVED iff every acceptance test and every own test passes; otherwise CHANGES_REQUESTED
with one major finding per failing test.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

PYTEST = ["python3", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf", "--tb=no"]


def run_pytest(clone: Path, extra: list[str]) -> tuple[list[str], int, int]:
    proc = subprocess.run(PYTEST + extra, cwd=clone, capture_output=True, text=True, timeout=900)
    failed = [line.split(" ", 1)[1].strip() for line in proc.stdout.splitlines() if line.startswith("FAILED ")]
    passed = 0
    for line in proc.stdout.splitlines():
        m = re.search(r"(\d+) passed", line)
        if m:
            passed = int(m.group(1))
    total = passed + len(failed)
    return failed, passed, total


def main() -> None:
    clone = Path(sys.argv[1]).resolve()
    label = sys.argv[2]
    state = json.loads((clone / ".agent" / "state.json").read_text(encoding="utf-8"))
    task = json.loads((clone / ".agent" / "current_task.json").read_text(encoding="utf-8"))
    assert state["status"] == "WAITING_FOR_REVIEW", state["status"]

    acc_failed, acc_pass, acc_total = run_pytest(clone, ["tests/test_acceptance.py"])
    own_failed, own_pass, own_total = run_pytest(clone, ["--ignore=tests/test_acceptance.py"])

    findings = []
    for name in acc_failed:
        findings.append({"severity": "major", "file": "tests/test_acceptance.py",
                         "finding": f"Acceptance test fails: {name}",
                         "required_action": "Make this acceptance test pass without changing the test."})
    for name in own_failed:
        findings.append({"severity": "major", "file": name.split("::")[0],
                         "finding": f"Own test fails: {name}",
                         "required_action": "Make the full suite pass; fix the implementation or the test's expectation per the spec."})
    decision = "APPROVED" if not findings else "CHANGES_REQUESTED"
    review = {
        "schema_version": 1,
        "run_id": task["run_id"],
        "task_id": task["task_id"],
        "review_id": f"exp-{task['task_id'].lower()}-{label}-i{state['iteration']}",
        "iteration": state["iteration"],
        "decision": decision,
        "findings": findings,
        "next_instruction": "No further changes. Task accepted." if decision == "APPROVED"
        else "Fix the failing acceptance and own tests listed above; keep the rest of the implementation.",
    }
    (clone / ".agent" / "claude_review.json").write_text(json.dumps(review, indent=2), encoding="utf-8")
    print(json.dumps({"decision": decision, "acceptance": [acc_pass, acc_total],
                      "own": [own_pass, own_total], "findings": len(findings)}))


if __name__ == "__main__":
    main()

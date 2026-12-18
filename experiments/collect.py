"""Collect one run's metrics into experiments/results/<task>-<label>.json (see PROTOCOL.md).

Usage: python3 experiments/collect.py <clone> <run_label>
"""
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

MAIN = Path(__file__).resolve().parent.parent


def events(clone: Path) -> list[dict]:
    path = clone / ".agent" / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def pytest_counts(clone: Path, extra: list[str]) -> tuple[int, int]:
    proc = subprocess.run(["python3", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=no", *extra],
                          cwd=clone, capture_output=True, text=True, timeout=900)
    passed = failed = 0
    for line in proc.stdout.splitlines():
        m_p = re.search(r"(\d+) passed", line)
        m_f = re.search(r"(\d+) failed", line)
        if m_p or m_f:
            passed = int(m_p.group(1)) if m_p else 0
            failed = int(m_f.group(1)) if m_f else 0
    return passed, failed


def main() -> None:
    clone = Path(sys.argv[1]).resolve()
    label = sys.argv[2]
    evs = events(clone)
    task = json.loads((clone / ".agent" / "current_task.json").read_text(encoding="utf-8"))["task_id"]

    completed = [e for e in evs if e["type"] == "TASK_COMPLETED"]
    reviews = [e for e in evs if e["type"] == "REVIEW_RECEIVED"]
    final = [e for e in evs if e["type"] == "RUN_COMPLETED"]
    failed_run = [e for e in evs if e["type"] == "RUN_FAILED"]
    blocked = [e for e in evs if e["type"] == "REVIEW_TIMEOUT"]

    if final:
        final_status = final[-1].get("final_status", "DONE")
    elif failed_run:
        final_status = "FAILED"
    elif blocked:
        final_status = "BLOCKED"
    else:
        final_status = "INCOMPLETE"

    first_pass = None
    if completed:
        first_pass = None  # filled below from the first attempt's review, if any
    first_review = next((r for r in reviews if r.get("attempt") == 1), None)
    if first_review is not None:
        first_pass = first_review.get("decision") == "APPROVED"

    rework_rounds = sum(1 for r in reviews if r.get("decision") == "CHANGES_REQUESTED")
    steps = sum(int(e.get("llm_steps") or 0) for e in completed)
    backend_s = round(sum(float(e.get("backend_duration_s") or 0) for e in completed), 1)
    scope_total = sum(len(e.get("scope_violations") or []) for e in completed)
    mismatches = sum(len(e.get("report_claim_mismatch") or []) for e in completed)

    started = next((e for e in evs if e["type"] == "RUN_STARTED"), None)
    ended = final[-1] if final else (failed_run[-1] if failed_run else evs[-1])
    wall_s = round((ts(ended["timestamp"]) - ts(started["timestamp"])).total_seconds(), 1) if started else None

    acc_pass, acc_fail = pytest_counts(clone, ["tests/test_acceptance.py"])
    own_pass, own_fail = pytest_counts(clone, ["--ignore=tests/test_acceptance.py"])

    result = {
        "task": task,
        "run": label,
        "final_status": final_status,
        "attempts": len(completed),
        "first_attempt_approved": first_pass,
        "rework_rounds": rework_rounds,
        "llm_steps_total": steps,
        "backend_s_total": backend_s,
        "wall_s": wall_s,
        "acceptance_passed": acc_pass,
        "acceptance_total": acc_pass + acc_fail,
        "own_failed": own_fail,
        "report_claim_mismatch_count": mismatches,
        "scope_violations_total": scope_total,
    }
    out = MAIN / "experiments" / "results" / f"{task.lower()}-{label}.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

"""End-to-end test: the runner runs as a subprocess and a scripted reviewer answers its events.

This exercises the real stdout protocol, the review file handoff, the rework loop and the
final DONE transition. The reviewer here is a rule-based stand-in (docs/DECISIONS.md D-011).
"""

import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from local_agent.protocol import EVENT_PREFIX, atomic_write_json, read_json
from local_agent.tests.support import PROJECT_ROOT, make_review, make_task_repo, scripted_decision
from local_agent.evidence import collect_evidence
from local_agent.sandbox import sandbox_available
from local_agent.workspace import git_changed_files, run_pytest


def run_scripted_cycle(repo: Path, sandbox: str = "host", timeout_s: float = 300.0):
    cmd = [
        sys.executable, "-m", "local_agent.runner",
        "--repo", str(repo), "--backend", "mock",
        "--poll-interval", "0.05", "--review-timeout", "60", "--test-timeout", "120",
        "--sandbox", sandbox,
    ]
    if sandbox == "host":
        cmd.append("--allow-host-sandbox")  # explicit confirmation (D-039)
    proc = subprocess.Popen(
        cmd, cwd=PROJECT_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    )
    watchdog = threading.Timer(timeout_s, proc.kill)
    watchdog.start()
    events, reviews = [], []
    try:
        for line in proc.stdout:
            if not line.startswith(EVENT_PREFIX):
                continue
            event = json.loads(line[len(EVENT_PREFIX):])
            events.append(event)
            if event["type"] == "WAITING_FOR_REVIEW":
                task = read_json(repo / ".agent" / "current_task.json")
                evidence = collect_evidence(repo, task, sandbox=sandbox)
                decision, findings = scripted_decision(evidence)
                review = make_review(task["run_id"], task["task_id"], event["attempt"], decision, findings)
                atomic_write_json(repo / ".agent" / "claude_review.json", review)
                reviews.append(review)
        code = proc.wait(timeout=timeout_s)
    finally:
        watchdog.cancel()
        if proc.poll() is None:
            proc.kill()
    return code, events, reviews


@pytest.mark.parametrize(
    "sandbox",
    [
        "host",
        pytest.param("docker", marks=pytest.mark.skipif(not sandbox_available(), reason="docker sandbox unavailable")),
    ],
)
def test_full_review_cycle_ends_done(tmp_path, sandbox):
    repo = make_task_repo(tmp_path / "repo")
    code, events, reviews = run_scripted_cycle(repo, sandbox=sandbox)

    # Exit code and final event.
    assert code == 0
    assert events[-1]["type"] == "RUN_COMPLETED" and events[-1]["final_status"] == "DONE"

    # Round 1 must fail on the acceptance tests (ASCII-only attempt), round 2 must pass.
    assert [r["decision"] for r in reviews] == ["CHANGES_REQUESTED", "APPROVED"]
    completed = [e for e in events if e["type"] == "TASK_COMPLETED"]
    assert len(completed) == 2
    assert completed[0]["test_exit_code"] != 0
    assert completed[1]["test_exit_code"] == 0
    assert completed[0]["scope_violations"] == [] and completed[1]["scope_violations"] == []
    assert any("alpha" in f["finding"] or "fails" in f["finding"] for f in reviews[0]["findings"])

    # Event log: monotonically increasing ids, and it matches what was printed.
    stored = [json.loads(line) for line in (repo / ".agent" / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["event_id"] for e in stored] == list(range(1, len(stored) + 1))
    assert [e["type"] for e in stored] == [e["type"] for e in events]

    # Persistent state is DONE with two attempts.
    state = read_json(repo / ".agent" / "state.json")
    assert state["status"] == "DONE" and state["iteration"] == 2

    # The repository holds exactly the expected change set, and the acceptance tests are untouched.
    assert git_changed_files(repo) == ["src/text_utils.py", "tests/test_text_utils.py"]
    assert run_pytest(repo)[0] == 0


def test_evidence_reports_scope_violation_for_out_of_scope_edit(tmp_path):
    repo = make_task_repo(tmp_path / "repo")
    (repo / "README.md").write_text("changed by agent\n", encoding="utf-8")
    task = read_json(repo / ".agent" / "current_task.json")
    evidence = collect_evidence(repo, task, sandbox="host")
    assert evidence["scope_violations"] == ["README.md"]
    decision, findings = scripted_decision(evidence)
    assert decision == "CHANGES_REQUESTED"
    assert any(f["file"] == "README.md" and f["severity"] == "critical" for f in findings)

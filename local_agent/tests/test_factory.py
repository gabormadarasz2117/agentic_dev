import io
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from local_agent.factory_mcp import (
    TOOLS,
    WAIT_MAX_S,
    Factory,
    FactoryError,
    Server,
    clamp_wait,
    validate_cursor,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / ".agent").mkdir(parents=True)
    (repo / "src").mkdir()
    (repo / "src" / "a.py").write_text("A = 1\n", encoding="utf-8")
    return repo


def write_state(repo: Path, **overrides) -> None:
    state = {
        "schema_version": 1, "run_id": "run-1", "current_task_id": "TASK-001",
        "status": "RUNNING", "iteration": 1, "last_event_id": 0,
        "processed_review_ids": [], "feedback": None, "updated_at": "2026-01-01T00:00:00Z",
    }
    state.update(overrides)
    (repo / ".agent" / "state.json").write_text(json.dumps(state), encoding="utf-8")


def append_event(repo: Path, event_id: int, event_type: str = "TEST") -> None:
    with (repo / ".agent" / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"schema_version": 1, "event_id": event_id, "type": event_type}) + "\n")


def factory_for(repo: Path) -> Factory:
    return Factory(repo, poll_interval_s=0.05, sandbox="host")


def test_status_without_state_reports_no_run(tmp_path):
    assert factory_for(make_repo(tmp_path)).status()["state"] is None


def test_status_reports_pending_review(tmp_path):
    repo = make_repo(tmp_path)
    write_state(repo, status="WAITING_FOR_REVIEW", last_event_id=4, processed_review_ids=["REVIEW-1"])
    status = factory_for(repo).status()
    assert status["pending_review"] is True
    assert status["last_event_id"] == 4
    assert status["processed_review_ids"] == ["REVIEW-1"]


def test_status_is_not_pending_while_running(tmp_path):
    repo = make_repo(tmp_path)
    write_state(repo, status="RUNNING")
    assert factory_for(repo).status()["pending_review"] is False


def test_status_rejects_invalid_state_file(tmp_path):
    repo = make_repo(tmp_path)
    (repo / ".agent" / "state.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(FactoryError, match="invalid"):
        factory_for(repo).status()


def test_next_events_returns_only_newer_events_and_advances_cursor(tmp_path):
    repo = make_repo(tmp_path)
    for event_id in (1, 2, 3):
        append_event(repo, event_id)
    result = factory_for(repo).next_events(1, 0)
    assert [e["event_id"] for e in result["events"]] == [2, 3]
    assert result["cursor"] == 3
    assert result["timed_out"] is False


def test_next_events_times_out_without_new_events(tmp_path):
    repo = make_repo(tmp_path)
    append_event(repo, 1)
    result = factory_for(repo).next_events(1, 0.2)
    assert result["events"] == [] and result["timed_out"] is True
    assert result["waited_s"] >= 0.2
    assert result["cursor"] == 1


def test_next_events_returns_early_when_an_event_arrives(tmp_path):
    repo = make_repo(tmp_path)

    def writer():
        time.sleep(0.3)
        append_event(repo, 1, "WAITING_FOR_REVIEW")

    threading.Thread(target=writer, daemon=True).start()
    result = factory_for(repo).next_events(0, 5)
    assert [e["type"] for e in result["events"]] == ["WAITING_FOR_REVIEW"]
    assert result["waited_s"] < 3


def test_next_events_skips_and_counts_invalid_lines(tmp_path):
    repo = make_repo(tmp_path)
    (repo / ".agent" / "events.jsonl").write_text(
        '{broken\n{"no_id": 1}\n' + json.dumps({"event_id": 1, "type": "OK"}) + "\n",
        encoding="utf-8",
    )
    result = factory_for(repo).next_events(0, 0)
    assert [e["type"] for e in result["events"]] == ["OK"]
    assert result["skipped_lines"] == 2


def test_cursor_and_wait_validation():
    assert validate_cursor(0) == 0
    for bad in (-1, True, "3", None):
        with pytest.raises(FactoryError):
            validate_cursor(bad)
    assert clamp_wait(10_000) == WAIT_MAX_S == 220.0
    assert clamp_wait(-5) == 0.0
    with pytest.raises(FactoryError):
        clamp_wait("5")


def test_read_file_inside_repo_with_truncation(tmp_path):
    repo = make_repo(tmp_path)
    result = factory_for(repo).read_file("src/a.py")
    assert result["content"] == "A = 1\n" and result["truncated"] is False
    short = factory_for(repo).read_file("src/a.py", max_chars=3)
    assert short["content"] == "A =" and short["truncated"] is True


@pytest.mark.parametrize("path", ["../outside.txt", "/etc/passwd", ".git/config", ".git"])
def test_read_file_refuses_escapes_and_git(tmp_path, path):
    repo = make_repo(tmp_path)
    (repo / ".git").mkdir()
    (repo / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    with pytest.raises(FactoryError):
        factory_for(repo).read_file(path)


def test_read_file_missing_is_an_error(tmp_path):
    with pytest.raises(FactoryError, match="not a file"):
        factory_for(make_repo(tmp_path)).read_file("src/missing.py")


def _run_lines(repo: Path, lines: list[dict]) -> list[dict]:
    stdin = io.StringIO("".join(json.dumps(m) + "\n" for m in lines))
    out = io.StringIO()
    Server(factory_for(repo), out).serve(stdin)
    return [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]


def test_protocol_lists_tools_and_answers_status(tmp_path):
    repo = make_repo(tmp_path)
    write_state(repo, status="WAITING_FOR_REVIEW", last_event_id=2)
    responses = _run_lines(repo, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "factory_status", "arguments": {}}},
    ])
    by_id = {r["id"]: r for r in responses}
    assert by_id[1]["result"]["protocolVersion"] == "2024-11-05"
    assert {t["name"] for t in by_id[2]["result"]["tools"]} == {t["name"] for t in TOOLS} == {
        "factory_status", "next_events", "read_file", "get_evidence", "submit_review"}
    status = json.loads(by_id[3]["result"]["content"][0]["text"])
    assert status["pending_review"] is True and by_id[3]["result"]["isError"] is False


def test_unknown_method_and_unknown_tool_are_reported(tmp_path):
    repo = make_repo(tmp_path)
    responses = _run_lines(repo, [
        {"jsonrpc": "2.0", "id": 5, "method": "nope"},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "rm_rf", "arguments": {}}},
    ])
    by_id = {r["id"]: r for r in responses}
    assert by_id[5]["error"]["code"] == -32601
    assert by_id[6]["result"]["isError"] is True


def test_stdio_roundtrip_with_real_process(tmp_path):
    repo = make_repo(tmp_path)
    lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "next_events", "arguments": {"cursor": 0, "wait_s": 0}}},
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "local_agent.factory_mcp", "--repo", str(repo)],
        input="".join(json.dumps(m) + "\n" for m in lines),
        capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=60, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    by_id = {r["id"]: r for r in responses}
    result = json.loads(by_id[2]["result"]["content"][0]["text"])
    assert result["timed_out"] is True and result["events"] == []


# --- M2: evidence and review submission -------------------------------------

from local_agent.tests.support import make_task_repo  # noqa: E402

GOOD_IMPL = '"""Text utilities."""\n\n\ndef normalize_whitespace(text: str) -> str:\n    return " ".join(text.split())\n'


def make_attempt_repo(tmp_path: Path, impl: str | None = None, iteration: int = 1) -> Path:
    repo = make_task_repo(tmp_path / "task-repo")
    if impl is not None:
        (repo / "src" / "text_utils.py").write_text(impl, encoding="utf-8")
    write_state(repo, run_id="poc-20261214-001", current_task_id="TASK-001",
                status="WAITING_FOR_REVIEW", iteration=iteration, last_event_id=4)
    return repo


def make_review_obj(decision: str, iteration: int = 1, review_id: str = "REVIEW-TASK-001-1", findings=None) -> dict:
    return {
        "schema_version": 1, "run_id": "poc-20261214-001", "task_id": "TASK-001",
        "review_id": review_id, "iteration": iteration, "decision": decision,
        "findings": list(findings or []),
        "next_instruction": "Address the findings; keep the acceptance tests unchanged.",
    }


def finding() -> dict:
    return {"severity": "major", "file": "src/text_utils.py",
            "finding": "Spec section 3 requires Unicode whitespace to be normalized.",
            "required_action": "Use str.isspace() semantics."}


def test_evidence_requires_an_attempt_waiting_for_review(tmp_path):
    repo = make_task_repo(tmp_path / "task-repo")
    write_state(repo, run_id="poc-20261214-001", current_task_id="TASK-001", status="RUNNING")
    with pytest.raises(FactoryError, match="no attempt is waiting"):
        factory_for(repo).evidence("TASK-001")


def test_evidence_rejects_another_task_id(tmp_path):
    repo = make_attempt_repo(tmp_path)
    with pytest.raises(FactoryError, match="does not match"):
        factory_for(repo).evidence("TASK-999")


def test_red_evidence_blocks_approval_but_allows_changes_requested(tmp_path):
    repo = make_attempt_repo(tmp_path)  # the TODO stub: acceptance tests fail
    factory = factory_for(repo)
    summary = factory.evidence("TASK-001")
    assert summary["gate_green"] is False
    assert "acceptance tests fail" in summary["gate_failures"]
    refused = factory.submit_review(make_review_obj("APPROVED"))
    assert refused["accepted"] is False and "gate is red" in refused["reason"]
    assert not (repo / ".agent" / "claude_review.json").exists()
    accepted = factory.submit_review(make_review_obj("CHANGES_REQUESTED", findings=[finding()]))
    assert accepted["accepted"] is True
    written = json.loads((repo / ".agent" / "claude_review.json").read_text(encoding="utf-8"))
    assert written["decision"] == "CHANGES_REQUESTED"


def test_green_evidence_allows_approval(tmp_path):
    repo = make_attempt_repo(tmp_path, impl=GOOD_IMPL)
    factory = factory_for(repo)
    summary = factory.evidence("TASK-001")
    assert summary["gate_green"] is True and summary["gate_failures"] == []
    assert factory.submit_review(make_review_obj("APPROVED"))["accepted"] is True


def test_submit_without_evidence_is_refused(tmp_path):
    repo = make_attempt_repo(tmp_path, impl=GOOD_IMPL)
    result = factory_for(repo).submit_review(make_review_obj("APPROVED"))
    assert result["accepted"] is False and "get_evidence" in result["reason"]


def test_submit_rejects_wrong_iteration(tmp_path):
    repo = make_attempt_repo(tmp_path, impl=GOOD_IMPL)
    factory = factory_for(repo)
    factory.evidence("TASK-001")
    result = factory.submit_review(make_review_obj("APPROVED", iteration=2))
    assert result["accepted"] is False and "does not match" in result["reason"]


def test_submit_rejects_an_already_processed_review_id(tmp_path):
    repo = make_attempt_repo(tmp_path, impl=GOOD_IMPL)
    factory = factory_for(repo)
    factory.evidence("TASK-001")
    write_state(repo, run_id="poc-20261214-001", current_task_id="TASK-001", status="WAITING_FOR_REVIEW",
                iteration=1, processed_review_ids=["REVIEW-TASK-001-1"])
    result = factory.submit_review(make_review_obj("APPROVED", review_id="REVIEW-TASK-001-1"))
    assert result["accepted"] is False and "already processed" in result["reason"]


def test_submit_rejects_schema_violations(tmp_path):
    repo = make_attempt_repo(tmp_path, impl=GOOD_IMPL)
    factory = factory_for(repo)
    factory.evidence("TASK-001")
    no_findings = factory.submit_review(make_review_obj("CHANGES_REQUESTED"))
    assert no_findings["accepted"] is False and no_findings["reason"].startswith("schema")
    not_an_object = factory.submit_review("APPROVED")
    assert not_an_object["accepted"] is False


def test_evidence_reports_measured_counts_and_a_wrong_claim(tmp_path):
    repo = make_attempt_repo(tmp_path, impl=GOOD_IMPL)
    (repo / ".agent").mkdir(exist_ok=True)
    (repo / ".agent" / "local_report.json").write_text(
        json.dumps({"summary": "Done; the full suite is green (999 passed)."}), encoding="utf-8")
    summary = factory_for(repo).evidence("TASK-001")
    assert isinstance(summary["measured_tests"]["passed"], int)
    assert summary["measured_tests"]["failed"] == 0
    assert summary["report_claim_mismatch"] == [999]


def test_approved_review_records_the_evidence_digest(tmp_path):
    repo = make_attempt_repo(tmp_path, impl=GOOD_IMPL)
    factory = factory_for(repo)
    factory.evidence("TASK-001")
    digest = next(m["digest"] for m in factory._marks() if m["iteration"] == 1)
    assert factory.submit_review(make_review_obj("APPROVED"))["accepted"] is True
    written = json.loads((repo / ".agent" / "claude_review.json").read_text(encoding="utf-8"))
    assert written["evidence_digest"] == digest
    assert written["decision"] == "APPROVED"

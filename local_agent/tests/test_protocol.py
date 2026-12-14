import json

import pytest

from local_agent.protocol import (
    STATUS_RUNNING,
    EventLog,
    ProtocolError,
    atomic_write_json,
    load_state,
    new_state,
    save_state,
    validate_review,
    validate_transition,
)
from local_agent.tests.support import make_review


@pytest.mark.parametrize(
    "old, new",
    [
        ("READY", "RUNNING"),
        ("RUNNING", "WAITING_FOR_REVIEW"),
        ("WAITING_FOR_REVIEW", "REWORK_REQUESTED"),
        ("REWORK_REQUESTED", "RUNNING"),
        ("WAITING_FOR_REVIEW", "APPROVED"),
        ("APPROVED", "DONE"),
        ("WAITING_FOR_REVIEW", "BLOCKED"),
    ],
)
def test_allowed_transitions(old, new):
    validate_transition(old, new)


@pytest.mark.parametrize(
    "old, new",
    [
        ("READY", "DONE"),  # DONE only via APPROVED
        ("RUNNING", "DONE"),
        ("WAITING_FOR_REVIEW", "DONE"),  # DONE only via APPROVED
        ("DONE", "RUNNING"),
        ("BLOCKED", "RUNNING"),
        ("FAILED", "READY"),
        ("READY", "UNKNOWN"),
    ],
)
def test_forbidden_transitions(old, new):
    with pytest.raises(ProtocolError):
        validate_transition(old, new)


def test_validate_review_accepts_changes_requested():
    review = make_review("r", "T", 1, "CHANGES_REQUESTED", [
        {"severity": "major", "file": "a.py", "finding": "x", "required_action": "y"}
    ])
    assert validate_review(review) is review


def test_validate_review_accepts_approved_without_findings():
    validate_review(make_review("r", "T", 2, "APPROVED"))


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda r: r.pop("review_id"), "missing keys"),
        (lambda r: r.update(schema_version=99), "schema_version"),
        (lambda r: r.update(iteration=True), "iteration"),
        (lambda r: r.update(iteration=0), "iteration"),
        (lambda r: r.update(decision="MAYBE"), "decision"),
        (lambda r: r.update(decision="CHANGES_REQUESTED", findings=[]), "at least one finding"),
        (lambda r: r.update(decision="APPROVED", findings=[
            {"severity": "major", "file": "a", "finding": "f", "required_action": "a"}]), "critical or major"),
        (lambda r: r.update(findings=[{"severity": "huge", "file": "a", "finding": "f", "required_action": "a"}]), "severity"),
        (lambda r: r.update(findings=[{"severity": "minor", "file": "", "finding": "f", "required_action": "a"}]), "file"),
        (lambda r: r.update(run_id=""), "run_id"),
        (lambda r: r.update(findings="nope"), "findings"),
    ],
)
def test_validate_review_rejects_invalid(mutate, message):
    review = make_review("r", "T", 1, "APPROVED")
    mutate(review)
    with pytest.raises(ProtocolError, match=message):
        validate_review(review)


def test_event_log_assigns_increasing_ids(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    first = log.append("A", run_id="r", task_id="T")
    second = log.append("B", run_id="r", task_id="T", extra=1)
    assert (first["event_id"], second["event_id"]) == (1, 2)
    events = log.read()
    assert [e["type"] for e in events] == ["A", "B"]
    assert events[1]["extra"] == 1


def test_event_log_detects_corrupt_line(tmp_path):
    path = tmp_path / "events.jsonl"
    path.write_text('{"event_id": 1}\n{broken\n', encoding="utf-8")
    with pytest.raises(ProtocolError, match="line 2"):
        EventLog(path).read()


def test_atomic_write_leaves_no_temp_files(tmp_path):
    target = tmp_path / "data.json"
    atomic_write_json(target, {"a": 1})
    atomic_write_json(target, {"a": 2})
    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 2}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["data.json"]


def test_state_roundtrip_and_validation(tmp_path):
    path = tmp_path / "state.json"
    assert load_state(path) is None
    state = new_state("run-1", "TASK-001")
    state["status"] = STATUS_RUNNING
    save_state(path, state)
    loaded = load_state(path)
    assert loaded["status"] == STATUS_RUNNING
    assert loaded["iteration"] == 1
    assert loaded["updated_at"].endswith("Z")


def test_state_rejects_unknown_status(tmp_path):
    path = tmp_path / "state.json"
    state = new_state("run-1", "TASK-001")
    state["status"] = "WHATEVER"
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(ProtocolError, match="unknown state status"):
        load_state(path)

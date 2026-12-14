"""Protocol primitives shared by the runner, the evidence tool and the tests.

Contents: workflow state machine, append-only event log, review schema
validation and atomic JSON file I/O.

Ownership rules (see docs/DECISIONS.md, D-003 and D-007):
- The runner writes .agent/state.json and .agent/events.jsonl.
- The reviewer (Claude) writes .agent/claude_review.json only.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
EVENT_PREFIX = "@@AGENT_EVENT "

STATUS_READY = "READY"
STATUS_RUNNING = "RUNNING"
STATUS_WAITING = "WAITING_FOR_REVIEW"
STATUS_REWORK = "REWORK_REQUESTED"
STATUS_APPROVED = "APPROVED"
STATUS_BLOCKED = "BLOCKED"
STATUS_FAILED = "FAILED"
STATUS_DONE = "DONE"

STATES = frozenset(
    {
        STATUS_READY,
        STATUS_RUNNING,
        STATUS_WAITING,
        STATUS_REWORK,
        STATUS_APPROVED,
        STATUS_BLOCKED,
        STATUS_FAILED,
        STATUS_DONE,
    }
)
TERMINAL_STATES = frozenset({STATUS_DONE, STATUS_BLOCKED, STATUS_FAILED})

TRANSITIONS: dict[str, frozenset[str]] = {
    STATUS_READY: frozenset({STATUS_RUNNING, STATUS_FAILED}),
    STATUS_RUNNING: frozenset({STATUS_WAITING, STATUS_BLOCKED, STATUS_FAILED}),
    STATUS_WAITING: frozenset(
        {STATUS_REWORK, STATUS_APPROVED, STATUS_BLOCKED, STATUS_FAILED}
    ),
    STATUS_REWORK: frozenset({STATUS_RUNNING, STATUS_FAILED}),
    STATUS_APPROVED: frozenset({STATUS_DONE}),
    STATUS_DONE: frozenset(),
    STATUS_BLOCKED: frozenset(),
    STATUS_FAILED: frozenset(),
}

REVIEW_DECISIONS = frozenset({"APPROVED", "CHANGES_REQUESTED", "BLOCKED"})
FINDING_SEVERITIES = frozenset({"critical", "major", "minor"})
REQUIRED_REVIEW_KEYS = (
    "schema_version",
    "run_id",
    "task_id",
    "review_id",
    "iteration",
    "decision",
    "findings",
    "next_instruction",
)
REQUIRED_STATE_KEYS = (
    "run_id",
    "current_task_id",
    "status",
    "iteration",
    "processed_review_ids",
)


class ProtocolError(ValueError):
    """Raised when a protocol file or a state transition is invalid."""


def utc_now() -> str:
    """Return the current UTC time as an ISO-8601 string with a Z suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_transition(old: str, new: str) -> None:
    """Raise ProtocolError unless old -> new is an allowed state transition."""
    if old not in STATES or new not in STATES:
        raise ProtocolError(f"unknown state in transition {old!r} -> {new!r}")
    if new not in TRANSITIONS[old]:
        raise ProtocolError(f"invalid state transition {old} -> {new}")


def atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON through a temporary file and os.replace, so readers never see a partial file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_name)
        raise


def read_json(path: Path) -> Any:
    """Read and parse a UTF-8 JSON file."""
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def new_state(run_id: str, task_id: str) -> dict[str, Any]:
    """Create the initial runner state for a new run."""
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "current_task_id": task_id,
        "status": STATUS_READY,
        "iteration": 1,
        "last_event_id": 0,
        "processed_review_ids": [],
        "feedback": None,
        "updated_at": utc_now(),
    }


def load_state(path: Path) -> dict[str, Any] | None:
    """Load and validate state.json. Returns None when the file does not exist."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = read_json(path)
    except ValueError as exc:
        raise ProtocolError(f"state file is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ProtocolError("state file must contain a JSON object")
    missing = [key for key in REQUIRED_STATE_KEYS if key not in data]
    if missing:
        raise ProtocolError(f"state file is missing keys: {missing}")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ProtocolError(f"unsupported state schema_version: {data.get('schema_version')!r}")
    if data["status"] not in STATES:
        raise ProtocolError(f"unknown state status: {data['status']!r}")
    if not isinstance(data["iteration"], int) or data["iteration"] < 1:
        raise ProtocolError("state iteration must be a positive integer")
    return data


def save_state(path: Path, state: dict[str, Any]) -> None:
    """Persist state atomically, stamping updated_at."""
    state["updated_at"] = utc_now()
    atomic_write_json(path, state)


class EventLog:
    """Append-only JSON Lines event log with monotonically increasing event_id values."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def read(self) -> list[dict[str, Any]]:
        """Return all events. Raises ProtocolError on a corrupt line."""
        if not self.path.exists():
            return []
        events: list[dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for lineno, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ProtocolError(f"corrupt event log line {lineno}: {exc}") from exc
        return events

    def append(
        self,
        event_type: str,
        *,
        run_id: str,
        task_id: str | None,
        actor: str = "local_agent",
        **fields: Any,
    ) -> dict[str, Any]:
        """Append one event and return the stored record (including its event_id)."""
        next_id = max((event["event_id"] for event in self.read()), default=0) + 1
        record: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "event_id": next_id,
            "run_id": run_id,
            "task_id": task_id,
            "timestamp": utc_now(),
            "actor": actor,
            "type": event_type,
            **fields,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return record


def format_stdout_event(record: dict[str, Any]) -> str:
    """Render an event as one stdout line for external readers."""
    return EVENT_PREFIX + json.dumps(record, ensure_ascii=False)


def _validate_finding(finding: Any, index: int) -> None:
    if not isinstance(finding, dict):
        raise ProtocolError(f"finding #{index} must be a JSON object")
    if finding.get("severity") not in FINDING_SEVERITIES:
        raise ProtocolError(f"finding #{index} has an invalid severity")
    for key in ("file", "finding", "required_action"):
        value = finding.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ProtocolError(f"finding #{index} field '{key}' must be a non-empty string")


def validate_review(review: Any) -> dict[str, Any]:
    """Validate a review object against the schema. Returns it unchanged when valid."""
    if not isinstance(review, dict):
        raise ProtocolError("review must be a JSON object")
    missing = [key for key in REQUIRED_REVIEW_KEYS if key not in review]
    if missing:
        raise ProtocolError(f"review is missing keys: {missing}")
    if review["schema_version"] != SCHEMA_VERSION:
        raise ProtocolError(f"unsupported review schema_version: {review['schema_version']!r}")
    for key in ("run_id", "task_id", "review_id", "next_instruction"):
        value = review[key]
        if not isinstance(value, str) or not value.strip():
            raise ProtocolError(f"review field '{key}' must be a non-empty string")
    iteration = review["iteration"]
    if not isinstance(iteration, int) or isinstance(iteration, bool) or iteration < 1:
        raise ProtocolError("review field 'iteration' must be a positive integer")
    decision = review["decision"]
    if decision not in REVIEW_DECISIONS:
        raise ProtocolError(f"unknown review decision: {decision!r}")
    findings = review["findings"]
    if not isinstance(findings, list):
        raise ProtocolError("review field 'findings' must be a list")
    for index, finding in enumerate(findings):
        _validate_finding(finding, index)
    if decision == "CHANGES_REQUESTED" and not findings:
        raise ProtocolError("CHANGES_REQUESTED needs at least one finding")
    blocking = [f for f in findings if f["severity"] in {"critical", "major"}]
    if decision == "APPROVED" and blocking:
        raise ProtocolError("APPROVED cannot carry critical or major findings")
    return review

#!/usr/bin/env python3
"""Factory MCP server, M1 (docs/FACTORY_MCP_DESIGN.md, D-035).

Stdio MCP server used by the reviewer (Claude Desktop). M1 tools:
- factory_status: current run and task state from the repository's .agent files.
- next_events: cursor-based blocking wait for new events (at most 220 s per call).
- read_file: read-only access inside the configured repository (.git is refused).

Threading: the main thread reads stdin and answers protocol-level requests. Tool calls run
in a thread pool, so a long wait does not block other calls. Writes to stdout are
serialized by a lock. Diagnostics go to stderr and .agent/logs/factory.log.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

from local_agent.evidence import collect_evidence
from local_agent.protocol import STATUS_WAITING, ProtocolError, atomic_write_json, load_state, read_json, validate_review
from local_agent.workspace import WorkspaceError, normalize_rel, resolve_inside

SERVER_INFO = {"name": "factory", "version": "0.1.0"}
DEFAULT_PROTOCOL = "2024-11-05"
WAIT_MAX_S = 220.0
POLL_INTERVAL_S = 0.5
READ_MAX_CHARS = 20000
POOL_WORKERS = 4
STATE_PATH = ".agent/state.json"
EVENTS_PATH = ".agent/events.jsonl"
LOG_PATH = ".agent/logs/factory.log"
EVIDENCE_PATH = ".agent/review_evidence.json"
EVIDENCE_MARKS_PATH = ".agent/factory/evidence_marks.json"
REVIEW_PATH = ".agent/claude_review.json"
TASK_PATH = ".agent/current_task.json"


class FactoryError(RuntimeError):
    """A user-facing error; returned to the client as a tool error, never raised further."""


def validate_cursor(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise FactoryError("cursor must be an integer >= 0")
    return value


def clamp_wait(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FactoryError("wait_s must be a number")
    return min(max(float(value), 0.0), WAIT_MAX_S)


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Factory:
    """Read-only operations on one repository. All state lives on disk."""

    def __init__(self, repo: Path, poll_interval_s: float = POLL_INTERVAL_S, sandbox: str = "docker") -> None:
        self.repo = Path(repo).resolve()
        if not self.repo.is_dir():
            raise FactoryError(f"repository not found: {repo}")
        self.poll_interval_s = poll_interval_s
        self.sandbox = sandbox  # where the review evidence tests run (D-032)
        self._lock = threading.Lock()  # serializes evidence and review writes

    def log(self, message: str) -> None:
        line = f"{utc_stamp()} {message}"
        print(line, file=sys.stderr, flush=True)
        path = self.repo / LOG_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def status(self) -> dict[str, Any]:
        try:
            state = load_state(self.repo / STATE_PATH)
        except ProtocolError as exc:
            raise FactoryError(f"state file is invalid: {exc}") from exc
        if state is None:
            return {"state": None, "note": "no run has started in this repository"}
        return {
            "run_id": state["run_id"],
            "task_id": state["current_task_id"],
            "status": state["status"],
            "iteration": state["iteration"],
            "last_event_id": state.get("last_event_id", 0),
            "pending_review": state["status"] == STATUS_WAITING,
            "processed_review_ids": list(state.get("processed_review_ids", [])),
        }

    def _read_events(self, cursor: int) -> tuple[list[dict[str, Any]], int]:
        path = self.repo / EVENTS_PATH
        if not path.exists():
            return [], 0
        events: list[dict[str, Any]] = []
        skipped = 0
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                skipped += 1
                continue
            if not isinstance(event, dict) or not isinstance(event.get("event_id"), int):
                skipped += 1
                continue
            if event["event_id"] > cursor:
                events.append(event)
        return events, skipped

    def next_events(self, cursor: Any, wait_s: Any) -> dict[str, Any]:
        cursor = validate_cursor(cursor)
        wait = clamp_wait(wait_s)
        started = time.monotonic()
        while True:
            events, skipped = self._read_events(cursor)
            waited = time.monotonic() - started
            if events or waited >= wait:
                return {
                    "events": events,
                    "cursor": max([cursor] + [e["event_id"] for e in events]),
                    "timed_out": not events,
                    "waited_s": round(waited, 2),
                    "skipped_lines": skipped,
                }
            time.sleep(max(0.0, min(self.poll_interval_s, wait - waited)))

    def read_file(self, path: str, max_chars: int = READ_MAX_CHARS) -> dict[str, Any]:
        try:
            rel = normalize_rel(path)
            if rel == ".git" or rel.startswith(".git/"):
                raise FactoryError("reading .git is not allowed")
            target = resolve_inside(self.repo, rel)
        except WorkspaceError as exc:
            raise FactoryError(str(exc)) from exc
        if not target.is_file():
            raise FactoryError(f"not a file: {rel}")
        limit = max(1, min(int(max_chars), READ_MAX_CHARS))
        text = target.read_text(encoding="utf-8", errors="replace")
        return {"path": rel, "content": text[:limit], "truncated": len(text) > limit, "size_chars": len(text)}

    def _state(self) -> dict[str, Any]:
        try:
            state = load_state(self.repo / STATE_PATH)
        except ProtocolError as exc:
            raise FactoryError(f"state file is invalid: {exc}") from exc
        if state is None:
            raise FactoryError("no run has started in this repository")
        return state

    def _task(self) -> dict[str, Any]:
        try:
            task = read_json(self.repo / TASK_PATH)
        except (OSError, ValueError) as exc:
            raise FactoryError(f"task file is unreadable: {exc}") from exc
        if not isinstance(task, dict) or "allowed_paths" not in task:
            raise FactoryError("task file is invalid")
        return task

    def _marks(self) -> list[dict[str, Any]]:
        path = self.repo / EVIDENCE_MARKS_PATH
        if not path.exists():
            return []
        try:
            marks = read_json(path)
        except (OSError, ValueError) as exc:
            raise FactoryError(f"evidence record is unreadable: {exc}") from exc
        return marks if isinstance(marks, list) else []

    def evidence(self, task_id: Any) -> dict[str, Any]:
        if not isinstance(task_id, str) or not task_id:
            raise FactoryError("task_id must be a non-empty string")
        with self._lock:
            state = self._state()
            if state["status"] != STATUS_WAITING:
                raise FactoryError(f"no attempt is waiting for review (status {state['status']})")
            if task_id != state["current_task_id"]:
                raise FactoryError("task_id does not match the current task")
            try:
                evidence = collect_evidence(self.repo, self._task(), sandbox=self.sandbox)
            except (WorkspaceError, OSError) as exc:
                raise FactoryError(f"evidence failed: {exc}") from exc
            gate = gate_summary(evidence)
            digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode("utf-8")).hexdigest()
            atomic_write_json(self.repo / EVIDENCE_PATH, evidence)
            marks = [m for m in self._marks()
                     if not (m.get("iteration") == state["iteration"] and m.get("run_id") == state["run_id"])]
            marks.append({
                "run_id": state["run_id"], "task_id": task_id, "iteration": state["iteration"],
                "gate_green": gate["green"], "gate_failures": gate["failures"],
                "digest": digest, "computed_at": utc_stamp(),
            })
            atomic_write_json(self.repo / EVIDENCE_MARKS_PATH, marks)
            self.log(f"evidence {task_id} iteration {state['iteration']} gate_green={gate['green']}")
            return {
                "task_id": task_id,
                "iteration": state["iteration"],
                "gate_green": gate["green"],
                "gate_failures": gate["failures"],
                "changed_files": evidence["changed_files"],
                "scope_violations": evidence["scope_violations"],
                "diff_check_ok": evidence["diff_check"]["ok"],
                "acceptance": {"exit_code": evidence["acceptance_tests"]["exit_code"],
                               "failed": evidence["acceptance_tests"]["failed"]},
                "full_test_suite": {"exit_code": evidence["full_test_suite"]["exit_code"],
                                    "failed": evidence["full_test_suite"]["failed"]},
                "diff": evidence["diff"],
                "measured_tests": evidence["measured_tests"],
                "report_claim_mismatch": evidence["report_claim_mismatch"],
                "evidence_file": EVIDENCE_PATH,
            }

    def submit_review(self, review: Any) -> dict[str, Any]:
        with self._lock:
            state = self._state()
            reason = self._review_problem(state, review)
            if reason is not None:
                self.log(f"review rejected: {reason}")
                return {"accepted": False, "reason": reason}
            mark = next((m for m in self._marks()
                         if m.get("iteration") == state["iteration"] and m.get("run_id") == state["run_id"]), None)
            record = dict(review, evidence_digest=mark["digest"] if mark else None)
            atomic_write_json(self.repo / REVIEW_PATH, record)
            self.log(f"review accepted: {review['review_id']} {review['decision']} iteration {review['iteration']} evidence {record['evidence_digest']}")
            return {"accepted": True, "review_id": review["review_id"], "decision": review["decision"],
                    "reason": "written; the runner processes it on its next poll"}

    def _review_problem(self, state: dict[str, Any], review: Any) -> str | None:
        if not isinstance(review, dict):
            return "review must be a JSON object"
        try:
            validate_review(review)
        except ProtocolError as exc:
            return f"schema: {exc}"
        if state["status"] != STATUS_WAITING:
            return f"status is {state['status']}, not WAITING_FOR_REVIEW"
        if review["run_id"] != state["run_id"] or review["task_id"] != state["current_task_id"]:
            return "run_id or task_id does not match the current run"
        if review["iteration"] != state["iteration"]:
            return f"iteration {review['iteration']} does not match the current attempt {state['iteration']}"
        if review["review_id"] in state.get("processed_review_ids", []):
            return f"review_id {review['review_id']} was already processed"
        mark = next((m for m in self._marks()
                     if m.get("iteration") == state["iteration"] and m.get("run_id") == state["run_id"]), None)
        if mark is None:
            return "no evidence for this attempt; call get_evidence first"
        if review["decision"] == "APPROVED" and not mark.get("gate_green"):
            return "APPROVED is refused: the evidence gate is red (" + "; ".join(mark.get("gate_failures", [])) + ")"
        return None


def gate_summary(evidence: dict[str, Any]) -> dict[str, Any]:
    """The objective APPROVED gate (D-035): acceptance and full suite green, scope clean, diff check clean."""
    failures: list[str] = []
    if evidence["scope_violations"]:
        failures.append(f"scope violations: {evidence['scope_violations']}")
    if not evidence["diff_check"]["ok"]:
        failures.append("git diff --check reports errors")
    acceptance = evidence["acceptance_tests"]
    if acceptance["exit_code"] != 0 or acceptance["failed"]:
        failures.append("acceptance tests fail")
    full = evidence["full_test_suite"]
    if full["exit_code"] != 0 or full["failed"]:
        failures.append("full test suite fails")
    return {"green": not failures, "failures": failures}


TOOLS: list[dict[str, Any]] = [
    {
        "name": "factory_status",
        "description": "Current run and task state: status, iteration, last event id and whether a review is pending.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "next_events",
        "description": "Waits up to wait_s seconds (max 220) for events with event_id greater than cursor. Returns early when events arrive.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cursor": {"type": "integer", "minimum": 0},
                "wait_s": {"type": "number", "minimum": 0, "maximum": WAIT_MAX_S},
            },
            "required": ["cursor", "wait_s"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_file",
        "description": "Reads a text file inside the repository (read-only). .git is refused.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "max_chars": {"type": "integer", "minimum": 1, "maximum": READ_MAX_CHARS},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_evidence",
        "description": "Runs the review evidence for the attempt waiting for review: acceptance and full tests in the docker sandbox, diff and scope. Required before submit_review.",
        "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"], "additionalProperties": False},
    },
    {
        "name": "submit_review",
        "description": "Submits the decision for the attempt waiting for review. Validated: schema, state, iteration, evidence and the APPROVED gate. Returns accepted true or false with the reason.",
        "inputSchema": {"type": "object", "properties": {"review": {"type": "object"}}, "required": ["review"], "additionalProperties": False},
    },
]


def call_tool(factory: Factory, name: Any, args: dict[str, Any]) -> dict[str, Any]:
    if name == "factory_status":
        return factory.status()
    if name == "next_events":
        return factory.next_events(args.get("cursor"), args.get("wait_s"))
    if name == "read_file":
        path = args.get("path")
        if not isinstance(path, str):
            raise FactoryError("path must be a string")
        max_chars = args.get("max_chars", READ_MAX_CHARS)
        if isinstance(max_chars, bool) or not isinstance(max_chars, int):
            raise FactoryError("max_chars must be an integer")
        return factory.read_file(path, max_chars)
    if name == "get_evidence":
        return factory.evidence(args.get("task_id"))
    if name == "submit_review":
        return factory.submit_review(args.get("review"))
    raise FactoryError(f"unknown tool: {name}")


class Server:
    """JSON-RPC over stdio: protocol requests inline, tool calls in a thread pool."""

    def __init__(self, factory: Factory, out: TextIO, workers: int = POOL_WORKERS) -> None:
        self.factory = factory
        self.out = out
        self._write_lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=workers)

    def send(self, message: dict[str, Any]) -> None:
        text = json.dumps(message, ensure_ascii=False)
        with self._write_lock:
            self.out.write(text + "\n")
            self.out.flush()

    def send_result(self, msg_id: Any, result: dict[str, Any]) -> None:
        self.send({"jsonrpc": "2.0", "id": msg_id, "result": result})

    def send_error(self, msg_id: Any, code: int, message: str) -> None:
        self.send({"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}})

    def serve(self, stdin: TextIO) -> None:
        self.factory.log("factory server started")
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                self.factory.log("ignored non-JSON input line")
                continue
            if not isinstance(message, dict) or "id" not in message:
                continue  # notifications, e.g. notifications/initialized, get no reply
            self.handle(message)
        self._pool.shutdown(wait=True)  # pending tool calls finish before the server exits
        self.factory.log("factory server stopped")

    def handle(self, message: dict[str, Any]) -> None:
        msg_id = message["id"]
        method = message.get("method")
        if method == "tools/call":
            self._pool.submit(self._run_tool, msg_id, message.get("params") or {})
        elif method == "initialize":
            requested = (message.get("params") or {}).get("protocolVersion", DEFAULT_PROTOCOL)
            self.send_result(msg_id, {
                "protocolVersion": requested,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            })
        elif method == "tools/list":
            self.send_result(msg_id, {"tools": TOOLS})
        elif method == "ping":
            self.send_result(msg_id, {})
        else:
            self.send_error(msg_id, -32601, f"method not found: {method}")

    def _run_tool(self, msg_id: Any, params: dict[str, Any]) -> None:
        name = params.get("name")
        args = params.get("arguments") or {}
        started = time.monotonic()
        if not isinstance(args, dict):
            args = {}
        try:
            data = call_tool(self.factory, name, args)
            self.send_result(msg_id, {
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                "isError": False,
            })
            outcome = "ok"
        except FactoryError as exc:
            self.send_result(msg_id, {"content": [{"type": "text", "text": f"error: {exc}"}], "isError": True})
            outcome = f"error: {exc}"
        except Exception as exc:  # unexpected failures are reported, the server keeps serving
            self.send_result(msg_id, {"content": [{"type": "text", "text": f"internal error: {exc!r}"}], "isError": True})
            outcome = f"internal error: {exc!r}"
        self.factory.log(f"tool {name} {outcome} {round(time.monotonic() - started, 2)}s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Factory MCP server (M1)")
    parser.add_argument("--repo", required=True, help="repository whose .agent files the server reads")
    args = parser.parse_args(argv)
    try:
        factory = Factory(Path(args.repo))
    except FactoryError as exc:
        print(f"factory error: {exc}", file=sys.stderr)
        return 2
    Server(factory, sys.stdout).serve(sys.stdin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

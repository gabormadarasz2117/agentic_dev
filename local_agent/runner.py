"""Local agent runner.

Drives one task through implement -> test -> wait-for-review -> (rework)* cycles.
The runner never approves work itself: it acts only on a valid review file written
by the reviewer, and it writes only the state and event files (docs/DECISIONS.md D-003).

Stdout protocol: every event is printed as one line `@@AGENT_EVENT {json}` so that an
external reader (e.g. Desktop Commander read_process_output) can follow milestones
without parsing free text. Human-readable logs go to .agent/logs/runner.log.

Usage (from the project root):
    python -m local_agent.runner --repo . --backend mock
"""

from __future__ import annotations

import argparse
import re
import hashlib
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TextIO

from local_agent.backend import (
    BackendError,
    LocalAgentBackend,
    MockBackend,
    OpenAICompatibleBackend,
)
from local_agent.protocol import (
    STATUS_APPROVED,
    STATUS_BLOCKED,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_READY,
    STATUS_REWORK,
    STATUS_RUNNING,
    STATUS_WAITING,
    TERMINAL_STATES,
    EventLog,
    ProtocolError,
    atomic_write_json,
    format_stdout_event,
    load_state,
    new_state,
    read_json,
    save_state,
    utc_now,
    validate_review,
    validate_transition,
)
from local_agent.workspace import (
    WorkspaceError,
    git_changed_files,
    restore_tree,
    snapshot_tree,
    is_forbidden,
    normalize_rel,
    resolve_inside,
    scope_violations,
    tail,
)
from local_agent.sandbox import SANDBOX_MODES, run_sandboxed_pytest

TEST_COMMAND = "python -m pytest -q"
REQUIRED_TASK_KEYS = ("run_id", "task_id", "title", "task_file", "allowed_paths")


class RunnerError(RuntimeError):
    """Raised for configuration or startup problems that stop the runner."""


class RuntimeTamperError(RunnerError):
    """Raised when the local agent modified a runtime file it must never touch (D-015)."""


@dataclass
class RunnerConfig:
    """Runtime limits. Defaults follow the PoC plan (docs/DECISIONS.md D-010)."""

    repo_root: Path
    review_timeout_s: float = 600.0
    poll_interval_s: float = 1.0
    test_timeout_s: float = 120.0
    max_rework_iterations: int = 3
    sandbox: str = "docker"  # where gate and attempt test runs execute (D-032)


# --- measured test outcome (D-042) -----------------------------------------------------------
# The model's summary is free text and has repeatedly miscounted tests. The runner therefore
# parses pytest's own summary line and records it next to the model's claim.

_PYTEST_TIMING_LINE = re.compile(r"\bin \d+(?:\.\d+)?s\b|\bno tests ran\b")
_PYTEST_OUTCOME = re.compile(r"(\d+) (passed|failed|errors?|skipped)\b")
_CLAIMED_PASSED = re.compile(r"(\d+)\s+(?:tests?\s+)?passed\b", re.IGNORECASE)


def parse_pytest_counts(output: str) -> dict[str, Any] | None:
    """Return the counts from pytest's final summary line, or None if no summary line is present."""
    lines = [line for line in output.splitlines() if _PYTEST_TIMING_LINE.search(line)]
    if not lines:
        return None
    line = lines[-1].strip()
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    for number, kind in _PYTEST_OUTCOME.findall(line):
        key = "errors" if kind.startswith("error") else kind
        counts[key] = int(number)
    return {**counts, "line": line}


def claimed_passed_counts(summary: str) -> list[int]:
    """Numbers the model's free-text summary claims were 'passed'."""
    return [int(number) for number in _CLAIMED_PASSED.findall(summary)]



class Runner:
    """Executes one task run. A run can be resumed after an interruption (docs/DECISIONS.md D-012)."""

    def __init__(
        self,
        config: RunnerConfig,
        backend: LocalAgentBackend,
        out: TextIO | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.backend = backend
        self.root = Path(config.repo_root).resolve()
        self.agent_dir = self.root / ".agent"
        self.state_path = self.agent_dir / "state.json"
        self.task_path = self.agent_dir / "current_task.json"
        self.review_path = self.agent_dir / "claude_review.json"
        self.report_path = self.agent_dir / "local_report.json"
        self.log_path = self.agent_dir / "logs" / "runner.log"
        self.events = EventLog(self.agent_dir / "events.jsonl")
        self.out: TextIO = out if out is not None else sys.stdout
        self.clock = clock
        self.sleep = sleep
        self.task: dict[str, Any] = {}
        self.state: dict[str, Any] = {}
        self._last_invalid_review: str | None = None

    # --- public entry point -------------------------------------------------

    def run(self) -> str:
        """Run until a terminal state is reached. Returns the final status string."""
        self.task = self._load_task()
        self._init_state()
        if self.state["status"] in TERMINAL_STATES:
            self._log(f"run already terminal: {self.state['status']}")
            return self.state["status"]
        try:
            self._prepare_attempt()
            while True:
                review = self._wait_for_review()
                if review is None:
                    self._emit("REVIEW_TIMEOUT", attempt=self.state["iteration"], timeout_s=self.config.review_timeout_s)
                    self._set_status(STATUS_BLOCKED)
                    self._emit("RUN_COMPLETED", final_status=STATUS_BLOCKED, reason="review timeout")
                    return STATUS_BLOCKED
                if not self._handle_review(review):
                    return self.state["status"]
        except RuntimeTamperError as exc:
            self._log(f"runtime tamper: {exc}")
            self._set_status(STATUS_BLOCKED)
            self._emit("RUN_COMPLETED", final_status=STATUS_BLOCKED, reason=str(exc))
            return STATUS_BLOCKED
        except (RunnerError, ProtocolError, BackendError, WorkspaceError, OSError) as exc:
            self._fail(str(exc))
            return STATUS_FAILED

    # --- startup ------------------------------------------------------------

    def _load_task(self) -> dict[str, Any]:
        if not self.task_path.exists():
            raise RunnerError(f"missing task file: {self.task_path}")
        try:
            task = read_json(self.task_path)
        except (OSError, ValueError) as exc:
            raise RunnerError(f"task file is not valid JSON: {exc}") from exc
        if not isinstance(task, dict):
            raise RunnerError("task file must contain a JSON object")
        missing = [key for key in REQUIRED_TASK_KEYS if key not in task]
        if missing:
            raise RunnerError(f"task file is missing keys: {missing}")
        allowed = task["allowed_paths"]
        if not isinstance(allowed, list) or not allowed:
            raise RunnerError("allowed_paths must be a non-empty list")
        normalized: list[str] = []
        for path in allowed:
            try:
                rel = normalize_rel(path)
                resolve_inside(self.root, rel)
            except (WorkspaceError, TypeError) as exc:
                raise RunnerError(f"invalid allowed path {path!r}: {exc}") from exc
            if is_forbidden(rel):
                raise RunnerError(f"allowed path is protected: {rel}")
            normalized.append(rel)
        task["allowed_paths"] = normalized
        if not isinstance(task["task_file"], str):
            raise RunnerError("task_file must be a string")
        try:
            task_file = resolve_inside(self.root, task["task_file"])
        except WorkspaceError as exc:
            raise RunnerError(str(exc)) from exc
        if not task_file.is_file():
            raise RunnerError(f"task_file does not exist: {task['task_file']}")
        return task

    def _init_state(self) -> None:
        try:
            existing = load_state(self.state_path)
        except ProtocolError as exc:
            raise RunnerError(f"cannot load state: {exc}") from exc
        if existing is None:
            self.state = new_state(self.task["run_id"], self.task["task_id"])
            self._save()
            return
        if existing["run_id"] != self.task["run_id"] or existing["current_task_id"] != self.task["task_id"]:
            raise RunnerError(
                "existing state belongs to another run or task; archive or delete .agent/state.json to start a new run"
            )
        self.state = existing

    def _runtime_digests(self) -> dict[str, str | None]:
        """SHA-256 of the files only the runner or reviewer may write (git-ignored, so git cannot see them)."""
        digests: dict[str, str | None] = {}
        for path in (self.state_path, self.events.path, self.review_path):
            digests[path.name] = (
                hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
            )
        return digests

    def _check_clean_tree(self) -> None:
        changed = git_changed_files(self.root)
        if changed:
            raise RunnerError(f"working tree is not clean at run start: {changed}")

    # --- attempts -------------------------------------------------------------

    def _prepare_attempt(self) -> None:
        """Bring the run to WAITING_FOR_REVIEW, honouring the persisted status (resume support)."""
        status = self.state["status"]
        attempt = self.state["iteration"]
        if status == STATUS_READY:
            self._check_clean_tree()
            self._emit("RUN_STARTED", attempt=attempt, backend=self.backend.name)
            self.state["attempt_base_tree"] = snapshot_tree(self.root)
            self._set_status(STATUS_RUNNING)
            self._emit("TASK_STARTED", attempt=attempt, title=self.task["title"])
            self._attempt()
        elif status == STATUS_RUNNING:
            base = self.state.get("attempt_base_tree")
            removed = restore_tree(self.root, base) if base else None
            self._emit(
                "TASK_STARTED", attempt=attempt, title=self.task["title"], resumed=True,
                workspace_reset=removed, workspace_reset_note=None if base else "no base tree in state",
            )
            self._attempt()
        elif status == STATUS_REWORK:
            self.state["attempt_base_tree"] = snapshot_tree(self.root)
            self._set_status(STATUS_RUNNING)
            self._emit("REWORK_STARTED", attempt=attempt, resumed=True)
            self._attempt()
        elif status == STATUS_WAITING:
            self._emit("WAITING_FOR_REVIEW", attempt=attempt, resumed=True)
        else:
            raise RunnerError(f"unexpected status at resume: {status}")

    def _attempt(self) -> None:
        """Run the backend once, then gather test and scope results and hand over to the reviewer."""
        attempt = self.state["iteration"]
        feedback = self.state.get("feedback")
        before = self._runtime_digests()
        started = self.clock()
        report = self.backend.run_task(self.root, self.task, feedback)
        backend_duration_s = round(self.clock() - started, 3)
        llm_steps = report.get("steps")
        after = self._runtime_digests()
        tampered = sorted(name for name in before if before[name] != after[name])
        if tampered:
            self._emit("RUNTIME_TAMPER", attempt=attempt, files=tampered)
            raise RuntimeTamperError(f"runtime files modified during attempt {attempt}: {tampered}")
        changed = git_changed_files(self.root)
        violations = scope_violations(changed, self.task["allowed_paths"])
        exit_code, output = run_sandboxed_pytest(
            self.root, mode=self.config.sandbox, timeout_s=self.config.test_timeout_s
        )
        summary = str(report.get("summary", "")).strip() or "(no summary)"
        measured = parse_pytest_counts(output)
        mismatch = sorted({
            claim for claim in claimed_passed_counts(summary)
            if measured is None or claim != measured["passed"]
        })
        local_report = {
            "schema_version": 1,
            "run_id": self.task["run_id"],
            "task_id": self.task["task_id"],
            "attempt": attempt,
            "summary": summary,
            "backend": self.backend.name,
            "llm_steps": llm_steps,
            "backend_duration_s": backend_duration_s,
            "changed_files": changed,
            "scope_violations": violations,
            "test_command": TEST_COMMAND,
            "test_exit_code": exit_code,
            "measured_tests": measured,
            "report_claim_mismatch": mismatch,
            "test_output_tail": tail(output),
            "timestamp": utc_now(),
        }
        atomic_write_json(self.report_path, local_report)
        self._emit(
            "TASK_COMPLETED",
            attempt=attempt,
            summary=summary,
            llm_steps=llm_steps,
            backend_duration_s=backend_duration_s,
            changed_files=changed,
            scope_violations=violations,
            test_command=TEST_COMMAND,
            test_exit_code=exit_code,
            measured_tests=measured,
            report_claim_mismatch=mismatch,
            report_file=".agent/local_report.json",
        )
        self._set_status(STATUS_WAITING)
        self._emit("WAITING_FOR_REVIEW", attempt=attempt)

    # --- review handling ------------------------------------------------------

    def _wait_for_review(self) -> dict[str, Any] | None:
        """Poll for a valid review of the current attempt. Returns None on timeout."""
        deadline = self.clock() + self.config.review_timeout_s
        while True:
            review = self._poll_review()
            if review is not None:
                return review
            if self.clock() >= deadline:
                return None
            self.sleep(self.config.poll_interval_s)

    def _poll_review(self) -> dict[str, Any] | None:
        if not self.review_path.exists():
            return None
        try:
            review = validate_review(read_json(self.review_path))
        except (OSError, ValueError) as exc:
            self._report_invalid_review(f"review file rejected: {exc}")
            return None
        if review["run_id"] != self.state["run_id"] or review["task_id"] != self.state["current_task_id"]:
            self._report_invalid_review("review belongs to another run or task")
            return None
        if review["review_id"] in self.state["processed_review_ids"]:
            if review["iteration"] == self.state["iteration"]:
                self._report_invalid_review(f"review_id {review['review_id']} was already used; use a new review_id")
            return None  # stale review of an earlier attempt: ignored silently
        if review["iteration"] != self.state["iteration"]:
            self._report_invalid_review(
                f"review iteration {review['iteration']} does not match current attempt {self.state['iteration']}"
            )
            return None
        self._last_invalid_review = None
        return review

    def _report_invalid_review(self, message: str) -> None:
        """Emit REVIEW_REJECTED once per distinct problem; the review is not marked as processed."""
        if message == self._last_invalid_review:
            return
        self._last_invalid_review = message
        self._emit("REVIEW_REJECTED", attempt=self.state["iteration"], reason=message)

    def _handle_review(self, review: dict[str, Any]) -> bool:
        """Act on an accepted review. Returns True when a rework attempt was started, False on a terminal state."""
        self.state["processed_review_ids"].append(review["review_id"])
        self._emit(
            "REVIEW_RECEIVED",
            review_id=review["review_id"],
            decision=review["decision"],
            attempt=review["iteration"],
            finding_count=len(review["findings"]),
        )
        decision = review["decision"]
        if decision == "APPROVED":
            self.state["feedback"] = None
            self._set_status(STATUS_APPROVED)
            self._set_status(STATUS_DONE)
            self._emit("RUN_COMPLETED", final_status=STATUS_DONE, reason="approved by reviewer")
            return False
        if decision == "BLOCKED":
            self._set_status(STATUS_BLOCKED)
            self._emit("RUN_COMPLETED", final_status=STATUS_BLOCKED, reason="blocked by reviewer")
            return False
        rework_rounds_done = self.state["iteration"] - 1
        if rework_rounds_done >= self.config.max_rework_iterations:
            self._set_status(STATUS_BLOCKED)
            self._emit(
                "RUN_COMPLETED",
                final_status=STATUS_BLOCKED,
                reason=f"max_rework_iterations ({self.config.max_rework_iterations}) reached",
            )
            return False
        self.state["iteration"] += 1
        self.state["feedback"] = review
        self._set_status(STATUS_REWORK)
        self._set_status(STATUS_RUNNING)
        self._emit("REWORK_STARTED", attempt=self.state["iteration"])
        self._attempt()
        return True

    # --- state and events -----------------------------------------------------

    def _set_status(self, new_status: str) -> None:
        validate_transition(self.state["status"], new_status)
        self.state["status"] = new_status
        self._save()

    def _save(self) -> None:
        save_state(self.state_path, self.state)

    def _emit(self, event_type: str, **fields: Any) -> dict[str, Any]:
        record = self.events.append(
            event_type,
            run_id=self.state["run_id"],
            task_id=self.state["current_task_id"],
            **fields,
        )
        self.state["last_event_id"] = record["event_id"]
        self._save()
        print(format_stdout_event(record), file=self.out, flush=True)
        self._log(f"event {event_type} id={record['event_id']}")
        return record

    def _fail(self, reason: str) -> None:
        self._log(f"run failed: {reason}")
        if self.state and self.state.get("status") not in TERMINAL_STATES:
            try:
                self._set_status(STATUS_FAILED)
            except ProtocolError as exc:
                self._log(f"could not record FAILED state: {exc}")
        if self.state:
            self._emit("RUN_FAILED", reason=reason)

    def _log(self, message: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{utc_now()} {message}\n")


def build_backend(args: argparse.Namespace) -> LocalAgentBackend:
    if args.backend == "mock":
        return MockBackend()
    return OpenAICompatibleBackend(
        base_url=args.base_url,
        model=args.model,
        timeout_s=args.llm_timeout,
        test_timeout_s=args.test_timeout,
        max_tokens=args.max_tokens,
        api_key_env=args.api_key_env,
        sandbox=args.sandbox,
        max_steps=args.max_steps,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local agent runner for the review-cycle PoC")
    parser.add_argument("--repo", default=".", help="repository root (default: current directory)")
    parser.add_argument("--backend", choices=["mock", "openai"], default="mock")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080/v1", help="OpenAI-compatible endpoint (localhost only)")
    parser.add_argument("--model", default="local-model")
    parser.add_argument("--max-rework", type=int, default=3)
    parser.add_argument("--review-timeout", type=float, default=600.0)
    parser.add_argument("--poll-interval", type=float, default=1.0)
    parser.add_argument("--test-timeout", type=float, default=120.0)
    parser.add_argument("--llm-timeout", type=float, default=300.0, help="socket timeout per LLM request, seconds")
    parser.add_argument("--max-tokens", type=int, default=4096, help="generation budget per LLM request")
    parser.add_argument("--max-steps", type=int, default=15, help="tool-loop step limit per attempt (LLM backend only)")
    parser.add_argument("--api-key-env", default="LOCAL_LLM_API_KEY", help="env var holding the API key, if the server needs one")
    parser.add_argument("--sandbox", choices=SANDBOX_MODES, default="docker", help="run tests in the docker sandbox (default) or on the host")
    parser.add_argument("--allow-host-sandbox", action="store_true", help="confirm that model-written tests may run on this machine (--sandbox host)")
    args = parser.parse_args(argv)
    if args.sandbox == "host" and not args.allow_host_sandbox:
        parser.error("--sandbox host runs model-written code on this machine; add --allow-host-sandbox to confirm")
    if args.max_rework < 0:
        parser.error("--max-rework must be >= 0")
    if args.max_steps < 1:
        parser.error("--max-steps must be >= 1")
    config = RunnerConfig(
        repo_root=Path(args.repo),
        review_timeout_s=args.review_timeout,
        poll_interval_s=args.poll_interval,
        test_timeout_s=args.test_timeout,
        max_rework_iterations=args.max_rework,
        sandbox=args.sandbox,
    )
    try:
        runner = Runner(config, build_backend(args))
        status = runner.run()
    except KeyboardInterrupt:
        print(
            "runner interrupted: the state was saved at the last event; "
            "run the same command again to resume",
            file=sys.stderr,
        )
        return 130
    except (RunnerError, BackendError, ProtocolError, WorkspaceError, OSError) as exc:
        print(f"runner error: {exc}", file=sys.stderr)
        return 2
    return 0 if status == STATUS_DONE else 1


if __name__ == "__main__":
    raise SystemExit(main())

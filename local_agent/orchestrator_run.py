"""Project run driver, M1 (docs/ORCHESTRATOR_PLAN.md 3.2).

Runs the tasks of a project in dependency order on one workspace (a git clone of the harness).
Each attempt is one runner process. The attempt's events decide its outcome, and the decision
core in orchestrator.py decides what happens next (automatic restart within budget, or a
critical stop).

Per task:
- first attempt: the fixture is staged (stage_task) and committed as a checkpoint;
- a restart discards the failed attempt by resetting to that checkpoint;
- a live attempt (the runner is still waiting for review) is reattached, not restarted;
- a DONE attempt is committed, so the next task builds on it (integration).

Review is still manual in M1: the runner waits in WAITING_FOR_REVIEW and the reviewer submits
the decision through the factory MCP. This driver only observes the events.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from local_agent.orchestrator import (
    ProjectDef,
    ProjectError,
    ProjectState,
    is_fresh,
    load_project,
    load_state,
    mark_started,
    new_state,
    next_task,
    prepare_resume,
    record_outcome,
    record_pruned,
    save_state,
    stage_task,
)

HARNESS_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_FILES = ("state.json", "events.jsonl", "claude_review.json", "review_evidence.json", "local_report.json")
RUNTIME_DIRS = ("logs", "factory")
GIT_IDENTITY = ("-c", "user.name=orchestrator", "-c", "user.email=orchestrator@local")
TERMINATE_WAIT_S = 60
TERMINAL_RUNNER_STATUSES = ("DONE", "BLOCKED", "FAILED")

Launcher = Callable[[list[str], Path, Path], Any]


@dataclass(frozen=True)
class RunSettings:
    base_url: str = "http://localhost:8080/v1"
    model: str = "qwen4-35b-a3b-balanced"
    sandbox: str = "docker"
    llm_timeout_s: float = 1500.0  # a 32k output at ~30 tok/s needs ~1000 s; 500 s cut legitimate work
    poll_s: float = 2.0
    review_timeout_s: float = 10000.0
    output_cap: int = 32768
    max_steps: int = 80
    max_rework: int = 3


def settings_from_project(project: ProjectDef, **overrides: Any) -> RunSettings:
    """Project defaults (docs/ORCHESTRATOR_PLAN.md 3.1) with explicit overrides from the command line."""
    d = project.defaults
    base = RunSettings(
        output_cap=int(d["output_cap"]),
        max_steps=int(d["max_steps"]),
        max_rework=int(d["max_rework"]),
        review_timeout_s=float(d["review_timeout_s"]),
    )
    values = {k: v for k, v in overrides.items() if v is not None}
    return RunSettings(**{**base.__dict__, **values})


def runner_command(settings: RunSettings, repo: Path) -> list[str]:
    return [
        sys.executable, "-m", "local_agent.runner",
        "--repo", str(Path(repo).resolve()),
        "--backend", "openai",
        "--base-url", settings.base_url,
        "--model", settings.model,
        "--review-timeout", str(settings.review_timeout_s),
        "--poll-interval", "1",
        "--llm-timeout", str(settings.llm_timeout_s),
        "--max-tokens", str(settings.output_cap),
        "--max-steps", str(settings.max_steps),
        "--max-rework", str(settings.max_rework),
        "--sandbox", settings.sandbox,
    ]


def launch_runner(cmd: list[str], cwd: Path, log_path: Path) -> subprocess.Popen:
    """Start one runner process. The harness code is run from HARNESS_ROOT, never from the workspace."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, "a", encoding="utf-8")  # kept open for the life of the process
    return subprocess.Popen(cmd, cwd=str(cwd), stdout=log, stderr=subprocess.STDOUT)


# --- events --------------------------------------------------------------------


def read_events(path: Path) -> list[dict[str, Any]]:
    path = Path(path)
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue  # a partially written line is picked up on the next poll
        if isinstance(event, dict):
            events.append(event)
    return events


def terminal_outcome(events: list[dict[str, Any]]) -> tuple[str, str] | None:
    """The outcome of an attempt from its events, or None while it is still running."""
    for event in reversed(events):
        kind = event.get("type")
        if kind == "RUN_COMPLETED":
            status = event.get("final_status")
            reason = str(event.get("reason") or status or "run completed")
            return (status if status in ("DONE", "BLOCKED") else "FAILED", reason)
        if kind == "RUN_FAILED":
            return ("FAILED", str(event.get("reason") or "run failed"))
    return None


def attempt_in_progress(repo: Path, run_id: str) -> bool:
    """True when the workspace's runner state belongs to this run and no outcome has been reached yet."""
    agent = Path(repo) / ".agent"
    try:
        runner_state = json.loads((agent / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if runner_state.get("run_id") != run_id or runner_state.get("status") in TERMINAL_RUNNER_STATUSES:
        return False
    return terminal_outcome(read_events(agent / "events.jsonl")) is None


# --- workspace -----------------------------------------------------------------


def _git(repo: Path, *args: str) -> str:
    cmd = ["git", *GIT_IDENTITY, *args] if args and args[0] == "commit" else ["git", *args]
    result = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True)
    if result.returncode != 0:
        raise ProjectError(f"git {' '.join(args)} failed in {repo}: {result.stderr.strip()}")
    return result.stdout


def ensure_workspace(repo: Path) -> None:
    """The workspace must be a git repository with no changes outside the runtime state."""
    repo = Path(repo)
    try:
        _git(repo, "rev-parse", "--is-inside-work-tree")
    except ProjectError as exc:
        raise ProjectError(f"workspace is not a git repository: {repo}") from exc
    dirty = [
        line for line in _git(repo, "status", "--porcelain").splitlines()
        if not line[3:].startswith(".agent/")
    ]
    if dirty:
        raise ProjectError(f"workspace is not clean: {len(dirty)} changed path(s), first: {dirty[0]}")


def checkpoint(repo: Path, message: str) -> None:
    """Commit everything in the workspace (runtime state is ignored by the repository rules)."""
    _git(repo, "add", "-A")
    if _git(repo, "status", "--porcelain").strip():
        _git(repo, "commit", "-q", "-m", message)


def restore_checkpoint(repo: Path) -> None:
    """Discard a failed attempt: back to the last checkpoint (the task's stage commit)."""
    _git(repo, "reset", "-q", "--hard", "HEAD")
    _git(repo, "clean", "-fdq", "-e", ".agent")


def is_kept(path: str, keep: tuple[str, ...]) -> bool:
    """A tracked path stays in a fresh project workspace when a keep pattern matches it (fnmatch semantics)."""
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in keep)


def prune_workspace(repo: Path, keep: tuple[str, ...]) -> list[str]:
    """Remove the inherited tracked files a project does not keep, in one commit. Returns the removed paths.

    The harness repository a workspace is cloned from carries files of earlier work (for example the
    TASK-001 acceptance test). They would break the project's full-suite gate, so a fresh project starts
    from the kept set only. Nothing outside the kept set is needed by the project's own fixtures, which
    are staged afterwards.
    """
    repo = Path(repo)
    removed = [p for p in _git(repo, "ls-files").splitlines() if p and not is_kept(p, keep)]
    if not removed:
        return []
    _git(repo, "rm", "-q", "--", *removed)
    _git(repo, "commit", "-q", "-m", f"project baseline: remove {len(removed)} inherited path(s) not kept by the project")
    return removed


def reset_runtime(repo: Path) -> None:
    """Remove the previous attempt's runner state so a new runner can start (the task spec stays)."""
    agent = Path(repo) / ".agent"
    for name in RUNTIME_FILES:
        (agent / name).unlink(missing_ok=True)
    for name in RUNTIME_DIRS:
        shutil.rmtree(agent / name, ignore_errors=True)


def archive_attempt(repo: Path, dest: Path) -> None:
    """Keep the attempt's runner state for diagnosis. Nothing is deleted from the archive."""
    src = Path(repo) / ".agent"
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if src.exists():
        shutil.copytree(src, dest / "agent", dirs_exist_ok=True)


def _spec_run_id(project: ProjectDef, task_id: str) -> str:
    spec = json.loads(
        (project.base_dir / project.task(task_id).fixture / ".agent" / "current_task.json").read_text(encoding="utf-8")
    )
    return str(spec["run_id"])


# --- one attempt ---------------------------------------------------------------


def _stop_process(proc: Any) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=TERMINATE_WAIT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def execute_attempt(
    repo: Path,
    settings: RunSettings,
    launch: Launcher,
    log_path: Path,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[str, str]:
    """Run one runner process and return its outcome (DONE, BLOCKED or FAILED) with the reason.

    The runner resumes from the workspace's runner state when there is one (a reattached attempt)."""
    events_path = Path(repo) / ".agent" / "events.jsonl"
    proc = launch(runner_command(settings, repo), HARNESS_ROOT, log_path)
    try:
        while True:
            outcome = terminal_outcome(read_events(events_path))
            if outcome is not None:
                _stop_process(proc)  # a finished runner exits by itself; this only reaps it
                return outcome
            rc = proc.poll()
            if rc is not None:
                outcome = terminal_outcome(read_events(events_path))
                return outcome or ("FAILED", f"runner exited with code {rc} without a terminal event")
            sleep(settings.poll_s)
    except KeyboardInterrupt:
        _stop_process(proc)
        raise


def _finish_attempt(
    project: ProjectDef,
    state: ProjectState,
    state_path: Path,
    repo: Path,
    settings: RunSettings,
    launch: Launcher,
    archive_root: Path,
    sleep: Callable[[float], None],
    tid: str,
) -> None:
    """Run (or reattach to) the current attempt of a task and record its outcome."""
    task_state = state.tasks[tid]
    run_id = _spec_run_id(project, tid)
    attempt_dir = Path(archive_root) / f"{run_id}-attempt{task_state.attempts}"
    outcome, reason = execute_attempt(repo, settings, launch, attempt_dir / "runner.log", sleep=sleep)
    archive_attempt(repo, attempt_dir)
    if outcome == "DONE":
        checkpoint(repo, f"{tid} DONE")
    record_outcome(project, state, tid, outcome, reason)
    save_state(state_path, state)


# --- the project loop ----------------------------------------------------------


def run_project(
    project: ProjectDef,
    repo: Path,
    state_path: Path,
    settings: RunSettings,
    *,
    archive_root: Path,
    launch: Launcher = launch_runner,
    sleep: Callable[[float], None] = time.sleep,
) -> ProjectState:
    """Run the project to DONE or STOPPED. The state is saved after every change."""
    repo = Path(repo)
    state_path = Path(state_path)
    state = load_state(state_path, project) or new_state(project)
    live = [
        tid for tid, st in state.tasks.items()
        if st.status == "RUNNING" and attempt_in_progress(repo, _spec_run_id(project, tid))
    ]
    prepare_resume(state, keep=live)
    if not live and any(st.status == "PENDING" and st.attempts > 0 for st in state.tasks.values()):
        # an interrupted or failed attempt is still in the workspace: discard it before the clean check
        _git(repo, "rev-parse", "--is-inside-work-tree")
        restore_checkpoint(repo)
    if not live:
        ensure_workspace(repo)
        if is_fresh(state):
            removed = prune_workspace(repo, project.workspace_keep)
            if removed:
                record_pruned(state, removed)
    save_state(state_path, state)
    try:
        for tid in live:  # a runner attempt that was alive when the driver stopped: reattach, do not restart
            _finish_attempt(project, state, state_path, repo, settings, launch, archive_root, sleep, tid)
        while True:
            tid = next_task(project, state)
            if tid is None:
                break
            task_state = state.tasks[tid]
            if task_state.attempts == 0:
                stage_task(project, tid, repo)
                checkpoint(repo, f"stage {tid}")
            else:
                restore_checkpoint(repo)
            run_id = _spec_run_id(project, tid)
            reset_runtime(repo)
            mark_started(state, tid, run_id)
            save_state(state_path, state)
            _finish_attempt(project, state, state_path, repo, settings, launch, archive_root, sleep, tid)
    except KeyboardInterrupt:
        # the attempt was stopped; its task stays RUNNING and is reattached or resumed on the next start
        save_state(state_path, state)
        raise
    return state


# --- command line --------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a project (docs/ORCHESTRATOR_PLAN.md M1)")
    parser.add_argument("--project", required=True, type=Path, help="project.json")
    parser.add_argument("--repo", required=True, type=Path, help="the project workspace (a git clone)")
    parser.add_argument("--state", type=Path, default=None, help="project_state.json (default: next to the project file)")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--sandbox", default=None, choices=("docker", "host"))
    parser.add_argument("--llm-timeout", type=float, default=None)
    parser.add_argument("--poll-s", type=float, default=None)
    args = parser.parse_args(argv)
    try:
        project = load_project(args.project)
        settings = settings_from_project(
            project,
            base_url=args.base_url,
            model=args.model,
            sandbox=args.sandbox,
            llm_timeout_s=args.llm_timeout,
            poll_s=args.poll_s,
        )
        state_path = args.state or (args.project.parent / "state" / "project_state.json")
        state = run_project(
            project, args.repo, state_path, settings,
            archive_root=state_path.parent / "archive",
        )
    except ProjectError as exc:
        print(f"project error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted: the state is saved; rerun the same command to resume", file=sys.stderr)
        return 130
    print(f"project {project.name}: {state.status}" + (f" ({state.stop_reason})" if state.stop_reason else ""))
    return 0 if state.status == "DONE" else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Project orchestrator, M1 core (docs/ORCHESTRATOR_PLAN.md 3.1-3.2).

This module holds the pure logic of a project run:
- the project definition (projects/<name>/project.json), validated on load,
- the dependency order of the tasks (topological, definition order for ties),
- the persistent project state (project_state.json, written atomically),
- the decision rules: what runs next, what a task outcome means, when automatic
  restarts stop and the project halts with a critical reason.

Running the tasks (runner processes, workspace integration) is built on top of this
core; it is not done here. Standard library only (docs/DECISIONS.md D-003).
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from local_agent.workspace import LEGACY_ACCEPTANCE_FILE, WorkspaceError, acceptance_file_for

PROJECT_SCHEMA_VERSION = 1
STATE_SCHEMA_VERSION = 1
OUTCOMES = ("DONE", "FAILED", "BLOCKED")
TASK_STATUSES = ("PENDING", "RUNNING", "DONE", "FAILED", "BLOCKED")
PROJECT_STATUSES = ("RUNNING", "DONE", "STOPPED")
DEFAULTS: dict[str, Any] = {
    "output_cap": 32768,  # per-request output cap; also bounded by the 128k window (plan 2.1)
    "max_steps": 80,
    "max_rework": 3,
    "review_timeout_s": 10000,
    "max_auto_restarts": 2,
}


DEFAULT_WORKSPACE_KEEP: tuple[str, ...] = (".agent/*", ".gitignore", "README.md", "pyproject.toml", "src/__init__.py")


class ProjectError(ValueError):
    """The project definition or the stored state is invalid."""


@dataclass(frozen=True)
class TaskDef:
    id: str
    title: str
    depends_on: tuple[str, ...]
    fixture: str  # directory, relative to the project file
    allowed_paths: tuple[str, ...]


@dataclass(frozen=True)
class ProjectDef:
    name: str
    tasks: tuple[TaskDef, ...]  # definition order
    defaults: dict[str, Any]
    hidden_acceptance: bool
    base_dir: Path
    workspace_keep: tuple[str, ...] = ()  # fnmatch patterns of tracked paths a fresh workspace keeps

    def task(self, task_id: str) -> TaskDef:
        for t in self.tasks:
            if t.id == task_id:
                return t
        raise ProjectError(f"unknown task {task_id!r}")


@dataclass
class TaskState:
    status: str = "PENDING"
    attempts: int = 0  # runs started for this task
    auto_restarts: int = 0  # automatic restarts used (bounded by max_auto_restarts)
    run_ids: list[str] = field(default_factory=list)
    last_reason: str | None = None


@dataclass
class ProjectState:
    project: str
    status: str = "RUNNING"  # RUNNING | DONE | STOPPED
    tasks: dict[str, TaskState] = field(default_factory=dict)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    stop_reason: str | None = None


# --- definition ----------------------------------------------------------------


def _require_str(obj: dict[str, Any], key: str, where: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ProjectError(f"{where}: {key!r} must be a non-empty string")
    return value


def _require_str_list(obj: dict[str, Any], key: str, where: str, *, non_empty: bool) -> tuple[str, ...]:
    value = obj.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ProjectError(f"{where}: {key!r} must be a list of non-empty strings")
    if non_empty and not value:
        raise ProjectError(f"{where}: {key!r} must not be empty")
    return tuple(value)


def topo_order(tasks: tuple[TaskDef, ...]) -> list[str]:
    """Dependency order. Ties keep the definition order. Unknown dependency or cycle -> ProjectError."""
    by_id = {t.id: t for t in tasks}
    for t in tasks:
        for dep in t.depends_on:
            if dep not in by_id:
                raise ProjectError(f"task {t.id!r} depends on unknown task {dep!r}")
    order: list[str] = []
    done: set[str] = set()
    remaining = [t.id for t in tasks]
    while remaining:
        ready = [tid for tid in remaining if all(d in done for d in by_id[tid].depends_on)]
        if not ready:
            raise ProjectError(f"dependency cycle among: {', '.join(remaining)}")
        nxt = ready[0]
        order.append(nxt)
        done.add(nxt)
        remaining.remove(nxt)
    return order


def load_project(path: Path) -> ProjectDef:
    """Read and validate a project definition. Fixture directories are resolved relative to it."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProjectError(f"cannot read project file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ProjectError("project file must contain a JSON object")
    if data.get("schema_version") != PROJECT_SCHEMA_VERSION:
        raise ProjectError(f"unsupported project schema_version (expected {PROJECT_SCHEMA_VERSION})")
    name = _require_str(data, "name", "project")

    raw_defaults = data.get("defaults", {})
    if not isinstance(raw_defaults, dict):
        raise ProjectError("project: 'defaults' must be an object")
    unknown = set(raw_defaults) - set(DEFAULTS)
    if unknown:
        raise ProjectError(f"project: unknown defaults {sorted(unknown)}")
    defaults = {**DEFAULTS, **raw_defaults}
    for key in ("output_cap", "max_steps", "review_timeout_s"):
        if not isinstance(defaults[key], (int, float)) or defaults[key] <= 0:
            raise ProjectError(f"project: defaults.{key} must be a positive number")
    for key in ("max_rework", "max_auto_restarts"):
        if not isinstance(defaults[key], int) or isinstance(defaults[key], bool) or defaults[key] < 0:
            raise ProjectError(f"project: defaults.{key} must be an integer >= 0")

    hidden = data.get("hidden_acceptance", False)
    if not isinstance(hidden, bool):
        raise ProjectError("project: 'hidden_acceptance' must be true or false")
    keep = _require_str_list(data, "workspace_keep", "project", non_empty=False) if "workspace_keep" in data else DEFAULT_WORKSPACE_KEEP

    raw_tasks = data.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ProjectError("project: 'tasks' must be a non-empty list")

    base_dir = path.parent
    tasks: list[TaskDef] = []
    seen: set[str] = set()
    for raw in raw_tasks:
        if not isinstance(raw, dict):
            raise ProjectError("project: each task must be an object")
        tid = _require_str(raw, "id", "task")
        where = f"task {tid}"
        if tid in seen:
            raise ProjectError(f"duplicate task id {tid!r}")
        seen.add(tid)
        fixture = _require_str(raw, "fixture", where)
        if not (base_dir / fixture).is_dir():
            raise ProjectError(f"{where}: fixture directory not found: {fixture}")
        tasks.append(
            TaskDef(
                id=tid,
                title=_require_str(raw, "title", where),
                depends_on=_require_str_list(raw, "depends_on", where, non_empty=False),
                fixture=fixture,
                allowed_paths=_require_str_list(raw, "allowed_paths", where, non_empty=True),
            )
        )

    project = ProjectDef(
        name=name,
        tasks=tuple(tasks),
        defaults=defaults,
        hidden_acceptance=hidden,
        base_dir=base_dir,
        workspace_keep=keep,
    )
    topo_order(project.tasks)  # validates dependencies and detects cycles
    return project


# --- state ---------------------------------------------------------------------


def new_state(project: ProjectDef) -> ProjectState:
    return ProjectState(
        project=project.name,
        tasks={t.id: TaskState() for t in project.tasks},
    )


def save_state(path: Path, state: ProjectState) -> None:
    """Write the state atomically: a crash leaves the previous complete file in place."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": STATE_SCHEMA_VERSION, **asdict(state)}
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".state-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_state(path: Path, project: ProjectDef) -> ProjectState | None:
    """Return the stored state for this project, or None when no state file exists."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProjectError(f"cannot read state file {path}: {exc}") from exc
    if data.get("schema_version") != STATE_SCHEMA_VERSION:
        raise ProjectError("unsupported state schema_version")
    if data.get("project") != project.name:
        raise ProjectError(f"state belongs to project {data.get('project')!r}, not {project.name!r}")
    raw_tasks = data.get("tasks", {})
    expected = {t.id for t in project.tasks}
    if set(raw_tasks) != expected:
        raise ProjectError("state task ids do not match the project definition")
    state = ProjectState(
        project=project.name,
        status=data.get("status", "RUNNING"),
        tasks={tid: TaskState(**raw_tasks[tid]) for tid in expected},
        decisions=list(data.get("decisions", [])),
        stop_reason=data.get("stop_reason"),
    )
    for tid, st in state.tasks.items():
        if st.status not in TASK_STATUSES:
            raise ProjectError(f"task {tid}: unknown status {st.status!r}")
    if state.status not in PROJECT_STATUSES:
        raise ProjectError(f"unknown project status {state.status!r}")
    return state


# --- decisions -----------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _decide(state: ProjectState, task_id: str | None, action: str, reason: str, category: str) -> None:
    state.decisions.append(
        {"ts": _now(), "task": task_id, "action": action, "reason": reason, "category": category}
    )


def next_task(project: ProjectDef, state: ProjectState) -> str | None:
    """The first task in dependency order that is PENDING and whose dependencies are all DONE."""
    if state.status != "RUNNING":
        return None
    for tid in topo_order(project.tasks):
        st = state.tasks[tid]
        if st.status == "PENDING" and all(state.tasks[d].status == "DONE" for d in project.task(tid).depends_on):
            return tid
    return None


def prepare_resume(state: ProjectState, keep: Iterable[str] = ()) -> list[str]:
    """After an interruption a RUNNING task is not finished: it goes back to PENDING (no restart is charged).

    Tasks listed in ``keep`` still have a live runner attempt in the workspace; they stay RUNNING and are
    reattached by the driver instead of being restarted.
    """
    kept = set(keep)
    interrupted = [tid for tid, st in state.tasks.items() if st.status == "RUNNING" and tid not in kept]
    for tid in interrupted:
        state.tasks[tid].status = "PENDING"
        _decide(state, tid, "RESUME", "run was interrupted before an outcome", "automatic")
    return interrupted


def mark_started(state: ProjectState, task_id: str, run_id: str) -> None:
    st = state.tasks[task_id]
    if st.status != "PENDING":
        raise ProjectError(f"task {task_id} cannot start from status {st.status}")
    st.status = "RUNNING"
    st.attempts += 1
    st.run_ids.append(run_id)


def record_outcome(project: ProjectDef, state: ProjectState, task_id: str, outcome: str, reason: str) -> None:
    """Apply a task outcome. FAILED/BLOCKED are restarted automatically within the budget; beyond it
    the project stops with a critical decision (docs/ORCHESTRATOR_PLAN.md 1, 3.4)."""
    if outcome not in OUTCOMES:
        raise ProjectError(f"unknown outcome {outcome!r}")
    st = state.tasks[task_id]
    if st.status != "RUNNING":
        raise ProjectError(f"task {task_id} has no running attempt (status {st.status})")
    st.last_reason = reason
    if outcome == "DONE":
        st.status = "DONE"
        _decide(state, task_id, "DONE", reason, "automatic")
        if all(s.status == "DONE" for s in state.tasks.values()):
            state.status = "DONE"
            _decide(state, None, "PROJECT_DONE", "all tasks are DONE", "automatic")
        return
    budget = int(project.defaults["max_auto_restarts"])
    if st.auto_restarts < budget:
        st.auto_restarts += 1
        st.status = "PENDING"
        _decide(
            state,
            task_id,
            "AUTO_RESTART",
            f"{outcome}: {reason} (restart {st.auto_restarts} of {budget})",
            "automatic",
        )
        return
    st.status = outcome
    state.status = "STOPPED"
    state.stop_reason = f"{task_id}: {outcome} after {st.auto_restarts} automatic restarts: {reason}"
    _decide(state, task_id, "STOP", state.stop_reason, "critical")


# --- workspace staging ---------------------------------------------------------


def stage_task(project: ProjectDef, task_id: str, repo: Path) -> str:
    """Copy a task's fixture into the project workspace and return its acceptance file (repo-relative).

    - The fixture's acceptance file is written under the task's own name (tests/test_acceptance_<task>.py),
      so several tasks can share one workspace.
    - Every other file is copied. A file that already exists with different content is a conflict and
      nothing is written, so one task cannot silently overwrite another task's work. Identical files are kept.
    - .agent/current_task.json is replaced with the task description plus its acceptance_file.
    """
    task = project.task(task_id)
    fixture = project.base_dir / task.fixture
    repo = Path(repo)
    spec_path = fixture / ".agent" / "current_task.json"
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProjectError(f"task {task_id}: cannot read fixture spec {spec_path}: {exc}") from exc
    if spec.get("task_id") != task_id:
        raise ProjectError(f"task {task_id}: fixture spec describes {spec.get('task_id')!r}")
    if sorted(spec.get("allowed_paths", [])) != sorted(task.allowed_paths):
        raise ProjectError(f"task {task_id}: allowed_paths differ from the fixture spec")
    try:
        acceptance_rel = acceptance_file_for(task_id)
    except WorkspaceError as exc:
        raise ProjectError(str(exc)) from exc

    plan: list[tuple[Path, str]] = []
    for src in sorted(p for p in fixture.rglob("*") if p.is_file()):
        rel = src.relative_to(fixture).as_posix()
        if rel == ".agent/current_task.json":
            continue  # written below with the acceptance file name
        dest_rel = acceptance_rel if rel == LEGACY_ACCEPTANCE_FILE else rel
        dest = repo / dest_rel
        if dest.exists() and dest.read_bytes() != src.read_bytes():
            raise ProjectError(
                f"task {task_id}: conflict, {dest_rel} already exists with different content"
            )
        plan.append((src, dest_rel))

    for src, dest_rel in plan:
        dest = repo / dest_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            dest.write_bytes(src.read_bytes())

    spec_dest = repo / ".agent" / "current_task.json"
    spec_dest.parent.mkdir(parents=True, exist_ok=True)
    spec_dest.write_text(
        json.dumps({**spec, "acceptance_file": acceptance_rel}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return acceptance_rel


# --- workspace hygiene ---------------------------------------------------------


def is_fresh(state: ProjectState) -> bool:
    """True before the project's first attempt: no task has started and no prune was recorded yet."""
    if any(d.get("action") == "PRUNE" for d in state.decisions):
        return False
    return all(st.attempts == 0 for st in state.tasks.values())


def record_pruned(state: ProjectState, removed: list[str]) -> None:
    _decide(
        state,
        None,
        "PRUNE",
        f"removed {len(removed)} inherited path(s) not kept by the project: {', '.join(removed[:20])}",
        "automatic",
    )

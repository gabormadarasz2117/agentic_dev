"""Project orchestrator core: definition validation, dependency order, state, decisions."""

import json
from pathlib import Path

import pytest

from local_agent.orchestrator import (
    ProjectError,
    load_project,
    load_state,
    mark_started,
    new_state,
    next_task,
    prepare_resume,
    record_outcome,
    save_state,
    topo_order,
)

REPO = Path(__file__).resolve().parents[2]
PILOT = REPO / "projects" / "pilot" / "project.json"


def _project(tmp_path: Path, tasks: list[dict], **extra) -> Path:
    """Write a project file and create the fixture directories it references."""
    for t in tasks:
        (tmp_path / t["fixture"]).mkdir(parents=True, exist_ok=True)
    data = {"schema_version": 1, "name": "p", "tasks": tasks, **extra}
    path = tmp_path / "project.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _task(tid: str, deps: list[str] | None = None, **over) -> dict:
    base = {
        "id": tid,
        "title": f"title {tid}",
        "depends_on": deps or [],
        "fixture": f"fx/{tid}",
        "allowed_paths": [f"src/{tid}.py"],
    }
    base.update(over)
    return base


# --- definition ----------------------------------------------------------------


def test_pilot_project_loads_in_expected_order():
    project = load_project(PILOT)
    assert project.name == "pilot-tasks-002-005"
    assert project.hidden_acceptance is False
    assert project.defaults["output_cap"] == 32768
    assert topo_order(project.tasks) == ["TASK-002", "TASK-003", "TASK-004", "TASK-005"]
    for t in project.tasks:
        assert (project.base_dir / t.fixture / ".agent" / "current_task.json").exists()


def test_duplicate_task_id_is_rejected(tmp_path):
    path = _project(tmp_path, [_task("A"), _task("A")])
    with pytest.raises(ProjectError, match="duplicate"):
        load_project(path)


def test_unknown_dependency_is_rejected(tmp_path):
    path = _project(tmp_path, [_task("A", ["MISSING"])])
    with pytest.raises(ProjectError, match="unknown task"):
        load_project(path)


def test_dependency_cycle_is_rejected(tmp_path):
    path = _project(tmp_path, [_task("A", ["B"]), _task("B", ["A"])])
    with pytest.raises(ProjectError, match="cycle"):
        load_project(path)


def test_self_dependency_is_a_cycle(tmp_path):
    path = _project(tmp_path, [_task("A", ["A"])])
    with pytest.raises(ProjectError, match="cycle"):
        load_project(path)


def test_missing_fixture_directory_is_rejected(tmp_path):
    path = _project(tmp_path, [_task("A")])
    (tmp_path / "fx" / "A").rmdir()
    with pytest.raises(ProjectError, match="fixture directory not found"):
        load_project(path)


def test_empty_allowed_paths_is_rejected(tmp_path):
    path = _project(tmp_path, [_task("A", allowed_paths=[])])
    with pytest.raises(ProjectError, match="allowed_paths"):
        load_project(path)


def test_unknown_defaults_key_is_rejected(tmp_path):
    path = _project(tmp_path, [_task("A")], defaults={"max_tokens": 4096})
    with pytest.raises(ProjectError, match="unknown defaults"):
        load_project(path)


def test_hidden_acceptance_must_be_boolean(tmp_path):
    path = _project(tmp_path, [_task("A")], hidden_acceptance="yes")
    with pytest.raises(ProjectError, match="hidden_acceptance"):
        load_project(path)


def test_defaults_are_merged_with_plan_values(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    assert project.defaults["output_cap"] == 32768
    assert project.defaults["review_timeout_s"] == 10000
    assert project.defaults["max_rework"] == 3
    assert project.hidden_acceptance is False


def test_topo_order_keeps_definition_order_for_independent_tasks(tmp_path):
    project = load_project(_project(tmp_path, [_task("B"), _task("A"), _task("C", ["A"])]))
    assert topo_order(project.tasks) == ["B", "A", "C"]


# --- selection -----------------------------------------------------------------


def test_next_task_respects_dependencies(tmp_path):
    project = load_project(_project(tmp_path, [_task("A"), _task("B", ["A"])]))
    state = new_state(project)
    assert next_task(project, state) == "A"
    mark_started(state, "A", "run-A")
    assert next_task(project, state) is None  # A is running, B waits for it
    record_outcome(project, state, "A", "DONE", "ok")
    assert next_task(project, state) == "B"


def test_done_project_selects_nothing(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    state = new_state(project)
    mark_started(state, "A", "run-A")
    record_outcome(project, state, "A", "DONE", "ok")
    assert state.status == "DONE"
    assert next_task(project, state) is None
    assert state.decisions[-1]["action"] == "PROJECT_DONE"


# --- outcomes and automatic restarts -------------------------------------------


def test_failed_task_restarts_automatically_within_budget(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")], defaults={"max_auto_restarts": 2}))
    state = new_state(project)
    for attempt in range(1, 4):  # first run + 2 automatic restarts
        mark_started(state, "A", f"run-{attempt}")
        record_outcome(project, state, "A", "BLOCKED", "review timeout")
        if attempt < 3:
            assert state.tasks["A"].status == "PENDING"
            assert state.status == "RUNNING"
    assert state.tasks["A"].status == "BLOCKED"
    assert state.status == "STOPPED"
    assert "after 2 automatic restarts" in state.stop_reason
    critical = [d for d in state.decisions if d["category"] == "critical"]
    assert len(critical) == 1 and critical[0]["action"] == "STOP"
    assert next_task(project, state) is None


def test_restart_decisions_are_automatic(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    state = new_state(project)
    mark_started(state, "A", "run-1")
    record_outcome(project, state, "A", "FAILED", "no finish call")
    assert state.decisions[-1]["action"] == "AUTO_RESTART"
    assert state.decisions[-1]["category"] == "automatic"
    assert "restart 1 of" in state.decisions[-1]["reason"]


def test_zero_budget_stops_on_first_failure(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")], defaults={"max_auto_restarts": 0}))
    state = new_state(project)
    mark_started(state, "A", "run-1")
    record_outcome(project, state, "A", "FAILED", "loop")
    assert state.status == "STOPPED"
    assert state.tasks["A"].status == "FAILED"


def test_record_outcome_requires_a_running_attempt(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    state = new_state(project)
    with pytest.raises(ProjectError, match="no running attempt"):
        record_outcome(project, state, "A", "DONE", "ok")


def test_mark_started_requires_pending(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    state = new_state(project)
    mark_started(state, "A", "run-1")
    with pytest.raises(ProjectError, match="cannot start"):
        mark_started(state, "A", "run-2")


def test_unknown_outcome_is_rejected(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    state = new_state(project)
    mark_started(state, "A", "run-1")
    with pytest.raises(ProjectError, match="unknown outcome"):
        record_outcome(project, state, "A", "MAYBE", "?")


# --- resume and persistence ----------------------------------------------------


def test_interrupted_run_resumes_without_charging_a_restart(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    state = new_state(project)
    mark_started(state, "A", "run-1")
    assert prepare_resume(state) == ["A"]
    assert state.tasks["A"].status == "PENDING"
    assert state.tasks["A"].auto_restarts == 0
    assert state.decisions[-1]["action"] == "RESUME"


def test_state_roundtrip_and_resume(tmp_path):
    project = load_project(_project(tmp_path, [_task("A"), _task("B", ["A"])]))
    state = new_state(project)
    mark_started(state, "A", "run-A")
    record_outcome(project, state, "A", "DONE", "ok")
    path = tmp_path / "state" / "project_state.json"
    save_state(path, state)

    loaded = load_state(path, project)
    assert loaded is not None
    assert loaded.tasks["A"].status == "DONE"
    assert loaded.tasks["A"].run_ids == ["run-A"]
    assert next_task(project, loaded) == "B"
    assert loaded.decisions == state.decisions


def test_save_is_atomic_and_leaves_no_temp_files(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    state = new_state(project)
    path = tmp_path / "project_state.json"
    save_state(path, state)
    save_state(path, state)
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith(".state-")) == []
    assert json.loads(path.read_text(encoding="utf-8"))["schema_version"] == 1


def test_missing_state_file_returns_none(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    assert load_state(tmp_path / "absent.json", project) is None


def test_state_of_another_project_is_rejected(tmp_path):
    project = load_project(_project(tmp_path, [_task("A")]))
    path = tmp_path / "project_state.json"
    save_state(path, new_state(project))
    other = load_project(_project(tmp_path / "other", [_task("A")]))
    other_data = json.loads((tmp_path / "other" / "project.json").read_text(encoding="utf-8"))
    other_data["name"] = "renamed"
    (tmp_path / "other" / "project.json").write_text(json.dumps(other_data), encoding="utf-8")
    renamed = load_project(tmp_path / "other" / "project.json")
    assert other.name == "p"
    with pytest.raises(ProjectError, match="belongs to project"):
        load_state(path, renamed)


def test_state_with_different_tasks_is_rejected(tmp_path):
    project = load_project(_project(tmp_path, [_task("A"), _task("B")]))
    path = tmp_path / "project_state.json"
    save_state(path, new_state(project))
    smaller = load_project(_project(tmp_path / "small", [_task("A")]))
    with pytest.raises(ProjectError, match="task ids do not match"):
        load_state(path, smaller)

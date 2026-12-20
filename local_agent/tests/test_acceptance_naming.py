"""Per-task acceptance file names and staging of several tasks into one workspace."""

import json
from pathlib import Path

import pytest

from local_agent.orchestrator import ProjectError, load_project, stage_task
from local_agent.workspace import (
    LEGACY_ACCEPTANCE_FILE,
    WorkspaceError,
    acceptance_file_for,
    acceptance_targets,
    is_acceptance_path,
    is_forbidden,
    is_hidden_from_agent,
)


def test_acceptance_file_names_are_per_task_and_pytest_collectable():
    assert acceptance_file_for("TASK-002") == "tests/test_acceptance_task_002.py"
    assert acceptance_file_for("TASK-005") == "tests/test_acceptance_task_005.py"
    assert acceptance_file_for("TASK-002").split("/")[-1].startswith("test_")  # pytest default pattern
    with pytest.raises(WorkspaceError):
        acceptance_file_for("---")


def test_acceptance_paths_are_recognised_and_protected():
    for path in (LEGACY_ACCEPTANCE_FILE, "tests/test_acceptance_task_002.py"):
        assert is_acceptance_path(path)
        assert is_forbidden(path)
        assert is_hidden_from_agent(path)
    for path in ("tests/test_duration.py", "src/duration.py", "tests/acceptance_task_002.py"):
        assert not is_acceptance_path(path)
        assert not is_hidden_from_agent(path)


def test_nested_or_oddly_named_files_are_not_acceptance_files():
    assert not is_acceptance_path("tests/sub/test_acceptance_task_002.py")
    assert not is_acceptance_path("tests/test_acceptance_task_002.txt")


def test_acceptance_targets_default_to_legacy_and_reject_other_paths():
    assert acceptance_targets({}) == [LEGACY_ACCEPTANCE_FILE]
    assert acceptance_targets({"acceptance_file": "tests/test_acceptance_task_003.py"}) == [
        "tests/test_acceptance_task_003.py"
    ]
    with pytest.raises(WorkspaceError):
        acceptance_targets({"acceptance_file": "src/duration.py"})


# --- staging several tasks into one workspace ---------------------------------


def _fixture(root: Path, tid: str, files: dict[str, str], allowed: list[str]) -> str:
    fx = root / "fixtures" / tid
    (fx / ".agent").mkdir(parents=True, exist_ok=True)
    (fx / ".agent" / "current_task.json").write_text(
        json.dumps({"schema_version": 1, "run_id": f"poc-{tid}", "task_id": tid,
                    "title": tid, "task_file": f"{tid}.md", "allowed_paths": allowed}),
        encoding="utf-8",
    )
    for rel, text in files.items():
        path = fx / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return f"fixtures/{tid}"


def _project(root: Path, tasks: list[dict]) -> Path:
    path = root / "project.json"
    path.write_text(json.dumps({"schema_version": 1, "name": "p", "tasks": tasks}), encoding="utf-8")
    return path


def _two_task_project(root: Path, shared_b: str | None = None):
    fx_a = _fixture(
        root,
        "TASK-A",
        {
            "src/a.py": "A = 1\n",
            "tests/test_acceptance.py": "def test_a():\n    assert True\n",
        },
        ["src/a.py"],
    )
    b_files = {
        "src/b.py": "B = 2\n",
        "tests/test_acceptance.py": "def test_b():\n    assert True\n",
    }
    if shared_b is not None:
        b_files["src/shared.py"] = shared_b
    fx_b = _fixture(root, "TASK-B", b_files, ["src/b.py"])
    if shared_b is not None:
        (root / fx_a / "src" / "shared.py").write_text("SHARED = 1\n", encoding="utf-8")
    project = load_project(
        _project(
            root,
            [
                {"id": "TASK-A", "title": "a", "depends_on": [], "fixture": fx_a, "allowed_paths": ["src/a.py"]},
                {"id": "TASK-B", "title": "b", "depends_on": ["TASK-A"], "fixture": fx_b, "allowed_paths": ["src/b.py"]},
            ],
        )
    )
    return project


def test_two_tasks_share_one_workspace_without_overwriting(tmp_path):
    project = _two_task_project(tmp_path)
    repo = tmp_path / "workspace"
    repo.mkdir()

    acc_a = stage_task(project, "TASK-A", repo)
    acc_b = stage_task(project, "TASK-B", repo)

    assert acc_a == "tests/test_acceptance_task_a.py"
    assert acc_b == "tests/test_acceptance_task_b.py"
    assert not (repo / LEGACY_ACCEPTANCE_FILE).exists()
    assert "def test_a" in (repo / acc_a).read_text(encoding="utf-8")
    assert "def test_b" in (repo / acc_b).read_text(encoding="utf-8")
    assert (repo / "src" / "a.py").exists() and (repo / "src" / "b.py").exists()


def test_stage_writes_the_acceptance_file_into_the_task_spec(tmp_path):
    project = _two_task_project(tmp_path)
    repo = tmp_path / "workspace"
    repo.mkdir()
    stage_task(project, "TASK-B", repo)
    spec = json.loads((repo / ".agent" / "current_task.json").read_text(encoding="utf-8"))
    assert spec["task_id"] == "TASK-B"
    assert spec["acceptance_file"] == "tests/test_acceptance_task_b.py"
    assert acceptance_targets(spec) == ["tests/test_acceptance_task_b.py"]


def test_restaging_the_same_task_is_idempotent(tmp_path):
    project = _two_task_project(tmp_path)
    repo = tmp_path / "workspace"
    repo.mkdir()
    stage_task(project, "TASK-A", repo)
    before = (repo / "tests" / "test_acceptance_task_a.py").read_bytes()
    stage_task(project, "TASK-A", repo)
    assert (repo / "tests" / "test_acceptance_task_a.py").read_bytes() == before


def test_conflicting_file_with_different_content_is_refused(tmp_path):
    project = _two_task_project(tmp_path, shared_b="SHARED = 2\n")
    repo = tmp_path / "workspace"
    repo.mkdir()
    stage_task(project, "TASK-A", repo)
    with pytest.raises(ProjectError, match="conflict"):
        stage_task(project, "TASK-B", repo)
    # nothing of TASK-B was written after the conflict was found
    assert not (repo / "tests" / "test_acceptance_task_b.py").exists()
    assert not (repo / "src" / "b.py").exists()


def test_identical_shared_file_is_kept(tmp_path):
    project = _two_task_project(tmp_path, shared_b="SHARED = 1\n")
    repo = tmp_path / "workspace"
    repo.mkdir()
    stage_task(project, "TASK-A", repo)
    stage_task(project, "TASK-B", repo)
    assert (repo / "src" / "shared.py").read_text(encoding="utf-8") == "SHARED = 1\n"


def test_allowed_paths_must_match_the_fixture_spec(tmp_path):
    project = _two_task_project(tmp_path)
    data = json.loads((tmp_path / "project.json").read_text(encoding="utf-8"))
    data["tasks"][0]["allowed_paths"] = ["src/other.py"]
    (tmp_path / "project.json").write_text(json.dumps(data), encoding="utf-8")
    project = load_project(tmp_path / "project.json")
    with pytest.raises(ProjectError, match="allowed_paths differ"):
        stage_task(project, "TASK-A", tmp_path / "workspace")


def test_fixture_spec_must_describe_the_same_task(tmp_path):
    project = _two_task_project(tmp_path)
    spec_path = tmp_path / "fixtures" / "TASK-A" / ".agent" / "current_task.json"
    data = json.loads(spec_path.read_text(encoding="utf-8"))
    data["task_id"] = "TASK-Z"
    spec_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ProjectError, match="describes"):
        stage_task(project, "TASK-A", tmp_path / "workspace")

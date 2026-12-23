"""Project run driver: outcomes, restarts from checkpoint, budget stop, interruption and resume.

The runner is replaced by a scripted fake process; the git workspace and the state files are real.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from local_agent.orchestrator import (
    ProjectError,
    load_project,
    load_state,
    mark_started,
    new_state,
    prepare_resume,
    save_state,
    stage_task,
)
from local_agent.orchestrator_run import (
    RunSettings,
    checkpoint,
    run_project,
    runner_command,
    settings_from_project,
    terminal_outcome,
)

DONE = {"events": [{"type": "RUN_STARTED"}, {"type": "RUN_COMPLETED", "final_status": "DONE", "reason": "approved"}]}
BLOCKED = {"events": [{"type": "RUN_COMPLETED", "final_status": "BLOCKED", "reason": "review timeout"}]}
FAILED = {"events": [{"type": "RUN_FAILED", "reason": "no finish call within 80 steps"}]}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    _git(path, "config", "user.name", "test")
    _git(path, "config", "user.email", "test@example.invalid")
    (path / ".gitignore").write_text(".agent/*\n!.agent/current_task.json\n", encoding="utf-8")
    (path / "README.md").write_text("workspace\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "init")
    return path


def _project(root: Path, tids: list[str]) -> Path:
    tasks = []
    for i, tid in enumerate(tids):
        fx = root / "fixtures" / tid
        (fx / ".agent").mkdir(parents=True, exist_ok=True)
        (fx / "tests").mkdir(parents=True, exist_ok=True)
        (fx / ".agent" / "current_task.json").write_text(json.dumps({
            "schema_version": 1, "run_id": f"poc-{tid.lower()}", "task_id": tid, "title": tid,
            "task_file": f"{tid}.md", "allowed_paths": [f"src/{tid.lower()}.py"],
        }), encoding="utf-8")
        (fx / "tests" / "test_acceptance.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
        tasks.append({
            "id": tid, "title": tid, "depends_on": [tids[i - 1]] if i else [],
            "fixture": f"fixtures/{tid}", "allowed_paths": [f"src/{tid.lower()}.py"],
        })
    path = root / "project.json"
    path.write_text(json.dumps({"schema_version": 1, "name": "p", "tasks": tasks}), encoding="utf-8")
    return path


class _Proc:
    def __init__(self, rc=0):
        self.returncode = rc

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def terminate(self):
        pass

    def kill(self):
        pass


class Scripted:
    """A runner stand-in: per task, one behaviour per attempt (writes files, writes events, exit code)."""

    def __init__(self, scripts: dict[str, list[dict]]):
        self.scripts = {tid: list(v) for tid, v in scripts.items()}
        self.calls: list[str] = []

    def __call__(self, cmd, cwd, log_path):
        assert (cwd / "local_agent").is_dir()  # harness code, not the workspace copy
        repo = Path(cmd[cmd.index("--repo") + 1])
        spec = json.loads((repo / ".agent" / "current_task.json").read_text(encoding="utf-8"))
        tid = spec["task_id"]
        self.calls.append(tid)
        behaviour = self.scripts[tid].pop(0) if self.scripts.get(tid) else DONE
        for rel, text in behaviour.get("write", {}).items():
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        events = behaviour.get("events", DONE["events"])
        (repo / ".agent" / "events.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in events), encoding="utf-8"
        )
        return _Proc(behaviour.get("rc", 0))


def _run(tmp_path: Path, tids: list[str], scripts: dict, **kwargs):
    project = load_project(_project(tmp_path, tids))
    repo = _init_repo(tmp_path / "workspace")
    state_path = tmp_path / "state" / "project_state.json"
    launcher = Scripted(scripts)
    state = run_project(
        project, repo, state_path, settings_from_project(project),
        archive_root=tmp_path / "state" / "archive", launch=launcher, sleep=lambda s: None, **kwargs,
    )
    return state, repo, state_path, launcher, project


# --- outcomes ------------------------------------------------------------------


def test_terminal_outcome_maps_events():
    assert terminal_outcome([{"type": "RUN_COMPLETED", "final_status": "DONE", "reason": "ok"}]) == ("DONE", "ok")
    assert terminal_outcome([{"type": "RUN_COMPLETED", "final_status": "BLOCKED", "reason": "t"}]) == ("BLOCKED", "t")
    assert terminal_outcome([{"type": "RUN_COMPLETED", "final_status": "WEIRD"}])[0] == "FAILED"
    assert terminal_outcome([{"type": "RUN_FAILED", "reason": "loop"}]) == ("FAILED", "loop")
    assert terminal_outcome([{"type": "WAITING_FOR_REVIEW"}]) is None
    assert terminal_outcome([]) is None


def test_runner_command_carries_the_plan_settings(tmp_path):
    settings = RunSettings(output_cap=32768, max_steps=80, max_rework=3, review_timeout_s=10000)
    cmd = runner_command(settings, tmp_path)
    assert cmd[0] == sys.executable and cmd[1:3] == ["-m", "local_agent.runner"]
    assert cmd[cmd.index("--repo") + 1] == str(tmp_path.resolve())
    assert cmd[cmd.index("--max-tokens") + 1] == "32768"
    assert cmd[cmd.index("--max-steps") + 1] == "80"
    assert cmd[cmd.index("--max-rework") + 1] == "3"
    assert cmd[cmd.index("--review-timeout") + 1] == "10000"


def test_settings_follow_project_defaults_and_overrides(tmp_path):
    project = load_project(_project(tmp_path, ["TASK-A"]))
    settings = settings_from_project(project, base_url="http://localhost:9/v1", model=None)
    assert settings.base_url == "http://localhost:9/v1"
    assert settings.model == RunSettings().model  # None means "not overridden"
    assert settings.output_cap == 32768 and settings.max_rework == 3


# --- the project loop ----------------------------------------------------------


def test_two_tasks_run_to_done_and_build_on_each_other(tmp_path):
    scripts = {
        "TASK-A": [{"write": {"src/task-a.py": "A = 1\n"}, **DONE}],
        "TASK-B": [{"write": {"src/task-b.py": "B = 1\n"}, **DONE}],
    }
    state, repo, _, launcher, _ = _run(tmp_path, ["TASK-A", "TASK-B"], scripts)
    assert state.status == "DONE"
    assert launcher.calls == ["TASK-A", "TASK-B"]
    log = _git(repo, "log", "--format=%s").splitlines()
    assert log[:4] == ["TASK-B DONE", "stage TASK-B", "TASK-A DONE", "stage TASK-A"]
    tracked = _git(repo, "ls-files").split()
    assert "tests/test_acceptance_task_a.py" in tracked and "tests/test_acceptance_task_b.py" in tracked
    assert "src/task-a.py" in tracked and "src/task-b.py" in tracked
    assert (tmp_path / "state" / "archive" / "poc-task-a-attempt1" / "agent" / "events.jsonl").exists()


def test_failed_attempt_is_discarded_and_restarted_from_checkpoint(tmp_path):
    scripts = {"TASK-A": [
        {"write": {"src/task-a.py": "BAD = 1\n", "src/junk.py": "junk\n"}, **FAILED},
        {"write": {"src/task-a.py": "GOOD = 1\n"}, **DONE},
    ]}
    state, repo, _, _, _ = _run(tmp_path, ["TASK-A"], scripts)
    assert state.status == "DONE"
    assert state.tasks["TASK-A"].attempts == 2
    assert (repo / "src" / "task-a.py").read_text(encoding="utf-8") == "GOOD = 1\n"
    assert not (repo / "src" / "junk.py").exists()  # the failed attempt's extra file is gone
    actions = [d["action"] for d in state.decisions]
    assert "AUTO_RESTART" in actions and actions[-1] == "PROJECT_DONE"


def test_exhausted_restart_budget_stops_the_project(tmp_path):
    scripts = {"TASK-A": [BLOCKED, BLOCKED, BLOCKED]}  # first run + 2 automatic restarts
    state, _, state_path, launcher, _ = _run(tmp_path, ["TASK-A", "TASK-B"], scripts)
    assert state.status == "STOPPED"
    assert state.tasks["TASK-A"].status == "BLOCKED"
    assert state.tasks["TASK-B"].status == "PENDING"  # never started
    assert launcher.calls == ["TASK-A", "TASK-A", "TASK-A"]
    critical = [d for d in state.decisions if d["category"] == "critical"]
    assert len(critical) == 1 and "review timeout" in state.stop_reason
    assert load_state(state_path, load_project(tmp_path / "project.json")).status == "STOPPED"


def test_runner_exit_without_terminal_event_is_a_failed_attempt(tmp_path):
    scripts = {"TASK-A": [{"events": [], "rc": 3}, DONE]}
    state, _, _, _, _ = _run(tmp_path, ["TASK-A"], scripts)
    assert state.status == "DONE"
    assert any("exited with code 3" in d["reason"] for d in state.decisions if d["action"] == "AUTO_RESTART")


def test_interruption_then_resume_continues_without_a_charged_restart(tmp_path):
    project_path = _project(tmp_path, ["TASK-A"])
    project = load_project(project_path)
    repo = _init_repo(tmp_path / "workspace")
    state_path = tmp_path / "state" / "project_state.json"
    archive = tmp_path / "state" / "archive"

    class Interrupt(Scripted):
        def __call__(self, cmd, cwd, log_path):
            super().__call__(cmd, cwd, log_path)  # the runner had started...
            raise KeyboardInterrupt  # ...when the operator stopped the driver

    with pytest.raises(KeyboardInterrupt):
        run_project(project, repo, state_path, settings_from_project(project),
                    archive_root=archive, launch=Interrupt({}), sleep=lambda s: None)
    saved = load_state(state_path, project)
    assert saved.tasks["TASK-A"].status == "RUNNING" and saved.tasks["TASK-A"].attempts == 1

    state = run_project(project, repo, state_path, settings_from_project(project),
                        archive_root=archive, launch=Scripted({}), sleep=lambda s: None)
    assert state.status == "DONE"
    assert state.tasks["TASK-A"].attempts == 2
    assert state.tasks["TASK-A"].auto_restarts == 0
    assert any(d["action"] == "RESUME" for d in state.decisions)


def test_resume_discards_a_dirty_interrupted_attempt(tmp_path):
    """The pilot case: the driver was stopped while the attempt had already changed the workspace."""
    project = load_project(_project(tmp_path, ["TASK-A"]))
    repo = _init_repo(tmp_path / "workspace")
    state_path = tmp_path / "state" / "project_state.json"
    archive = tmp_path / "state" / "archive"

    class InterruptAfterWriting(Scripted):
        def __call__(self, cmd, cwd, log_path):
            workdir = Path(cmd[cmd.index("--repo") + 1])
            (workdir / "src").mkdir(exist_ok=True)
            (workdir / "src" / "task-a.py").write_text("HALF DONE\n", encoding="utf-8")
            (workdir / "src" / "stray.py").write_text("stray\n", encoding="utf-8")
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_project(project, repo, state_path, settings_from_project(project),
                    archive_root=archive, launch=InterruptAfterWriting({}), sleep=lambda s: None)
    assert (repo / "src" / "task-a.py").exists()  # the workspace is dirty now

    scripts = {"TASK-A": [{"write": {"src/task-a.py": "GOOD = 1\n"}, **DONE}]}
    state = run_project(project, repo, state_path, settings_from_project(project),
                        archive_root=archive, launch=Scripted(scripts), sleep=lambda s: None)
    assert state.status == "DONE"
    assert (repo / "src" / "task-a.py").read_text(encoding="utf-8") == "GOOD = 1\n"
    assert not (repo / "src" / "stray.py").exists()


def test_live_attempt_is_reattached_not_restarted(tmp_path):
    """The pilot case: the driver stopped while a runner attempt was waiting for review."""
    project = load_project(_project(tmp_path, ["TASK-A"]))
    repo = _init_repo(tmp_path / "workspace")
    state_path = tmp_path / "state" / "project_state.json"
    archive = tmp_path / "state" / "archive"
    stage_task(project, "TASK-A", repo)
    checkpoint(repo, "stage TASK-A")
    state = new_state(project)
    mark_started(state, "TASK-A", "poc-task-a")
    save_state(state_path, state)
    # the live attempt: work in progress, runner state waiting for review, no terminal event yet
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "task-a.py").write_text("LIVE = 1\n", encoding="utf-8")
    agent = repo / ".agent"
    (agent / "state.json").write_text(
        json.dumps({"run_id": "poc-task-a", "status": "WAITING_FOR_REVIEW"}), encoding="utf-8"
    )
    (agent / "events.jsonl").write_text(json.dumps({"type": "WAITING_FOR_REVIEW"}) + "\n", encoding="utf-8")

    launcher = Scripted({"TASK-A": [{"events": [{"type": "RUN_COMPLETED", "final_status": "DONE", "reason": "approved"}]}]})
    result = run_project(project, repo, state_path, settings_from_project(project),
                         archive_root=archive, launch=launcher, sleep=lambda s: None)
    assert result.status == "DONE"
    assert result.tasks["TASK-A"].attempts == 1  # the same attempt, not a restart
    assert (repo / "src" / "task-a.py").read_text(encoding="utf-8") == "LIVE = 1\n"  # the live work was kept
    assert launcher.calls == ["TASK-A"]
    assert not any(d["action"] == "RESUME" for d in result.decisions)


def test_resume_of_a_finished_project_runs_nothing(tmp_path):
    state, repo, state_path, _, project = _run(tmp_path, ["TASK-A"], {})
    launcher = Scripted({})
    again = run_project(project, repo, state_path, settings_from_project(project),
                        archive_root=tmp_path / "state" / "archive", launch=launcher, sleep=lambda s: None)
    assert again.status == "DONE"
    assert launcher.calls == []


def test_dirty_workspace_is_refused_before_anything_runs(tmp_path):
    project = load_project(_project(tmp_path, ["TASK-A"]))
    repo = _init_repo(tmp_path / "workspace")
    (repo / "src").mkdir()
    (repo / "src" / "stray.py").write_text("stray\n", encoding="utf-8")
    launcher = Scripted({})
    with pytest.raises(ProjectError, match="not clean"):
        run_project(project, repo, tmp_path / "state" / "s.json", settings_from_project(project),
                    archive_root=tmp_path / "state" / "archive", launch=launcher, sleep=lambda s: None)
    assert launcher.calls == []


def _add_tracked(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"add {rel}")


def test_prune_keeps_only_kept_paths_and_runs_once(tmp_path):
    from local_agent.orchestrator_run import prune_workspace

    repo = _init_repo(tmp_path / "workspace")
    _add_tracked(repo, "legacy/old.py", "old\n")
    _add_tracked(repo, "src/__init__.py", "")
    keep = ("README.md", ".gitignore", "src/__init__.py")
    removed = prune_workspace(repo, keep)
    assert removed == ["legacy/old.py"]
    assert not (repo / "legacy" / "old.py").exists()
    assert (repo / "src" / "__init__.py").exists() and (repo / "README.md").exists()
    assert _git(repo, "log", "--format=%s").splitlines()[0].startswith("project baseline")
    head = _git(repo, "rev-parse", "HEAD")
    assert prune_workspace(repo, keep) == []  # nothing left to remove: no new commit
    assert _git(repo, "rev-parse", "HEAD") == head


def test_fresh_project_prunes_inherited_files_before_its_first_task(tmp_path):
    project = load_project(_project(tmp_path, ["TASK-A"]))
    repo = _init_repo(tmp_path / "workspace")
    _add_tracked(repo, "tests/test_acceptance.py", "def test_legacy():\n    assert False\n")
    _add_tracked(repo, "src/text_utils.py", "def normalize(x):\n    return x\n")
    _add_tracked(repo, "src/__init__.py", "")
    state_path = tmp_path / "state" / "project_state.json"
    scripts = {"TASK-A": [{"write": {"src/task-a.py": "A = 1\n"}, **DONE}]}
    state = run_project(project, repo, state_path, settings_from_project(project),
                        archive_root=tmp_path / "state" / "archive", launch=Scripted(scripts), sleep=lambda s: None)

    assert state.status == "DONE"
    tracked = _git(repo, "ls-files").split()
    assert "tests/test_acceptance.py" not in tracked and "src/text_utils.py" not in tracked
    assert "src/__init__.py" in tracked and "src/task-a.py" in tracked
    assert any(d["action"] == "PRUNE" for d in state.decisions)
    assert "project baseline" in _git(repo, "log", "--format=%s")


def test_prune_is_not_repeated_on_resume(tmp_path):
    project = load_project(_project(tmp_path, ["TASK-A"]))
    repo = _init_repo(tmp_path / "workspace")
    _add_tracked(repo, "legacy/old.py", "old\n")
    state_path = tmp_path / "state" / "project_state.json"
    run_project(project, repo, state_path, settings_from_project(project),
                archive_root=tmp_path / "state" / "archive", launch=Scripted({}), sleep=lambda s: None)
    log_before = _git(repo, "log", "--format=%s")
    again = run_project(project, repo, state_path, settings_from_project(project),
                        archive_root=tmp_path / "state" / "archive", launch=Scripted({}), sleep=lambda s: None)
    assert again.status == "DONE"
    assert _git(repo, "log", "--format=%s") == log_before


def test_prepare_resume_is_used_by_the_driver(tmp_path):
    # the driver turns an interrupted RUNNING task back into PENDING; the core does the same
    project = load_project(_project(tmp_path, ["TASK-A"]))
    from local_agent.orchestrator import mark_started, new_state
    state = new_state(project)
    mark_started(state, "TASK-A", "run")
    assert prepare_resume(state) == ["TASK-A"]

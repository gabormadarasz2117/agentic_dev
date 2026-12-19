import json
from pathlib import Path

import pytest

from local_agent.backend import MockBackend
from local_agent.protocol import EventLog, atomic_write_json, load_state, read_json
from local_agent.runner import Runner, RunnerConfig
from local_agent.tests.support import make_review, make_task_repo


class CountingBackend(MockBackend):
    """MockBackend that records the feedback it received for each call."""

    def __init__(self):
        self.calls = []

    def run_task(self, repo, task, feedback):
        self.calls.append(feedback)
        return super().run_task(repo, task, feedback)


class ScriptedRunner(Runner):
    """Runner whose reviewer is a scripted list of decisions (test seam, see docs/DECISIONS.md D-011)."""

    def __init__(self, *args, decisions, **kwargs):
        super().__init__(*args, **kwargs)
        self._decisions = list(decisions)

    def _wait_for_review(self):
        if not self._decisions:
            return None
        decision = self._decisions.pop(0)
        findings = []
        if decision == "CHANGES_REQUESTED":
            findings = [{"severity": "major", "file": "src/text_utils.py",
                         "finding": "scripted finding", "required_action": "fix it"}]
        return make_review(self.task["run_id"], self.task["task_id"], self.state["iteration"], decision, findings)


def _config(repo, **overrides):
    values = dict(repo_root=repo, review_timeout_s=0.0, poll_interval_s=0.0, test_timeout_s=120.0, max_rework_iterations=3, sandbox="host")
    values.update(overrides)
    return RunnerConfig(**values)


def _events(repo):
    return EventLog(Path(repo) / ".agent" / "events.jsonl").read()


def _types(repo):
    return [e["type"] for e in _events(repo)]


@pytest.fixture
def repo(tmp_path):
    return make_task_repo(tmp_path / "repo")


def test_dirty_working_tree_fails_the_run(repo):
    (repo / "stray.txt").write_text("unexpected\n", encoding="utf-8")
    status = Runner(_config(repo), MockBackend(), out=_Sink(), sleep=lambda s: None).run()
    assert status == "FAILED"
    assert "RUN_FAILED" in _types(repo)
    assert load_state(repo / ".agent" / "state.json")["status"] == "FAILED"


def test_missing_review_times_out_to_blocked(repo):
    status = Runner(_config(repo), MockBackend(), out=_Sink(), sleep=lambda s: None).run()
    assert status == "BLOCKED"
    types = _types(repo)
    assert "REVIEW_TIMEOUT" in types and types[-1] == "RUN_COMPLETED"
    assert types.index("TASK_COMPLETED") < types.index("WAITING_FOR_REVIEW") < types.index("REVIEW_TIMEOUT")


def test_invalid_review_is_rejected_and_not_processed(repo):
    (repo / ".agent" / "claude_review.json").write_text("{not json", encoding="utf-8")
    status = Runner(_config(repo), MockBackend(), out=_Sink(), sleep=lambda s: None).run()
    assert status == "BLOCKED"
    assert "REVIEW_REJECTED" in _types(repo)
    assert load_state(repo / ".agent" / "state.json")["processed_review_ids"] == []


def test_changes_then_approved_completes_the_run(repo):
    backend = CountingBackend()
    runner = ScriptedRunner(_config(repo), backend, out=_Sink(), sleep=lambda s: None,
                            decisions=["CHANGES_REQUESTED", "APPROVED"])
    assert runner.run() == "DONE"
    assert len(backend.calls) == 2
    assert backend.calls[0] is None and backend.calls[1]["decision"] == "CHANGES_REQUESTED"
    state = load_state(repo / ".agent" / "state.json")
    assert state["status"] == "DONE" and state["iteration"] == 2
    assert state["processed_review_ids"] == ["REVIEW-TASK-001-1", "REVIEW-TASK-001-2"]
    types = _types(repo)
    assert types.count("TASK_COMPLETED") == 2
    assert types.index("REWORK_STARTED") > types.index("REVIEW_RECEIVED")
    assert types[-1] == "RUN_COMPLETED" and _events(repo)[-1]["final_status"] == "DONE"


def test_rework_limit_blocks_the_run(repo):
    backend = CountingBackend()
    runner = ScriptedRunner(_config(repo, max_rework_iterations=2), backend, out=_Sink(),
                            sleep=lambda s: None, decisions=["CHANGES_REQUESTED"] * 5)
    assert runner.run() == "BLOCKED"
    assert len(backend.calls) == 3  # first attempt + 2 rework rounds
    last = _events(repo)[-1]
    assert last["final_status"] == "BLOCKED" and "max_rework_iterations" in last["reason"]


def test_interrupted_waiting_run_resumes_without_rerunning_backend(repo):
    class Interrupting(ScriptedRunner):
        def _wait_for_review(self):
            raise KeyboardInterrupt

    first_backend = CountingBackend()
    with pytest.raises(KeyboardInterrupt):
        Interrupting(_config(repo), first_backend, out=_Sink(), sleep=lambda s: None, decisions=[]).run()
    assert load_state(repo / ".agent" / "state.json")["status"] == "WAITING_FOR_REVIEW"

    second_backend = CountingBackend()
    resumed = ScriptedRunner(_config(repo), second_backend, out=_Sink(), sleep=lambda s: None,
                             decisions=["APPROVED"])
    assert resumed.run() == "DONE"
    assert len(first_backend.calls) == 1 and len(second_backend.calls) == 0
    assert "WAITING_FOR_REVIEW" in _types(repo)


def test_state_of_another_task_is_refused(repo):
    other = json.loads((repo / ".agent" / "current_task.json").read_text(encoding="utf-8"))
    other["run_id"] = "poc-other-run"
    (repo / ".agent" / "current_task.json").write_text(json.dumps(other), encoding="utf-8")
    Runner(_config(repo), MockBackend(), out=_Sink(), sleep=lambda s: None)  # constructing alone is fine
    state_path = repo / ".agent" / "state.json"
    state_path.write_text(json.dumps({**load_state_or_default(repo), "run_id": "poc-20261214-001"}), encoding="utf-8")
    from local_agent.runner import RunnerError
    runner = Runner(_config(repo), MockBackend(), out=_Sink(), sleep=lambda s: None)
    with pytest.raises(RunnerError, match="another run"):
        runner.run()


def load_state_or_default(repo):
    return {
        "schema_version": 1, "run_id": "x", "current_task_id": "TASK-001", "status": "RUNNING",
        "iteration": 1, "last_event_id": 0, "processed_review_ids": [], "feedback": None,
        "updated_at": "2026-01-01T00:00:00Z",
    }


def test_protected_task_path_is_rejected(repo):
    task = json.loads((repo / ".agent" / "current_task.json").read_text(encoding="utf-8"))
    task["allowed_paths"] = ["tests/test_acceptance.py"]
    (repo / ".agent" / "current_task.json").write_text(json.dumps(task), encoding="utf-8")
    from local_agent.runner import RunnerError
    with pytest.raises(RunnerError, match="protected"):
        Runner(_config(repo), MockBackend(), out=_Sink()).run()


class _Sink:
    """Collects stdout event lines for assertions."""

    def __init__(self):
        self.lines = []

    def write(self, text):
        self.lines.append(text)

    def flush(self):
        return None


def test_reused_review_id_is_reported(repo):
    findings = [{"severity": "major", "file": "src/text_utils.py", "finding": "f", "required_action": "a"}]

    class ReusingRunner(Runner):
        """After every attempt the reviewer 'forgets' to change the review_id."""

        def _attempt(self):
            super()._attempt()
            review = make_review(self.task["run_id"], self.task["task_id"], self.state["iteration"],
                                 "CHANGES_REQUESTED", findings, review_id="REVIEW-DUP")
            atomic_write_json(self.review_path, review)

    runner = ReusingRunner(_config(repo), MockBackend(), out=_Sink(), sleep=lambda s: None)
    assert runner.run() == "BLOCKED"
    types_and_reasons = [(e["type"], e.get("reason", "")) for e in _events(repo)]
    assert ("REVIEW_REJECTED", "review_id REVIEW-DUP was already used; use a new review_id") in types_and_reasons
    assert load_state(repo / ".agent" / "state.json")["processed_review_ids"] == ["REVIEW-DUP"]


def test_review_for_wrong_iteration_is_rejected(repo):
    (repo / ".agent" / "claude_review.json").write_text(
        json.dumps(make_review("poc-20261214-001", "TASK-001", 7, "APPROVED")), encoding="utf-8"
    )
    status = Runner(_config(repo), MockBackend(), out=_Sink(), sleep=lambda s: None).run()
    assert status == "BLOCKED"
    assert any(e["type"] == "REVIEW_REJECTED" and "does not match" in e["reason"] for e in _events(repo))


def test_resume_from_rework_requested_reruns_backend_with_feedback(repo):
    # Simulate a crash right after the rework decision was persisted.
    state = load_state(repo / ".agent" / "state.json") if (repo / ".agent" / "state.json").exists() else None
    assert state is None
    seed = Runner(_config(repo), MockBackend(), out=_Sink(), sleep=lambda s: None)
    seed.task = seed._load_task()
    seed._init_state()
    seed.state["status"] = "REWORK_REQUESTED"
    seed.state["iteration"] = 2
    seed.state["feedback"] = make_review("poc-20261214-001", "TASK-001", 1, "CHANGES_REQUESTED",
                                         [{"severity": "major", "file": "src/text_utils.py", "finding": "f", "required_action": "a"}])
    seed._save()
    backend = CountingBackend()
    runner = ScriptedRunner(_config(repo), backend, out=_Sink(), sleep=lambda s: None, decisions=["APPROVED"])
    assert runner.run() == "DONE"
    assert len(backend.calls) == 1 and backend.calls[0] is not None
    assert "REWORK_STARTED" in _types(repo)


def test_agent_writing_review_file_blocks_the_run(repo):
    class TamperingBackend(MockBackend):
        """Tries to self-approve by writing the reviewer's file."""

        def run_task(self, repo_path, task, feedback):
            report = super().run_task(repo_path, task, feedback)
            atomic_write_json(repo_path / ".agent" / "claude_review.json",
                              make_review(task["run_id"], task["task_id"], 1, "APPROVED"))
            return report

    status = Runner(_config(repo), TamperingBackend(), out=_Sink(), sleep=lambda s: None).run()
    assert status == "BLOCKED"
    types = _types(repo)
    assert "RUNTIME_TAMPER" in types and "REVIEW_RECEIVED" not in types and "TASK_COMPLETED" not in types
    assert _events(repo)[-1]["final_status"] == "BLOCKED"


class StepsBackend(MockBackend):
    """MockBackend that reports an LLM step count, like OpenAICompatibleBackend does."""

    def run_task(self, repo_path, task, feedback):
        report = super().run_task(repo_path, task, feedback)
        report["steps"] = 7
        return report


def test_llm_steps_and_backend_duration_are_persisted(repo):
    runner = ScriptedRunner(_config(repo), StepsBackend(), out=_Sink(), sleep=lambda s: None,
                            decisions=["APPROVED"])
    assert runner.run() == "DONE"
    completed = [e for e in _events(repo) if e["type"] == "TASK_COMPLETED"][0]
    assert completed["llm_steps"] == 7
    assert completed["backend_duration_s"] >= 0
    report = read_json(repo / ".agent" / "local_report.json")
    assert report["llm_steps"] == 7 and "backend_duration_s" in report


class _RecordingBackend(CountingBackend):
    """Records whether a file left behind by an interrupted attempt is visible when the attempt starts."""

    def __init__(self, repo, leftover):
        super().__init__()
        self.repo = Path(repo)
        self.leftover = leftover
        self.leftover_seen = None

    def run_task(self, repo, task, feedback):
        self.leftover_seen = (self.repo / self.leftover).exists()
        return super().run_task(repo, task, feedback)


class _JunkBackend(MockBackend):
    """Writes a junk file into the workspace, then is interrupted (SIGINT during the LLM call)."""

    def __init__(self, junk_only_on_rework=False):
        self.junk_only_on_rework = junk_only_on_rework

    def run_task(self, repo, task, feedback):
        if self.junk_only_on_rework and feedback is None:
            return super().run_task(repo, task, feedback)
        (Path(repo) / "junk.txt").write_text("half-written by an interrupted attempt\n", encoding="utf-8")
        raise KeyboardInterrupt


def test_running_resume_resets_workspace_to_attempt_base(repo):
    with pytest.raises(KeyboardInterrupt):
        Runner(_config(repo), _JunkBackend(), out=_Sink(), sleep=lambda s: None).run()
    assert (repo / "junk.txt").exists()
    assert load_state(repo / ".agent" / "state.json")["status"] == "RUNNING"

    recorder = _RecordingBackend(repo, "junk.txt")
    resumed = ScriptedRunner(_config(repo), recorder, out=_Sink(), sleep=lambda s: None, decisions=["APPROVED"])
    resumed.run()

    assert recorder.leftover_seen is False
    assert not (repo / "junk.txt").exists()
    resume_event = [e for e in _events(repo) if e["type"] == "TASK_STARTED" and e.get("resumed")][-1]
    assert resume_event["workspace_reset"] == ["junk.txt"]


def test_rework_resume_keeps_previous_attempt_work(repo):
    with pytest.raises(KeyboardInterrupt):
        ScriptedRunner(_config(repo), _JunkBackend(junk_only_on_rework=True), out=_Sink(),
                       sleep=lambda s: None, decisions=["CHANGES_REQUESTED"]).run()
    state = load_state(repo / ".agent" / "state.json")
    assert state["status"] == "RUNNING" and state["iteration"] == 2
    assert (repo / "tests" / "test_text_utils.py").exists()  # attempt 1's work
    assert (repo / "junk.txt").exists()

    recorder = _RecordingBackend(repo, "junk.txt")
    resumed = ScriptedRunner(_config(repo), recorder, out=_Sink(), sleep=lambda s: None, decisions=["APPROVED"])
    resumed.run()

    assert recorder.leftover_seen is False
    assert (repo / "tests" / "test_text_utils.py").exists()


@pytest.mark.parametrize(
    "output, expected",
    [
        ("....\n14 passed in 0.36s\n", (14, 0, 0)),
        ("F..\n1 failed, 13 passed in 2.10s\n", (13, 1, 0)),
        ("2 failed, 6 passed, 1 error in 3.00s", (6, 2, 1)),
        ("no tests ran in 0.12s", (0, 0, 0)),
    ],
)
def test_parse_pytest_counts_reads_the_final_summary_line(output, expected):
    from local_agent.runner import parse_pytest_counts

    counts = parse_pytest_counts(output)
    assert (counts["passed"], counts["failed"], counts["errors"]) == expected


def test_parse_pytest_counts_returns_none_without_a_summary_line():
    from local_agent.runner import parse_pytest_counts

    assert parse_pytest_counts("collected 3 items\nno idea what happened") is None


def test_claimed_counts_are_compared_with_the_measured_result():
    from local_agent.runner import claimed_passed_counts

    assert claimed_passed_counts("full suite passes (6 passed) and 14 tests passed") == [6, 14]


class _ClaimingBackend(MockBackend):
    """Returns a summary that claims a test count the runner cannot have measured."""

    def run_task(self, repo, task, feedback):
        report = super().run_task(repo, task, feedback)
        report["summary"] = "Implemented it; the full suite is green (999 passed)."
        return report


def test_report_records_measured_counts_and_flags_a_wrong_claim(repo):
    ScriptedRunner(_config(repo), _ClaimingBackend(), out=_Sink(), sleep=lambda s: None,
                   decisions=["APPROVED"]).run()

    report = json.loads((repo / ".agent" / "local_report.json").read_text(encoding="utf-8"))
    assert isinstance(report["measured_tests"]["passed"], int)
    assert report["report_claim_mismatch"] == [999]
    completed = [e for e in _events(repo) if e["type"] == "TASK_COMPLETED"][-1]
    assert completed["report_claim_mismatch"] == [999]
    assert completed["measured_tests"]["passed"] == report["measured_tests"]["passed"]


def test_ctrl_c_exits_with_130_and_a_resume_hint(repo, monkeypatch, capsys):
    from local_agent import runner as runner_module

    def interrupted(self):
        raise KeyboardInterrupt

    monkeypatch.setattr(runner_module.Runner, "run", interrupted)
    code = runner_module.main(["--repo", str(repo), "--backend", "mock",
                               "--sandbox", "host", "--allow-host-sandbox"])
    assert code == 130
    err = capsys.readouterr().err
    assert "interrupted" in err and "resume" in err
    assert "Traceback" not in err


def test_default_rework_limit_is_three():
    """D-044 (módosítva 2026-12-18): the rework limit is 3 and must not drift through a default."""
    import dataclasses

    default = {f.name: f.default for f in dataclasses.fields(RunnerConfig)}["max_rework_iterations"]
    assert default == 3

import os
from pathlib import Path

import pytest

from local_agent.sandbox import (
    SANDBOX_IMAGE,
    copy_workspace,
    docker_pytest_command,
    run_sandboxed_pytest,
    sandbox_available,
)
from local_agent.workspace import WorkspaceError

requires_docker = pytest.mark.skipif(
    not sandbox_available(), reason="docker or the sandbox image is not available"
)


def _tree(root: Path) -> None:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / ".agent").mkdir()
    (root / ".git").mkdir()
    (root / "src" / "a.py").write_text("A = 1\n", encoding="utf-8")
    (root / "tests" / "test_acceptance.py").write_text("def test_x():\n    assert False\n", encoding="utf-8")
    (root / "tests" / "test_visible.py").write_text("def test_v():\n    assert True\n", encoding="utf-8")
    (root / ".agent" / "state.json").write_text("{}", encoding="utf-8")
    (root / ".git" / "config").write_text("[core]\n", encoding="utf-8")


def test_copy_workspace_omits_excluded_runtime_and_git(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _tree(repo)
    dest = tmp_path / "copy"
    copy_workspace(repo, dest, exclude=("tests/test_acceptance.py",))
    assert (dest / "src" / "a.py").is_file()
    assert (dest / "tests" / "test_visible.py").is_file()
    assert not (dest / "tests" / "test_acceptance.py").exists()
    assert not (dest / ".agent").exists()
    assert not (dest / ".git").exists()


def test_copy_workspace_keeps_acceptance_when_not_excluded(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _tree(repo)
    dest = tmp_path / "copy"
    copy_workspace(repo, dest)
    assert (dest / "tests" / "test_acceptance.py").is_file()


def test_docker_command_is_locked_down(tmp_path):
    cmd = docker_pytest_command(tmp_path, "name-1", SANDBOX_IMAGE, ["tests"])
    assert cmd[:2] == ["docker", "run"]
    assert cmd[cmd.index("--network") + 1] == "none"
    assert cmd[cmd.index("--cap-drop") + 1] == "ALL"
    assert "no-new-privileges" in cmd
    assert cmd[cmd.index("--user") + 1] == f"{os.getuid()}:{os.getgid()}"
    assert "--privileged" not in cmd
    assert "--network=host" not in cmd
    assert f"{tmp_path}:/work" in cmd
    assert cmd[-1] == "tests"


def test_unknown_sandbox_mode_is_rejected(tmp_path):
    with pytest.raises(WorkspaceError, match="unknown sandbox mode"):
        run_sandboxed_pytest(tmp_path, mode="vm")


def test_missing_sandbox_image_fails_closed(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    with pytest.raises(WorkspaceError):
        run_sandboxed_pytest(tmp_path, mode="docker", image="agentic-sandbox:does-not-exist")


@requires_docker
def test_sandbox_runs_tests_and_isolates_network_and_host_home(tmp_path):
    (tmp_path / "tests").mkdir()
    host_home = os.path.expanduser("~")
    (tmp_path / "tests" / "test_isolation.py").write_text(
        "import os, socket\n"
        "def _connects(host, port):\n"
        "    s = socket.socket(); s.settimeout(3)\n"
        "    try:\n"
        "        s.connect((host, port)); return True\n"
        "    except OSError:\n"
        "        return False\n"
        "    finally:\n"
        "        s.close()\n"
        "def test_no_host_llm():\n"
        "    assert not _connects('127.0.0.1', 8080)\n"
        "def test_no_internet():\n"
        "    assert not _connects('1.1.1.1', 443)\n"
        f"def test_host_home_invisible():\n    assert not os.path.exists({host_home!r})\n",
        encoding="utf-8",
    )
    code, output = run_sandboxed_pytest(tmp_path, mode="docker")
    assert code == 0, output


@requires_docker
def test_acceptance_hidden_during_attempt_and_present_at_gate(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_acceptance.py").write_text("def test_hidden():\n    assert False\n", encoding="utf-8")
    (tmp_path / "tests" / "test_probe.py").write_text(
        "import os\n"
        "def test_acceptance_not_visible_to_attempt():\n"
        "    assert not os.path.exists('tests/test_acceptance.py')\n",
        encoding="utf-8",
    )
    code, output = run_sandboxed_pytest(tmp_path, mode="docker", ignore=("tests/test_acceptance.py",))
    assert code == 0, output
    gate_code, gate_output = run_sandboxed_pytest(tmp_path, mode="docker")
    assert gate_code == 1 and "test_hidden" in gate_output

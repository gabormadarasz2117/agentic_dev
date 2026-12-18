import pytest

from local_agent.tests.support import init_repo
from local_agent.workspace import (
    WorkspaceError,
    failed_tests,
    git_changed_files,
    git_diff_text,
    is_forbidden,
    is_hidden_from_agent,
    normalize_rel,
    resolve_inside,
    scope_violations,
    tail,
)


@pytest.mark.parametrize("bad", ["../etc/passwd", "/etc/passwd", "a/../../b", "", "."])
def test_unsafe_paths_rejected(bad, tmp_path):
    with pytest.raises(WorkspaceError):
        resolve_inside(tmp_path, bad)


def test_normalize_rel_canonicalizes(tmp_path):
    assert normalize_rel("./src//text_utils.py") == "src/text_utils.py"
    assert resolve_inside(tmp_path, "src/x.py") == (tmp_path / "src" / "x.py").resolve()


def test_symlink_escape_is_rejected(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(WorkspaceError, match="escapes"):
        resolve_inside(repo, "link/file.txt")


@pytest.mark.parametrize(
    "path, forbidden",
    [
        ("tests/test_acceptance.py", True),
        (".agent/state.json", True),
        ("local_agent/runner.py", True),
        (".git/config", True),
        ("src/text_utils.py", False),
        ("tests/test_text_utils.py", False),
        ("tests/test_acceptance.py.bak", False),
    ],
)
def test_is_forbidden(path, forbidden):
    assert is_forbidden(path) is forbidden


def test_scope_violations_flags_unallowed_and_protected():
    changed = ["src/text_utils.py", "README.md", "tests/test_acceptance.py", "tests/test_text_utils.py"]
    allowed = ["src/text_utils.py", "tests/test_text_utils.py", "tests/test_acceptance.py"]
    assert scope_violations(changed, allowed) == ["README.md", "tests/test_acceptance.py"]


def test_git_changed_files_reports_modified_and_untracked(tmp_path):
    (tmp_path / "a.txt").write_text("one\n", encoding="utf-8")
    (tmp_path / "gone.txt").write_text("bye\n", encoding="utf-8")
    init_repo(tmp_path)
    (tmp_path / "a.txt").write_text("two\n", encoding="utf-8")
    (tmp_path / "gone.txt").unlink()
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "new.txt").write_text("new\n", encoding="utf-8")
    assert git_changed_files(tmp_path) == ["a.txt", "gone.txt", "sub/new.txt"]


def test_git_diff_text_includes_untracked_content(tmp_path):
    (tmp_path / "a.txt").write_text("one\n", encoding="utf-8")
    init_repo(tmp_path)
    (tmp_path / "fresh.txt").write_text("hello world\n", encoding="utf-8")
    text = git_diff_text(tmp_path, ["fresh.txt"])
    assert "=== NEW FILE (untracked): fresh.txt ===" in text
    assert "hello world" in text


def test_failed_tests_parses_short_summary():
    output = (
        "FAILED tests/test_acceptance.py::test_x[alpha] - AssertionError: boom\n"
        "FAILED tests/test_text_utils.py::test_y\n"
        "1 failed, 1 passed\n"
    )
    assert failed_tests(output) == ["tests/test_acceptance.py::test_x[alpha]", "tests/test_text_utils.py::test_y"]


def test_tail_truncates_from_the_start():
    text = "x" * 100 + "END"
    result = tail(text, limit=10)
    assert result.endswith("END") and result.startswith("...[truncated]")
    assert tail("short", limit=10) == "short"


def test_git_diff_text_never_reads_through_symlink_outside_repo(tmp_path):
    secret_dir = tmp_path / "outside"
    secret_dir.mkdir()
    (secret_dir / "secret.txt").write_text("TOP SECRET\n", encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("one\n", encoding="utf-8")
    init_repo(repo)
    (repo / "leak.txt").symlink_to(secret_dir / "secret.txt")
    text = git_diff_text(repo, ["leak.txt"])
    assert "TOP SECRET" not in text
    assert "SKIPPED (outside repository): leak.txt" in text


def test_is_hidden_from_agent_normalizes_paths():
    assert is_hidden_from_agent("tests/test_acceptance.py")
    assert is_hidden_from_agent("./tests/test_acceptance.py")
    assert not is_hidden_from_agent("tests/test_text_utils.py")


def test_restore_tree_reverts_changes_and_keeps_runtime_files(tmp_path):
    from local_agent.workspace import restore_tree, snapshot_tree

    (tmp_path / "a.txt").write_text("one\n", encoding="utf-8")
    (tmp_path / "gone.txt").write_text("bye\n", encoding="utf-8")
    init_repo(tmp_path)
    base = snapshot_tree(tmp_path)

    (tmp_path / "a.txt").write_text("two\n", encoding="utf-8")
    (tmp_path / "gone.txt").unlink()
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "new.txt").write_text("new\n", encoding="utf-8")
    (tmp_path / ".agent").mkdir(exist_ok=True)
    (tmp_path / ".agent" / "claude_review.json").write_text("{}", encoding="utf-8")

    removed = restore_tree(tmp_path, base)

    assert removed == ["a.txt", "gone.txt", "sub/new.txt"]
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert (tmp_path / "gone.txt").read_text(encoding="utf-8") == "bye\n"
    assert not (tmp_path / "sub" / "new.txt").exists()
    assert (tmp_path / ".agent" / "claude_review.json").exists()
    assert snapshot_tree(tmp_path) == base


def test_snapshot_leaves_the_real_index_untouched(tmp_path):
    import subprocess
    from local_agent.workspace import snapshot_tree

    (tmp_path / "a.txt").write_text("one\n", encoding="utf-8")
    init_repo(tmp_path)
    (tmp_path / "a.txt").write_text("two\n", encoding="utf-8")
    (tmp_path / "new.txt").write_text("x\n", encoding="utf-8")

    def status():
        return subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                              cwd=tmp_path, capture_output=True, text=True, check=True).stdout

    before = status()
    snapshot_tree(tmp_path)
    assert status() == before
    staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=tmp_path,
                            capture_output=True, text=True, check=True).stdout
    assert staged == ""


def test_restore_tree_on_unchanged_tree_is_a_noop(tmp_path):
    from local_agent.workspace import restore_tree, snapshot_tree

    (tmp_path / "a.txt").write_text("one\n", encoding="utf-8")
    init_repo(tmp_path)
    base = snapshot_tree(tmp_path)
    assert restore_tree(tmp_path, base) == []

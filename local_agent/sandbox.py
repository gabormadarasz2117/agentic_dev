"""Docker sandbox for running test code produced by the local agent (docs/DECISIONS.md D-032, D-033).

Tests run in a container with no network, no Linux capabilities, a non-root user and
memory/process limits. The container only sees a *copy* of the repository, so
agent-written code cannot modify the real checkout. During an implementation attempt
the copy also omits the reviewer-owned acceptance tests, so they are not on disk where
the agent's code can read them (D-033).

Modes: "docker" (default, fail-closed) and "host" (only for the harness's own tests).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Sequence

from local_agent.workspace import PYTEST_ARGS, WorkspaceError, normalize_rel, run_pytest

SANDBOX_IMAGE = "agentic-sandbox:py312"
SANDBOX_MODES = ("docker", "host")
COPY_EXCLUDE_NAMES = frozenset({".git", ".agent", "__pycache__", ".pytest_cache"})
DOCKER_CHECK_TIMEOUT_S = 30.0


def check_docker_available(image: str = SANDBOX_IMAGE) -> None:
    """Raise WorkspaceError unless docker is usable and the sandbox image exists."""
    try:
        proc = subprocess.run(
            ["docker", "image", "inspect", image],
            capture_output=True,
            text=True,
            timeout=DOCKER_CHECK_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WorkspaceError(f"docker is not available: {exc}") from exc
    if proc.returncode != 0:
        raise WorkspaceError(f"sandbox image {image!r} not found; build it from sandbox/Dockerfile")


def sandbox_available(image: str = SANDBOX_IMAGE) -> bool:
    """True when docker and the sandbox image are usable (used to skip docker-only tests)."""
    try:
        check_docker_available(image)
    except WorkspaceError:
        return False
    return True


def copy_workspace(repo: Path, dest: Path, exclude: Sequence[str] = ()) -> None:
    """Copy repo to dest without .git, runtime state, caches and the excluded relative paths."""
    repo = Path(repo).resolve()
    excluded = {normalize_rel(p) for p in exclude}

    def ignore(directory: str, names: list[str]) -> list[str]:
        base = Path(directory).resolve().relative_to(repo)
        skipped: list[str] = []
        for name in names:
            rel = (base / name).as_posix()
            if name in COPY_EXCLUDE_NAMES or rel in excluded:
                skipped.append(name)
        return skipped

    shutil.copytree(repo, dest, ignore=ignore, symlinks=True)


def docker_pytest_command(
    workdir: Path, name: str, image: str, targets: Sequence[str]
) -> list[str]:
    """Build the locked-down `docker run` command that runs pytest on workdir."""
    uid, gid = os.getuid(), os.getgid()
    return [
        "docker", "run", "--rm", "--name", name,
        "--network", "none",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", f"{uid}:{gid}",
        "--memory", "1g",
        "--pids-limit", "256",
        "--cpus", "2",
        "--tmpfs", "/tmp:rw,size=256m",
        "-e", "HOME=/tmp",
        "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-v", f"{workdir}:/work",
        "-w", "/work",
        image,
        "python", "-m", "pytest", *PYTEST_ARGS, *targets,
    ]


def run_sandboxed_pytest(
    repo: Path,
    *,
    mode: str = "docker",
    targets: Sequence[str] | None = None,
    ignore: Sequence[str] = (),
    timeout_s: float = 120.0,
    image: str = SANDBOX_IMAGE,
) -> tuple[int, str]:
    """Run pytest on the repo in the chosen mode. Returns (exit_code, combined output).

    `ignore` paths are left out of the copy (docker mode) or passed as --ignore (host mode).
    An empty `ignore` is the review gate: every test, including acceptance, runs.
    """
    if mode == "host":
        return run_pytest(Path(repo), targets=list(targets or []), timeout_s=timeout_s, ignore=tuple(ignore))
    if mode != "docker":
        raise WorkspaceError(f"unknown sandbox mode: {mode!r}")
    check_docker_available(image)
    with tempfile.TemporaryDirectory(prefix="sandbox-") as tmp:
        workdir = Path(tmp) / "ws"
        copy_workspace(Path(repo), workdir, exclude=ignore)
        name = f"agentic-sb-{uuid.uuid4().hex[:12]}"
        cmd = docker_pytest_command(workdir, name, image, list(targets or []))
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True, check=False)
            return 124, f"sandboxed pytest timed out after {timeout_s} seconds"
        except OSError as exc:
            raise WorkspaceError(f"could not start docker: {exc}") from exc
    return proc.returncode, proc.stdout + proc.stderr

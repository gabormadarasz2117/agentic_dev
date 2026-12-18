"""Run the repeated-run matrix sequentially (PROTOCOL.md): every task x every run number.

Usage: python3 experiments/run_matrix.py [task-002 task-003 ...]
Resumable: a run whose result JSON already exists is skipped. Each run:
  setup clone -> runner (detached, stdout to a log) -> review on every WAITING_FOR_REVIEW
  -> collect metrics -> keep events/report copies in experiments/results -> delete the clone.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

MAIN = Path(__file__).resolve().parent.parent
RES = MAIN / "experiments" / "results"
TASKS = sys.argv[1:] or ["task-002", "task-003", "task-004", "task-005"]
RUNS = [1, 2, 3]
TERMINAL = {"DONE", "BLOCKED", "FAILED"}
RUNNER = ["python3", "-m", "local_agent.runner", "--backend", "openai",
          "--base-url", "http://localhost:8080/v1", "--model", "qwen4-35b-a3b-balanced",
          "--review-timeout", "3600", "--poll-interval", "1", "--llm-timeout", "500",
          "--max-tokens", "4096", "--max-steps", "40", "--max-rework", "2", "--sandbox", "docker",
          "--repo", "."]
RUN_DEADLINE_S = 4 * 3600
LOG = MAIN.parent / "experiment-matrix.log"


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def state(clone: Path) -> dict:
    try:
        return json.loads((clone / ".agent" / "state.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def run_one(task: str, n: int) -> None:
    label = f"r{n}"
    result = RES / f"{task}-{label}.json"
    if result.exists():
        log(f"skip {task} {label} (result exists)")
        return
    clone = Path(subprocess.run(["bash", str(MAIN / "experiments" / "setup_run.sh"), task, str(n)],
                                capture_output=True, text=True, check=True).stdout.strip())
    (clone / ".agent" / "logs").mkdir(parents=True, exist_ok=True)
    out = (clone / ".agent" / "logs" / "matrix_run.out").open("w", encoding="utf-8")
    log(f"start {task} {label} clone={clone.name}")
    proc = subprocess.Popen(RUNNER, cwd=clone, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    deadline = time.time() + RUN_DEADLINE_S
    reviewed: set[int] = set()
    while True:
        st = state(clone)
        status = st.get("status", "NO_STATE")
        if status == "WAITING_FOR_REVIEW" and st.get("iteration") not in reviewed:
            iteration = st["iteration"]
            reviewed.add(iteration)
            rev = subprocess.run(["python3", str(MAIN / "experiments" / "review.py"), str(clone), label],
                                 capture_output=True, text=True)
            log(f"review {task} {label} i{iteration}: {rev.stdout.strip() or rev.stderr.strip()[-300:]}")
        if status in TERMINAL and proc.poll() is not None:
            break
        if proc.poll() is not None:
            log(f"runner exited early ({proc.returncode}) with status {status} for {task} {label}")
            break
        if time.time() > deadline:
            proc.kill()
            log(f"deadline reached for {task} {label}; runner killed")
            break
        time.sleep(2)
    out.close()
    final = state(clone).get("status")
    log(f"end {task} {label} status={final}")
    collect = subprocess.run(["python3", str(MAIN / "experiments" / "collect.py"), str(clone), label],
                             capture_output=True, text=True)
    if collect.returncode != 0:
        log(f"collect failed for {task} {label}: {collect.stderr.strip()[-300:]}")
        return
    log(f"result {task} {label}: {collect.stdout.strip()}")
    for name in ("events.jsonl", "local_report.json"):
        src = clone / ".agent" / name
        if src.exists():
            (RES / f"{task}-{label}.{name}").write_bytes(src.read_bytes())
    subprocess.run(["rm", "-rf", str(clone)], check=True)


def main() -> None:
    RES.mkdir(parents=True, exist_ok=True)
    for task in TASKS:
        for n in RUNS:
            run_one(task, n)
    log("matrix finished")


if __name__ == "__main__":
    main()

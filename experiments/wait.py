"""Poll a runner clone until it needs a review, finishes, or the timeout expires.

Usage: python3 experiments/wait.py <clone> [timeout_s]
Prints the status and the last event; exits 0 in all cases (the caller reads the output).
"""
import json
import sys
import time
from pathlib import Path

TERMINAL = {"DONE", "BLOCKED", "FAILED"}


def status(clone: Path) -> str:
    try:
        return json.loads((clone / ".agent" / "state.json").read_text(encoding="utf-8"))["status"]
    except (OSError, json.JSONDecodeError, KeyError):
        return "NO_STATE"


def main() -> None:
    clone = Path(sys.argv[1])
    timeout = float(sys.argv[2]) if len(sys.argv) > 2 else 200.0
    deadline = time.time() + timeout
    while True:
        st = status(clone)
        if st in TERMINAL or st == "WAITING_FOR_REVIEW":
            break
        if time.time() > deadline:
            break
        time.sleep(2)
    last = ""
    events = clone / ".agent" / "events.jsonl"
    if events.exists():
        lines = events.read_text(encoding="utf-8").strip().splitlines()
        last = lines[-1] if lines else ""
    print(json.dumps({"status": status(clone), "last_event": json.loads(last) if last else None}))


if __name__ == "__main__":
    main()

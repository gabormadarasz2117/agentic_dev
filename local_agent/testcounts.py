"""Parse pytest output into measured counts and compare the model's claims (D-042, D-045).

Shared by the runner and the factory evidence, so neither imports the other.
"""

import re
from typing import Any


# --- measured test outcome (D-042) -----------------------------------------------------------
# The model's summary is free text and has repeatedly miscounted tests. The runner therefore
# parses pytest's own summary line and records it next to the model's claim.

_PYTEST_TIMING_LINE = re.compile(r"\bin \d+(?:\.\d+)?s\b|\bno tests ran\b")
_PYTEST_OUTCOME = re.compile(r"(\d+) (passed|failed|errors?|skipped)\b")
_CLAIMED_PASSED = re.compile(r"(\d+)\s+(?:tests?\s+)?passed\b", re.IGNORECASE)


def parse_pytest_counts(output: str) -> dict[str, Any] | None:
    """Return the counts from pytest's final summary line, or None if no summary line is present."""
    lines = [line for line in output.splitlines() if _PYTEST_TIMING_LINE.search(line)]
    if not lines:
        return None
    line = lines[-1].strip()
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    for number, kind in _PYTEST_OUTCOME.findall(line):
        key = "errors" if kind.startswith("error") else kind
        counts[key] = int(number)
    return {**counts, "line": line}


def claimed_passed_counts(summary: str) -> list[int]:
    """Numbers the model's free-text summary claims were 'passed'."""
    return [int(number) for number in _CLAIMED_PASSED.findall(summary)]

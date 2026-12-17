"""Order-preserving deduplication for the agentic workflow PoC (TASK-005)."""

from typing import Any, Iterable


def dedupe_stable(items: Iterable[Any]) -> list[Any]:
    """Return items in original order with later duplicates (by ==) removed.

    TODO: not implemented yet. See task-005.md for the specification.
    """
    raise NotImplementedError("TODO: implement dedupe_stable (TASK-005)")

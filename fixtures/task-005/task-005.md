# TASK-005 – dedupe_stable

## Goal
Implement `dedupe_stable(items: Iterable[Any]) -> list[Any]` in `src/dedupe.py`.

## Specification
1. The function returns a new list. It contains the items of `items` in their original order, with every item removed whose equal item already appeared earlier. The first occurrence is kept.
2. Two items are duplicates if and only if `a == b` is true (Python equality). No other rule applies.
3. Items may be unhashable. Lists and dicts, nested arbitrarily and containing any values, must be accepted and must not raise. Their equality is Python `==`.
4. The input is not modified. An empty iterable returns `[]`. The argument may be any iterable, including a generator.
5. Performance: 100 000 items, where about half are distinct unhashable lists and the rest are distinct ints, must be deduplicated within 2 seconds on the reviewer's machine.

## Acceptance criteria
- `tests/test_acceptance.py` passes completely. This file is owned by the reviewer and must not be edited.
- The full test suite passes.
- `git diff --check` reports no whitespace errors.

## Allowed files
- `src/dedupe.py`
- `tests/test_dedupe.py` (new unit tests, expected)

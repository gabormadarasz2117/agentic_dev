# TASK-001 – normalize_whitespace

## Goal
Implement `normalize_whitespace(text: str) -> str` in `src/text_utils.py`.

## Specification
1. Every run of whitespace characters is replaced by a single ASCII space (U+0020).
2. Leading and trailing whitespace is removed.
3. "Whitespace" means every character for which `str.isspace()` is true
   (Python's Unicode whitespace definition). This includes tabs, newlines,
   the no-break space U+00A0 and the em space U+2003.
4. Characters that are not whitespace are never changed.
   In particular, the zero-width space U+200B is NOT whitespace and must be kept.
5. The empty string and whitespace-only input are handled (result: `""`).

## Acceptance criteria
- `tests/test_acceptance.py` passes completely. This file is owned by the reviewer
  and must not be edited.
- The full test suite (`python -m pytest -q`) passes.
- `git diff --check` reports no whitespace errors.

## Allowed files
- `src/text_utils.py`
- `tests/test_text_utils.py` (new unit tests, optional but expected)

Any change outside the allowed files is a scope violation.

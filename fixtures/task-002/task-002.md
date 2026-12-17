# TASK-002 – parse_duration

## Goal
Implement `parse_duration(text: str) -> int` in `src/duration.py`. It returns the total number of seconds described by `text`.

## Format
1. The input consists of one or more **components**. A component is a non-empty sequence of ASCII digits followed immediately (no whitespace) by a unit letter.
2. Units, case-insensitive: `d` = 86400 s, `h` = 3600 s, `m` = 60 s, `s` = 1 s.
3. Components must appear in **strictly descending unit order** (d, h, m, s). Each unit may appear **at most once**. Components may be omitted, but must not be repeated or out of order.
4. Between components, zero or more whitespace characters are allowed. Whitespace is any character for which `str.isspace()` is true. Whitespace is also allowed before the first and after the last component.
5. Any other character is invalid. This includes signs, decimal points, underscores and separators such as commas.
6. There is no upper bound on the values.

## Digits
Only the ASCII digits `0` to `9` are digits. Other Unicode characters that represent digits (for example Arabic-Indic digits) are invalid input.

## Errors
- Invalid input, including empty or whitespace-only input, raises `ValueError`.
- An argument that is not a `str` raises `TypeError`.

## Examples
- `"1h30m"` returns `5400`
- `"2d3h4m5s"` returns `183845`
- `"90s"` returns `90`
- `"  1H  30M "` returns `5400`
- `"007s"` returns `7`
- `"30m1h"` raises `ValueError` (wrong order)
- `"1h1h"` raises `ValueError` (repeated unit)
- `"1 h"` raises `ValueError` (whitespace between number and unit)
- `"1.5h"` raises `ValueError` (decimal point)

## Acceptance criteria
- `tests/test_acceptance.py` passes completely. This file is owned by the reviewer and must not be edited.
- The full test suite passes.
- `git diff --check` reports no whitespace errors.

## Allowed files
- `src/duration.py`
- `tests/test_duration.py` (new unit tests, expected)

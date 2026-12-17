# TASK-003 – wrap_text

## Goal
Implement `wrap_text(text: str, width: int) -> list[str]` in `src/wrap.py`. It breaks `text` into lines that are at most `width` characters long.

## Rules
1. **Arguments.** `text` must be a `str`, otherwise raise `TypeError`. `width` must be an `int` that is not a `bool`, otherwise raise `TypeError`. A `width` below 1 raises `ValueError`.
2. **Empty input.** If `text` is the empty string, return `[]`.
3. **Paragraphs.** The text is split on every `"\n"` character. Each part is a paragraph and is wrapped separately. Every paragraph produces at least one output line. A paragraph without words (an empty part, or one that contains only whitespace) produces one empty line `""`.
4. **Words.** Inside a paragraph, a word is a maximal run of characters that are not whitespace. Whitespace is any character for which `str.isspace()` is true. Words are kept unchanged.
5. **Greedy filling.** Words are placed on the current line in order, separated by exactly one space. A word joins the current line if the line stays at most `width` characters long. Otherwise the current line is finished and the word starts a new line.
6. **Long words.** A word longer than `width` cannot fit on any line. If the current line is not empty, it is finished first. The word is then cut into consecutive pieces of exactly `width` characters. Each full piece is its own line. The last piece, which has between 1 and `width` characters, becomes the current line, so that following words can join it.
7. **Lengths.** Length is counted in characters (`len`). Output lines never have leading or trailing spaces.

## Examples
- `wrap_text("the quick brown fox", 10)` returns `["the quick", "brown fox"]`
- `wrap_text("abcdefghij", 4)` returns `["abcd", "efgh", "ij"]`
- `wrap_text("ab cdefghij k", 4)` returns `["ab", "cdef", "ghij", "k"]`
- `wrap_text("a\n\nb", 5)` returns `["a", "", "b"]`
- `wrap_text("   ", 5)` returns `[""]`
- `wrap_text("", 5)` returns `[]`
- `wrap_text("x", 0)` raises `ValueError`
- `wrap_text("x", True)` raises `TypeError`

## Acceptance criteria
- `tests/test_acceptance.py` passes completely. This file is owned by the reviewer and must not be edited.
- The full test suite passes.
- `git diff --check` reports no whitespace errors.

## Allowed files
- `src/wrap.py`
- `tests/test_wrap.py` (new unit tests, expected)

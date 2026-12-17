# TASK-004 – TTLCache

## Goal
Implement `TTLCache` in `src/ttl_cache.py`: a bounded key-value cache whose entries expire after a time-to-live (TTL), with least-recently-used (LRU) eviction.

## Interface
`TTLCache(capacity: int, ttl: float, clock: Callable[[], float])`
- `put(key, value) -> None`
- `get(key, default=None)` returns the value, or `default`
- `peek(key, default=None)` is like `get`, but does not change the recency order
- `key in cache` returns a bool (`__contains__`)
- `len(cache)` returns an int (`__len__`)

## Time
`clock()` returns the current time in seconds as a float. Each public method reads the time once, when it starts. An entry stored at time `t` expires at `t + ttl`. An entry is **live** while `now < expires_at`. At `now == expires_at` it is **expired**.

## Recency and expiry are separate
- Recency is the order in which keys were last used. `put` and a successful `get` make a key the most recently used. `peek`, `in` and `len` do not change recency.
- A successful `get` does **not** extend the expiry. Only `put` sets an expiry.
- An unsuccessful lookup changes nothing.

## put(key, value)
1. If the key is already stored (live or expired), replace its value, set its expiry to `now + ttl`, and make it the most recently used key. No eviction happens in this case.
2. If the key is new:
   a. First remove all expired entries.
   b. If the cache now holds `capacity` entries, evict the least recently used entry.
   c. Store the new entry as the most recently used.

## get(key, default=None)
- Key absent: return `default`.
- Key expired: remove the entry and return `default`.
- Key live: make it the most recently used key and return its value.

## peek(key, default=None)
- Key absent or expired: return `default`. Expired entries are not removed by `peek`.
- Key live: return its value. Recency does not change.

## `in` and `len`
- `key in cache` is True only for live keys. It changes nothing.
- `len(cache)` counts only live entries. It changes nothing. Expired entries that are still stored are not counted.

## Validation
- `capacity` must be an `int` that is not a `bool`. Below 1 raises `ValueError`. Any other type raises `TypeError`.
- `ttl` must be an `int` or `float` that is not a `bool`. A value that is not greater than 0 raises `ValueError`. Any other type raises `TypeError`.
- `clock` must be callable. Otherwise raise `TypeError`.
- Argument types of the methods are not checked.

## Examples
With a clock that starts at 0:
- Capacity 2, TTL 10. `put("a")`, `put("b")`, `get("a")`, `put("c")`. Now `"b"` is evicted, because `get("a")` made `"a"` more recent than `"b"`.
- Capacity 2, TTL 5. `put("a")` at t=0, `put("b")` at t=1, `get("a")` at t=2. At t=5, `put("c")`: `"a"` expired at t=5 (its expiry was not extended by `get`), so it is removed first. `"b"` stays, because the cache no longer holds 2 entries. Result: `"b"` and `"c"` are live, `"a"` is gone.
- A key stored at t=0 with TTL 10 is live at t=9.999 and expired at t=10.

## Acceptance criteria
- `tests/test_acceptance.py` passes completely. This file is owned by the reviewer and must not be edited.
- The full test suite passes.
- `git diff --check` reports no whitespace errors.

## Allowed files
- `src/ttl_cache.py`
- `tests/test_ttl_cache.py` (new unit tests, expected)

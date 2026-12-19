"""Context-window protection: prompt budget check and history compaction (backend.py)."""

import json

import pytest

from local_agent.backend import (
    COMPACT_MIN_CHARS,
    BackendError,
    OpenAICompatibleBackend,
)


def _backend(**kwargs) -> OpenAICompatibleBackend:
    return OpenAICompatibleBackend(
        base_url="http://localhost:8080/v1", model="m", sandbox="docker", **kwargs
    )


def _write_call(call_id: str, path: str, content: str) -> dict:
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "write_file",
            "arguments": json.dumps({"path": path, "content": content}),
        },
    }


def _history(rounds: int, payload: int) -> list[dict]:
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "task"},
    ]
    for i in range(rounds):
        messages.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [_write_call(f"w{i}", f"src/f{i}.py", "x" * payload)],
            }
        )
        messages.append({"role": "tool", "tool_call_id": f"w{i}", "content": "y" * payload})
    return messages


# --- budget check -------------------------------------------------------------


def test_prompt_within_budget_passes():
    backend = _backend(context_budget_tokens=1000)
    backend._check_context_budget({"usage": {"prompt_tokens": 999}})
    assert backend.last_prompt_tokens == 999


def test_prompt_over_budget_raises_clear_error():
    backend = _backend(context_budget_tokens=1000)
    with pytest.raises(BackendError, match="context budget exceeded"):
        backend._check_context_budget({"usage": {"prompt_tokens": 1001}})


def test_missing_usage_is_not_an_error():
    backend = _backend(context_budget_tokens=1000)
    backend._check_context_budget({"choices": []})
    backend._check_context_budget({"usage": None})
    assert backend.last_prompt_tokens is None


def test_budget_must_be_positive():
    with pytest.raises(BackendError):
        _backend(context_budget_tokens=0)


def test_keep_recent_must_be_positive():
    with pytest.raises(BackendError):
        _backend(keep_recent_tool_results=0)


# --- history compaction -------------------------------------------------------


def test_short_history_is_untouched():
    backend = _backend(keep_recent_tool_results=8)
    messages = _history(rounds=3, payload=5000)
    before = json.dumps(messages, sort_keys=True)
    backend._compact_history(messages)
    assert json.dumps(messages, sort_keys=True) == before


def test_old_tool_results_and_write_contents_are_replaced():
    backend = _backend(keep_recent_tool_results=2)
    messages = _history(rounds=5, payload=5000)
    backend._compact_history(messages)

    tool_msgs = [m for m in messages if m["role"] == "tool"]
    # the last two tool results keep their full content
    assert tool_msgs[-1]["content"] == "y" * 5000
    assert tool_msgs[-2]["content"] == "y" * 5000
    # older ones are replaced by a short marker
    for old in tool_msgs[:-2]:
        assert old["content"].startswith("[earlier tool output removed")
        assert len(old["content"]) < COMPACT_MIN_CHARS

    # structure is preserved: every tool message still follows its tool call id
    ids = [m["tool_call_id"] for m in tool_msgs]
    assert ids == [f"w{i}" for i in range(5)]


def test_old_write_file_contents_are_replaced_but_paths_kept():
    backend = _backend(keep_recent_tool_results=1)
    messages = _history(rounds=3, payload=5000)
    backend._compact_history(messages)

    assistants = [m for m in messages if m["role"] == "assistant"]
    old_args = json.loads(assistants[0]["tool_calls"][0]["function"]["arguments"])
    assert old_args["path"] == "src/f0.py"
    assert old_args["content"].startswith("[earlier file content removed")

    recent_args = json.loads(assistants[-1]["tool_calls"][0]["function"]["arguments"])
    assert recent_args["content"] == "x" * 5000


def test_short_payloads_are_never_replaced():
    backend = _backend(keep_recent_tool_results=1)
    messages = _history(rounds=4, payload=50)
    before = json.dumps(messages, sort_keys=True)
    backend._compact_history(messages)
    assert json.dumps(messages, sort_keys=True) == before


def test_compaction_bounds_prompt_growth():
    backend = _backend(keep_recent_tool_results=8)
    messages = _history(rounds=60, payload=20000)
    backend._compact_history(messages)
    total = sum(len(str(m.get("content") or "")) for m in messages)
    for m in messages:
        for call in m.get("tool_calls") or []:
            total += len(call["function"]["arguments"])
    # 8 recent results at 20000 chars each is the upper bound, plus markers and paths
    assert total < 8 * 2 * 20000 + 60 * 2 * 200

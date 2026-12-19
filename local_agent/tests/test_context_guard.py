"""Context-window invariant, history compaction and shared-server retries (backend.py)."""

import io
import json
import urllib.error

import pytest

from local_agent import backend as backend_module
from local_agent.backend import (
    CONTEXT_WINDOW_TOKENS,
    COMPACT_MIN_CHARS,
    DEFAULT_OUTPUT_CAP_TOKENS,
    MIN_OUTPUT_TOKENS,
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


# --- window invariant ----------------------------------------------------------


def test_defaults_follow_the_plan():
    backend = _backend()
    assert backend.max_tokens == DEFAULT_OUTPUT_CAP_TOKENS == 32768
    assert backend.context_window_tokens == CONTEXT_WINDOW_TOKENS == 131072


def test_prompt_plus_output_within_window_passes():
    backend = _backend(context_window_tokens=10_000)
    backend._check_context_budget({"usage": {"prompt_tokens": 9000}}, 1000)
    assert backend.last_prompt_tokens == 9000


def test_prompt_plus_output_over_window_raises():
    backend = _backend(context_window_tokens=10_000)
    with pytest.raises(BackendError, match="context window exceeded"):
        backend._check_context_budget({"usage": {"prompt_tokens": 9000}}, 2000)


def test_missing_usage_is_not_an_error():
    backend = _backend(context_window_tokens=10_000)
    backend._check_context_budget({"choices": []}, 1000)
    backend._check_context_budget({"usage": None}, 1000)
    assert backend.last_prompt_tokens is None


def test_plan_max_tokens_caps_at_output_budget_for_small_history():
    backend = _backend()
    max_tokens, chars = backend._plan_max_tokens(_history(rounds=1, payload=100))
    assert max_tokens == DEFAULT_OUTPUT_CAP_TOKENS
    assert chars > 0


def test_plan_max_tokens_shrinks_output_for_large_prompt():
    backend = _backend(context_window_tokens=40_000, max_tokens=32768)
    backend._calibration = (30_000, 0)  # the last prompt was 30k tokens
    max_tokens, _ = backend._plan_max_tokens([{"role": "user", "content": "short"}])
    # about 40000 - 30000 - 2048 = 7952, minus the estimate of the tiny new message
    assert 7_900 < max_tokens <= 7_952


def test_plan_max_tokens_refuses_when_no_room_for_output():
    backend = _backend(context_window_tokens=40_000)
    backend._calibration = (40_000 - MIN_OUTPUT_TOKENS, 0)
    with pytest.raises(BackendError, match="context too large"):
        backend._plan_max_tokens([{"role": "user", "content": "x"}])


def test_plan_max_tokens_counts_new_chars_since_calibration():
    backend = _backend(context_window_tokens=40_000)
    backend._calibration = (10_000, 0)
    big = [{"role": "tool", "content": "z" * 300_000}]  # about 100k estimated tokens
    with pytest.raises(BackendError, match="context too large"):
        backend._plan_max_tokens(big)


def test_budget_parameters_must_be_valid():
    with pytest.raises(BackendError):
        _backend(context_window_tokens=100)
    with pytest.raises(BackendError):
        _backend(retries=-1)
    with pytest.raises(BackendError):
        _backend(keep_recent_tool_results=0)


# --- history compaction --------------------------------------------------------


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
    assert tool_msgs[-1]["content"] == "y" * 5000
    assert tool_msgs[-2]["content"] == "y" * 5000
    for old in tool_msgs[:-2]:
        assert old["content"].startswith("[earlier tool output removed")
        assert len(old["content"]) < COMPACT_MIN_CHARS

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
    assert total < 8 * 2 * 20000 + 60 * 2 * 200


# --- shared model server: retries ----------------------------------------------


class _FakeResponse:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self) -> bytes:
        return self._data


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://localhost/x", code, "err", {}, io.BytesIO(b"busy"))


def _patch_urlopen(monkeypatch, outcomes: list):
    calls = []
    sleeps = []

    def fake_urlopen(request, timeout=None):
        calls.append(timeout)
        outcome = outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(backend_module.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(backend_module.time, "sleep", lambda s: sleeps.append(s))
    return calls, sleeps


def test_transient_http_error_is_retried_then_succeeds(monkeypatch):
    backend = _backend(retries=3, retry_base_s=10.0)
    ok = _FakeResponse({"choices": [], "usage": {"prompt_tokens": 5}})
    calls, sleeps = _patch_urlopen(monkeypatch, [_http_error(503), ok])
    response = backend._chat([{"role": "user", "content": "x"}], 100)
    assert response["usage"]["prompt_tokens"] == 5
    assert len(calls) == 2
    assert sleeps == [10.0]


def test_backoff_is_exponential_and_capped(monkeypatch):
    backend = _backend(retries=5, retry_base_s=100.0)
    ok = _FakeResponse({"choices": []})
    _, sleeps = _patch_urlopen(
        monkeypatch, [_http_error(429), _http_error(429), _http_error(429), ok]
    )
    backend._chat([{"role": "user", "content": "x"}], 100)
    assert sleeps == [100.0, 200.0, 300.0]  # 400 capped at RETRY_MAX_S


def test_timeout_is_retried(monkeypatch):
    backend = _backend(retries=2, retry_base_s=0.0)
    ok = _FakeResponse({"choices": []})
    calls, _ = _patch_urlopen(monkeypatch, [TimeoutError("read timed out"), ok])
    backend._chat([{"role": "user", "content": "x"}], 100)
    assert len(calls) == 2


def test_client_error_is_not_retried(monkeypatch):
    backend = _backend(retries=4, retry_base_s=0.0)
    calls, sleeps = _patch_urlopen(monkeypatch, [_http_error(400)])
    with pytest.raises(BackendError, match="HTTP 400"):
        backend._chat([{"role": "user", "content": "x"}], 100)
    assert len(calls) == 1
    assert sleeps == []


def test_retries_are_exhausted_then_error(monkeypatch):
    backend = _backend(retries=2, retry_base_s=0.0)
    calls, _ = _patch_urlopen(
        monkeypatch, [_http_error(503), _http_error(503), _http_error(503)]
    )
    with pytest.raises(BackendError, match="HTTP 503"):
        backend._chat([{"role": "user", "content": "x"}], 100)
    assert len(calls) == 3  # first attempt + 2 retries


def test_max_tokens_is_sent_in_request(monkeypatch):
    backend = _backend()
    seen = {}

    def fake_urlopen(request, timeout=None):
        seen["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeResponse({"choices": []})

    monkeypatch.setattr(backend_module.urllib.request, "urlopen", fake_urlopen)
    backend._chat([{"role": "user", "content": "x"}], 12345)
    assert seen["body"]["max_tokens"] == 12345

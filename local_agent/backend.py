"""Local agent backends.

A backend receives a task (and optional reviewer feedback) and edits files in the
repository. It never decides whether the work is approved; that is the reviewer's job.

- MockBackend: deterministic; used for protocol tests and the first PoC cycle.
  Its first attempt is intentionally incomplete (ASCII-only), so the review cycle is exercised.
- OpenAICompatibleBackend: tool-calling loop against a local OpenAI-compatible chat
  endpoint (llama.cpp server, vLLM, LM Studio, ...). Only localhost endpoints are
  accepted (docs/DECISIONS.md D-008).
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from local_agent.workspace import (
    AGENT_HIDDEN_PATHS,
    WorkspaceError,
    is_forbidden,
    is_hidden_from_agent,
    list_repo_files,
    normalize_rel,
    resolve_inside,
    tail,
)
from local_agent.sandbox import SANDBOX_MODES, run_sandboxed_pytest

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
MAX_READ_CHARS = 20000
API_KEY_ENV = "LOCAL_LLM_API_KEY"
# Context window of the served model (128k). Invariant for every request:
#   prompt_tokens + max_tokens <= CONTEXT_WINDOW_TOKENS   (docs/ORCHESTRATOR_PLAN.md 2.1)
CONTEXT_WINDOW_TOKENS = 131072
CONTEXT_SAFETY_TOKENS = 2048
MIN_OUTPUT_TOKENS = 4096
DEFAULT_OUTPUT_CAP_TOKENS = 32768
# Older tool results and write_file contents longer than this are replaced by a marker.
COMPACT_MIN_CHARS = 400
DEFAULT_KEEP_RECENT_TOOL_RESULTS = 8
# The model server is shared with other work: transient failures are retried with backoff.
TRANSIENT_HTTP_CODES = frozenset({429, 500, 502, 503, 504})
DEFAULT_RETRIES = 4
DEFAULT_RETRY_BASE_S = 10.0
RETRY_MAX_S = 300.0


class BackendError(RuntimeError):
    """Raised when a backend cannot complete a task."""


def write_allowed_file(
    repo: Path, rel: str, content: str, allowed_paths: list[str]
) -> str:
    """Write content to rel if it is allowed by the task and not protected. Returns the normalized path."""
    normalized = normalize_rel(rel)
    if is_forbidden(normalized):
        raise BackendError(f"path is protected: {normalized}")
    if normalized not in {normalize_rel(p) for p in allowed_paths}:
        raise BackendError(f"path is not in the allowed list: {normalized}")
    target = resolve_inside(repo, normalized)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return normalized


class LocalAgentBackend(ABC):
    """Interface implemented by all local agent backends."""

    name: str = "base"

    @abstractmethod
    def run_task(
        self, repo: Path, task: dict[str, Any], feedback: dict[str, Any] | None
    ) -> dict[str, Any]:
        """Perform one attempt. Returns a report dict with at least a 'summary' key."""


# --- MockBackend ----------------------------------------------------------------

V1_IMPL = r'''"""Text utilities for the agentic workflow PoC (TASK-001)."""

import re


def normalize_whitespace(text: str) -> str:
    """Collapse ASCII whitespace runs into one space and strip the ends."""
    return re.sub(r"[ \t\n\r\f\v]+", " ", text).strip()
'''

V1_TESTS = r'''from src.text_utils import normalize_whitespace


def test_collapses_spaces():
    assert normalize_whitespace("  alpha   beta  ") == "alpha beta"


def test_collapses_tabs_and_newlines():
    assert normalize_whitespace("alpha\tbeta\ngamma") == "alpha beta gamma"


def test_empty_string():
    assert normalize_whitespace("") == ""


def test_only_whitespace():
    assert normalize_whitespace(" \t\n ") == ""
'''

V2_IMPL = r'''"""Text utilities for the agentic workflow PoC (TASK-001)."""


def normalize_whitespace(text: str) -> str:
    """Collapse runs of Unicode whitespace into one ASCII space and strip the ends.

    str.split() without arguments splits on every character for which
    str.isspace() is true, which is the specification used by the acceptance tests.
    """
    return " ".join(text.split())
'''

V2_TESTS = V1_TESTS + r'''

def test_unicode_whitespace_is_normalized():
    assert normalize_whitespace("alpha\u00a0\u00a0beta") == "alpha beta"


def test_zero_width_space_is_kept():
    assert normalize_whitespace("alpha\u200bbeta") == "alpha\u200bbeta"
'''


class MockBackend(LocalAgentBackend):
    """Deterministic backend. Attempt 1 is ASCII-only; a rework (feedback present) adds Unicode support."""

    name = "mock"

    def run_task(
        self, repo: Path, task: dict[str, Any], feedback: dict[str, Any] | None
    ) -> dict[str, Any]:
        if feedback is None:
            impl, tests = V1_IMPL, V1_TESTS
            summary = "Implemented ASCII-only whitespace normalization with unit tests."
        else:
            impl, tests = V2_IMPL, V2_TESTS
            summary = "Added Unicode whitespace handling and a non-breaking-space test."
        allowed = task["allowed_paths"]
        write_allowed_file(repo, "src/text_utils.py", impl, allowed)
        write_allowed_file(repo, "tests/test_text_utils.py", tests, allowed)
        return {"summary": summary, "backend": self.name}


# --- OpenAICompatibleBackend ----------------------------------------------------

SYSTEM_PROMPT = (
    "You are a local coding agent working in a small Python repository. "
    "Implement the given task by editing only the files in the allowed list, using write_file. "
    "Read other files with read_file or list_files when needed. "
    "Only files in the allowed list may be changed. Reviewer-owned tests exist but are not available to you. "
    "Before finishing, call run_tests and fix failures in your own changes. "
    "When the task is implemented, call finish with a short summary. "
    "Do not ask questions; act with the tools."
)

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List repository files (relative paths). .agent/ and .git/ are excluded.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a UTF-8 text file from the repository.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Overwrite an allowed file with new content.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_tests",
            "description": "Run the project test suite (pytest) and return the exit code and output tail.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Call when the task is implemented. Provide a short summary.",
            "parameters": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
                "additionalProperties": False,
            },
        },
    },
]


def build_user_prompt(
    task: dict[str, Any], task_text: str, feedback: dict[str, Any] | None
) -> str:
    """Compose the user message: task description, allowed files and reviewer feedback."""
    lines = [
        f"Task {task['task_id']}: {task['title']}",
        "",
        "Task description (task.md):",
        task_text,
        "",
        "Allowed files you may write: " + ", ".join(task["allowed_paths"]),
    ]
    if feedback:
        lines += ["", "Reviewer feedback from the previous attempt (must be addressed):"]
        for finding in feedback.get("findings", []):
            lines.append(
                f"- [{finding['severity']}] {finding['file']}: "
                f"{finding['finding']} -> {finding['required_action']}"
            )
        lines.append(f"Next instruction: {feedback.get('next_instruction', '')}")
    return "\n".join(lines)


def _extract_message(response: Any) -> dict[str, Any]:
    try:
        return response["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise BackendError("unexpected response shape from the LLM endpoint") from exc


def _parse_call(call: Any) -> tuple[str | None, dict[str, Any]]:
    try:
        function = call["function"]
        name = function["name"]
        raw = function.get("arguments") or "{}"
        args = json.loads(raw) if isinstance(raw, str) else raw
    except (KeyError, TypeError, ValueError):
        return None, {}
    return (name, args) if isinstance(args, dict) else (name, {})


def _str_arg(args: dict[str, Any], key: str, allow_empty: bool = False) -> str:
    value = args.get(key)
    if not isinstance(value, str) or (not allow_empty and not value):
        raise ValueError(f"argument '{key}' must be a non-empty string")
    return value


class OpenAICompatibleBackend(LocalAgentBackend):
    """Tool-calling loop against a local OpenAI-compatible /chat/completions endpoint."""

    name = "openai_compatible"

    def __init__(
        self,
        base_url: str,
        model: str,
        max_steps: int = 15,
        timeout_s: float = 300.0,
        test_timeout_s: float = 120.0,
        max_tokens: int = DEFAULT_OUTPUT_CAP_TOKENS,
        api_key_env: str = API_KEY_ENV,
        sandbox: str = "docker",
        context_window_tokens: int = CONTEXT_WINDOW_TOKENS,
        keep_recent_tool_results: int = DEFAULT_KEEP_RECENT_TOOL_RESULTS,
        retries: int = DEFAULT_RETRIES,
        retry_base_s: float = DEFAULT_RETRY_BASE_S,
    ) -> None:
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme not in ("http", "https") or parsed.hostname not in LOCAL_HOSTS:
            raise BackendError(
                "base_url must point to a local host (localhost, 127.0.0.1 or ::1)"
            )
        if max_steps < 1:
            raise BackendError("max_steps must be at least 1")
        if max_tokens < 1:
            raise BackendError("max_tokens must be at least 1")
        if context_window_tokens < MIN_OUTPUT_TOKENS + CONTEXT_SAFETY_TOKENS:
            raise BackendError("context_window_tokens is too small for any output")
        if retries < 0:
            raise BackendError("retries must be >= 0")
        if retry_base_s < 0:
            raise BackendError("retry_base_s must be >= 0")
        if keep_recent_tool_results < 1:
            raise BackendError("keep_recent_tool_results must be at least 1")
        if sandbox not in SANDBOX_MODES:
            raise BackendError(f"sandbox must be one of {SANDBOX_MODES}")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.max_steps = max_steps
        self.timeout_s = timeout_s
        self.test_timeout_s = test_timeout_s
        self.max_tokens = max_tokens  # per-request generation budget (docs/DECISIONS.md D-026)
        self.api_key_env = api_key_env
        self.sandbox = sandbox  # where the agent's run_tests executes (D-032)
        self.context_window_tokens = context_window_tokens
        self.retries = retries
        self.retry_base_s = retry_base_s
        self.keep_recent_tool_results = keep_recent_tool_results
        self.last_prompt_tokens: int | None = None  # from the server's usage field
        self.last_max_tokens: int | None = None  # the max_tokens sent with the last request
        # (prompt_tokens, message chars) of the last request, to calibrate the next estimate
        self._calibration: tuple[int, int] | None = None

    def run_task(
        self, repo: Path, task: dict[str, Any], feedback: dict[str, Any] | None
    ) -> dict[str, Any]:
        task_text = self._read_task_text(repo, task)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_prompt(task, task_text, feedback)},
        ]
        for step in range(1, self.max_steps + 1):
            self._compact_history(messages)
            max_tokens_sent, sent_chars = self._plan_max_tokens(messages)
            response = self._chat(messages, max_tokens_sent)
            self._check_context_budget(response, max_tokens_sent)
            self.last_max_tokens = max_tokens_sent
            if self.last_prompt_tokens is not None:
                self._calibration = (self.last_prompt_tokens, sent_chars)
            message = _extract_message(response)
            tool_calls = message.get("tool_calls") or []
            assistant: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
            if tool_calls:
                assistant["tool_calls"] = tool_calls
            messages.append(assistant)
            if not tool_calls:
                messages.append(
                    {"role": "user", "content": "Use the provided tools. Call finish when the task is implemented."}
                )
                continue
            for call in tool_calls:
                name, args = _parse_call(call)
                if name == "finish":
                    return {"summary": str(args.get("summary", "")).strip(), "steps": step, "backend": self.name}
                result = (
                    self._execute_tool(repo, task, name, args)
                    if name is not None
                    else "error: malformed tool call"
                )
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": result})
        raise BackendError(f"no finish call within {self.max_steps} steps")

    def _check_context_budget(self, response: Any, max_tokens_sent: int | None = None) -> None:
        """Stop the run if prompt_tokens + max_tokens exceeds the context window."""
        usage = response.get("usage") if isinstance(response, dict) else None
        prompt_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
        if not isinstance(prompt_tokens, int):
            return  # the server did not report usage; nothing to check
        self.last_prompt_tokens = prompt_tokens
        if max_tokens_sent is not None and prompt_tokens + max_tokens_sent > self.context_window_tokens:
            raise BackendError(
                f"context window exceeded: prompt_tokens={prompt_tokens} + "
                f"max_tokens={max_tokens_sent} > {self.context_window_tokens}"
            )

    def _plan_max_tokens(self, messages: list[dict[str, Any]]) -> tuple[int, int]:
        """Return (max_tokens for the next request, message chars) under the window invariant.

        The prompt size is estimated from the last reported prompt_tokens plus the characters
        added since then (about 3 chars per token, conservative for code and Hungarian text).
        Without a calibration point the whole history is estimated the same way.
        """
        chars = len(json.dumps(messages, ensure_ascii=False))
        if self._calibration is None:
            estimate = chars // 3
        else:
            tokens_at, chars_at = self._calibration
            estimate = tokens_at + max(0, chars - chars_at) // 3
        available = self.context_window_tokens - estimate - CONTEXT_SAFETY_TOKENS
        # refuse only when the window cannot fit the output that was asked for (at least a minimum)
        floor = min(self.max_tokens, MIN_OUTPUT_TOKENS)
        if available < floor:
            raise BackendError(
                f"context too large: estimated prompt {estimate} tokens leaves {available} "
                f"for output (minimum {floor})"
            )
        max_tokens = min(self.max_tokens, available)
        return max_tokens, chars

    def _compact_history(self, messages: list[dict[str, Any]]) -> None:
        """Shorten old tool results and old write_file contents in place.

        The most recent ``keep_recent_tool_results`` tool messages stay intact,
        together with the assistant message that issued the oldest of them (the
        block of calls that produced the recent results). Everything older keeps
        its structure (roles, tool_call ids) but long payloads are replaced by a
        marker, so the prompt stops growing with every file that was written or read.
        """
        tool_positions = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
        if len(tool_positions) <= self.keep_recent_tool_results:
            return
        first_kept_tool = tool_positions[-self.keep_recent_tool_results]
        cutoff = first_kept_tool
        for i in range(first_kept_tool - 1, -1, -1):
            if messages[i].get("role") == "assistant":
                cutoff = i
                break
        for message in messages[:cutoff]:
            role = message.get("role")
            if role == "tool":
                content = message.get("content")
                if isinstance(content, str) and len(content) > COMPACT_MIN_CHARS:
                    message["content"] = (
                        f"[earlier tool output removed to save context: {len(content)} chars]"
                    )
            elif role == "assistant" and message.get("tool_calls"):
                for call in message["tool_calls"]:
                    function = call.get("function") if isinstance(call, dict) else None
                    if not isinstance(function, dict):
                        continue
                    raw = function.get("arguments")
                    try:
                        args = json.loads(raw) if isinstance(raw, str) else raw
                    except ValueError:
                        continue
                    if not isinstance(args, dict):
                        continue
                    content = args.get("content")
                    if isinstance(content, str) and len(content) > COMPACT_MIN_CHARS:
                        args["content"] = (
                            f"[earlier file content removed to save context: {len(content)} chars]"
                        )
                        function["arguments"] = json.dumps(args, ensure_ascii=False)

    def _read_task_text(self, repo: Path, task: dict[str, Any]) -> str:
        return resolve_inside(repo, task["task_file"]).read_text(encoding="utf-8")

    def _chat(self, messages: list[dict[str, Any]], max_tokens: int) -> Any:
        body = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "tools": TOOLS,
                "tool_choice": "auto",
                "temperature": 0,
                "max_tokens": max_tokens,
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        api_key = os.environ.get(self.api_key_env)
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=body, headers=headers, method="POST"
        )
        attempt = 0
        while True:
            attempt += 1
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                # Transient server states (busy, overloaded) are retried; a 400 such as a
                # context overflow is a permanent error and is reported at once.
                if exc.code in TRANSIENT_HTTP_CODES and attempt <= self.retries:
                    self._backoff(attempt, f"HTTP {exc.code}")
                    continue
                detail = exc.read()[:300].decode("utf-8", errors="replace") if exc.fp else ""
                raise BackendError(f"LLM request failed: HTTP {exc.code}: {detail}") from exc
            except OSError as exc:  # connection errors, read timeouts
                if attempt <= self.retries:
                    self._backoff(attempt, type(exc).__name__)
                    continue
                raise BackendError(f"LLM request failed after {attempt} attempts: {exc}") from exc
            except ValueError as exc:  # malformed JSON in the response
                raise BackendError(f"LLM response is not valid JSON: {exc}") from exc

    def _backoff(self, attempt: int, reason: str) -> None:
        """Exponential backoff for a transient failure: base * 2^(attempt-1), capped."""
        delay = min(RETRY_MAX_S, self.retry_base_s * (2 ** (attempt - 1)))
        self.last_retry = {"attempt": attempt, "reason": reason, "delay_s": delay}
        time.sleep(delay)

    def _execute_tool(
        self, repo: Path, task: dict[str, Any], name: str, args: dict[str, Any]
    ) -> str:
        try:
            if name == "list_files":
                visible = [p for p in list_repo_files(repo) if not is_hidden_from_agent(p)]
                return "\n".join(visible) or "(no files)"
            if name == "read_file":
                return self._read_file(repo, _str_arg(args, "path"))
            if name == "write_file":
                path = write_allowed_file(
                    repo,
                    _str_arg(args, "path"),
                    _str_arg(args, "content", allow_empty=True),
                    task["allowed_paths"],
                )
                return f"ok: wrote {path}"
            if name == "run_tests":
                code, output = run_sandboxed_pytest(
                    repo, mode=self.sandbox, timeout_s=self.test_timeout_s, ignore=AGENT_HIDDEN_PATHS
                )
                return f"exit_code={code}\n{tail(output, 3000)}"
            if name == "finish":
                return "finished"
            return f"error: unknown tool '{name}'"
        except (WorkspaceError, BackendError, ValueError, OSError) as exc:
            return f"error: {exc}"

    def _read_file(self, repo: Path, path: str) -> str:
        normalized = normalize_rel(path)
        if normalized.startswith((".git/", ".agent/")) or is_hidden_from_agent(normalized):
            return "error: path is not readable by the agent"
        target = resolve_inside(repo, normalized)
        if not target.is_file():
            return f"error: not a file: {normalized}"
        return target.read_text(encoding="utf-8", errors="replace")[:MAX_READ_CHARS]

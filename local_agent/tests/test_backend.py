import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from local_agent.backend import (
    BackendError,
    MockBackend,
    OpenAICompatibleBackend,
    write_allowed_file,
)
from local_agent.tests.support import init_repo
from local_agent.workspace import git_changed_files


def _task():
    return {
        "run_id": "run-test",
        "task_id": "TASK-T",
        "title": "test task",
        "task_file": "task.md",
        "allowed_paths": ["src/text_utils.py", "tests/test_text_utils.py"],
    }


def _small_repo(path):
    (path / "src").mkdir(parents=True)
    (path / "tests").mkdir()
    (path / "src" / "text_utils.py").write_text("def normalize_whitespace(t):\n    raise NotImplementedError\n", encoding="utf-8")
    (path / "tests" / "test_acceptance.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (path / "task.md").write_text("# task\n", encoding="utf-8")
    init_repo(path)
    return path


def test_write_allowed_file_refuses_protected_and_unlisted(tmp_path):
    allowed = ["src/text_utils.py"]
    with pytest.raises(BackendError, match="protected"):
        write_allowed_file(tmp_path, "tests/test_acceptance.py", "x", allowed)
    with pytest.raises(BackendError, match="not in the allowed list"):
        write_allowed_file(tmp_path, "README.md", "x", allowed)
    assert write_allowed_file(tmp_path, "src/text_utils.py", "ok", allowed) == "src/text_utils.py"


def test_mock_backend_round_one_is_ascii_only_and_round_two_is_unicode(tmp_path):
    repo = _small_repo(tmp_path)
    backend = MockBackend()
    first = backend.run_task(repo, _task(), None)
    assert "re.sub" in (repo / "src" / "text_utils.py").read_text(encoding="utf-8")
    assert "Implemented" in first["summary"]
    backend.run_task(repo, _task(), {"findings": []})
    assert '" ".join(text.split())' in (repo / "src" / "text_utils.py").read_text(encoding="utf-8")
    assert git_changed_files(repo) == ["src/text_utils.py", "tests/test_text_utils.py"]


def test_openai_backend_rejects_non_local_hosts():
    with pytest.raises(BackendError, match="local host"):
        OpenAICompatibleBackend(base_url="https://api.example.com/v1", model="m")


def test_openai_backend_accepts_localhost_variants():
    OpenAICompatibleBackend(base_url="http://localhost:8080/v1", model="m")
    OpenAICompatibleBackend(base_url="http://127.0.0.1:8080/v1", model="m")
    OpenAICompatibleBackend(base_url="http://[::1]:8080/v1", model="m")


class _ScriptedHandler(BaseHTTPRequestHandler):
    """Serves queued JSON responses and records each request body."""

    def do_POST(self):  # noqa: N802 - http.server naming
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length))
        self.server.requests_seen.append(body)
        self.server.headers_seen.append(dict(self.headers))
        if self.server.responses:
            payload = self.server.responses.pop(0)
        else:
            payload = _content("no more scripted responses")
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):  # noqa: A002 - silence test server logs
        return


def _content(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def _tool(name, args, call_id):
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
                    ],
                }
            }
        ]
    }


@pytest.fixture
def scripted_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ScriptedHandler)
    server.responses = []
    server.requests_seen = []
    server.headers_seen = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _backend_for(server):
    host, port = server.server_address
    return OpenAICompatibleBackend(base_url=f"http://{host}:{port}/v1", model="test-model", max_steps=8, sandbox="host")


def test_openai_tool_loop_writes_allowed_file_and_finishes(tmp_path, scripted_server):
    repo = _small_repo(tmp_path)
    # The agent's own (visible) test file, so run_tests has something to collect (acceptance is hidden, D-027).
    (repo / "tests" / "test_visible.py").write_text("def test_visible():\n    assert True\n", encoding="utf-8")
    impl = "def normalize_whitespace(text):\n    return ' '.join(text.split())\n"
    scripted_server.responses = [
        _tool("list_files", {}, "c1"),
        _tool("write_file", {"path": "src/text_utils.py", "content": impl}, "c2"),
        _tool("write_file", {"path": "tests/test_acceptance.py", "content": "x"}, "c3"),
        _tool("run_tests", {}, "c4"),
        _tool("finish", {"summary": "done"}, "c5"),
    ]
    result = _backend_for(scripted_server).run_task(repo, _task(), None)
    assert result["summary"] == "done"
    assert (repo / "src" / "text_utils.py").read_text(encoding="utf-8") == impl
    assert (repo / "tests" / "test_acceptance.py").read_text(encoding="utf-8") == "def test_ok():\n    assert True\n"
    # Request 3 carries the result of the refused protected write (sent back to the model as a tool error).
    protected_result = [m for m in scripted_server.requests_seen[3]["messages"] if m["role"] == "tool"][-1]
    assert protected_result["content"].startswith("error:")
    # Request 4 carries the result of run_tests, which executed pytest in the repository.
    tests_result = [m for m in scripted_server.requests_seen[4]["messages"] if m["role"] == "tool"][-1]
    assert "exit_code=0" in tests_result["content"]
    assert len(scripted_server.requests_seen) == 5


def test_openai_tool_loop_respects_step_limit(tmp_path, scripted_server):
    repo = _small_repo(tmp_path)
    scripted_server.responses = [_tool("list_files", {}, f"c{i}") for i in range(20)]
    backend = OpenAICompatibleBackend(
        base_url=f"http://{scripted_server.server_address[0]}:{scripted_server.server_address[1]}/v1",
        model="m",
        max_steps=3,
    )
    with pytest.raises(BackendError, match="no finish call within 3 steps"):
        backend.run_task(repo, _task(), None)


def test_openai_backend_reports_unreachable_endpoint(tmp_path):
    repo = _small_repo(tmp_path)
    backend = OpenAICompatibleBackend(base_url="http://127.0.0.1:9/v1", model="m", timeout_s=2)
    with pytest.raises(BackendError, match="LLM request failed"):
        backend.run_task(repo, _task(), None)


def test_openai_backend_sends_configured_key_and_token_budget(tmp_path, scripted_server, monkeypatch):
    repo = _small_repo(tmp_path)
    monkeypatch.setenv("CUSTOM_KEY_ENV", "secret-token")
    scripted_server.responses = [_tool("finish", {"summary": "ok"}, "c1")]
    host, port = scripted_server.server_address
    backend = OpenAICompatibleBackend(
        base_url=f"http://{host}:{port}/v1", model="m", api_key_env="CUSTOM_KEY_ENV", max_tokens=321
    )
    backend.run_task(repo, _task(), None)
    assert scripted_server.headers_seen[0]["Authorization"] == "Bearer secret-token"
    assert scripted_server.requests_seen[0]["max_tokens"] == 321


def test_openai_backend_sends_no_auth_header_without_key(tmp_path, scripted_server, monkeypatch):
    repo = _small_repo(tmp_path)
    monkeypatch.delenv("CUSTOM_KEY_ENV", raising=False)
    scripted_server.responses = [_tool("finish", {"summary": "ok"}, "c1")]
    host, port = scripted_server.server_address
    backend = OpenAICompatibleBackend(base_url=f"http://{host}:{port}/v1", model="m", api_key_env="CUSTOM_KEY_ENV")
    backend.run_task(repo, _task(), None)
    assert "Authorization" not in scripted_server.headers_seen[0]


def test_build_backend_passes_llm_options():
    from argparse import Namespace

    from local_agent.runner import build_backend

    args = Namespace(
        backend="openai", base_url="http://127.0.0.1:8080/v1", model="m",
        test_timeout=120.0, llm_timeout=500.0, max_tokens=2048, api_key_env="STRATA_API_KEY", sandbox="host",
        max_steps=20,
    )
    backend = build_backend(args)
    assert backend.timeout_s == 500.0
    assert backend.max_tokens == 2048
    assert backend.api_key_env == "STRATA_API_KEY"
    assert backend.sandbox == "host"
    assert backend.max_steps == 20


def test_hidden_acceptance_file_is_invisible_unreadable_and_not_run_for_the_agent(tmp_path):
    repo = _small_repo(tmp_path)
    (repo / "tests" / "test_visible.py").write_text("def test_visible():\n    assert True\n", encoding="utf-8")
    (repo / "tests" / "test_acceptance.py").write_text("def test_hidden():\n    assert False\n", encoding="utf-8")
    backend = OpenAICompatibleBackend(base_url="http://127.0.0.1:9/v1", model="m", sandbox="host")
    listing = backend._execute_tool(repo, _task(), "list_files", {})
    assert "test_visible.py" in listing and "test_acceptance" not in listing
    read = backend._execute_tool(repo, _task(), "read_file", {"path": "./tests/test_acceptance.py"})
    assert read.startswith("error:")
    tests_output = backend._execute_tool(repo, _task(), "run_tests", {})
    assert tests_output.startswith("exit_code=0")
    assert "test_hidden" not in tests_output


def test_host_sandbox_requires_explicit_confirmation(capsys):
    """D-039: model-written tests must not run on the host without --allow-host-sandbox."""
    from local_agent.runner import main

    with pytest.raises(SystemExit) as refused:
        main(["--backend", "mock", "--sandbox", "host"])
    assert refused.value.code == 2
    assert "--allow-host-sandbox" in capsys.readouterr().err

"""AI clean-up and the rewrite command (no network: requests go to a fake opener)."""
from __future__ import annotations

import io
import json
import sys
import urllib.error

import pytest

from whistle_dictation import postprocess
from whistle_dictation.config import Settings
from whistle_dictation.postprocess import PostprocessError


class FakeOpener:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.requests = reply, error, []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        if self.error:
            raise self.error
        return io.BytesIO(json.dumps(self.reply).encode())


def chat(content):
    return {"choices": [{"message": {"content": content}}]}


def ai_settings(**changes):
    return Settings(ai_cleanup="always", ai_model="local-model", **changes)


@pytest.mark.parametrize("url,local", [("http://localhost:11434/v1", True), ("http://127.0.0.1:8080", True),
                                       ("http://[::1]:1234/v1", True), ("https://api.example.com/v1", False),
                                       ("http://192.168.1.5:11434", False)])
def test_local_addresses_are_recognised(url, local):
    assert postprocess.is_local_url(url) is local


def test_cleanup_posts_transcript_text_with_prompt_model_and_timeout():
    opener = FakeOpener(chat("Send the report today."))
    settings = ai_settings(ai_timeout_seconds=12, ai_base_url="http://localhost:11434/v1/")
    assert postprocess.ai_cleanup("um send the report today", settings, opener=opener, environ={}) == \
        "Send the report today."
    request, timeout = opener.requests[0]
    body = json.loads(request.data)
    assert request.full_url == "http://localhost:11434/v1/chat/completions" and timeout == 12
    assert body["model"] == "local-model" and body["temperature"] == 0 and body["stream"] is False
    assert body["messages"][0]["content"] == postprocess.DEFAULT_AI_PROMPT
    assert body["messages"][1] == {"role": "user", "content": "um send the report today"}
    assert request.get_header("Authorization") is None


def test_api_key_comes_only_from_the_named_environment_variable():
    opener = FakeOpener(chat("ok"))
    settings = ai_settings(ai_api_key_env="EXAMPLE_KEY", ai_base_url="https://api.example.com/v1")
    postprocess.ai_cleanup("text", settings, opener=opener, environ={"EXAMPLE_KEY": "secret-value"})
    assert opener.requests[0][0].get_header("Authorization") == "Bearer secret-value"
    assert "secret-value" not in json.dumps(settings.__dict__)


def test_reply_is_reduced_to_one_safe_line_without_reasoning():
    opener = FakeOpener(chat("<think>plan it</think>\nFirst line.\nSecond\tline.\r\n"))
    assert postprocess.ai_cleanup("x", ai_settings(), opener=opener, environ={}) == "First line. Second line."


@pytest.mark.parametrize("opener,message", [
    (FakeOpener(error=urllib.error.URLError("refused")), "unreachable"),
    (FakeOpener(error=urllib.error.HTTPError("u", 401, "no", {}, None)), "answered 401"),
    (FakeOpener(error=TimeoutError()), "unreachable"),
    (FakeOpener({"choices": []}), "no text"),
    (FakeOpener(chat("   ")), "empty"),
])
def test_cleanup_failures_raise_postprocess_errors(opener, message):
    with pytest.raises(PostprocessError, match=message):
        postprocess.ai_cleanup("x", ai_settings(), opener=opener, environ={})


def test_cleanup_requires_a_model():
    with pytest.raises(PostprocessError, match="no AI model"):
        postprocess.ai_cleanup("x", Settings(), opener=FakeOpener(chat("y")), environ={})


def test_list_models_reads_openai_compatible_model_list():
    opener = FakeOpener({"data": [{"id": "b-model"}, {"id": "a-model"}, {"bad": 1}]})
    assert postprocess.list_models("http://localhost:11434/v1", opener=opener, environ={}) == ["a-model", "b-model"]
    assert opener.requests[0][0].full_url == "http://localhost:11434/v1/models"
    assert opener.requests[0][0].get_method() == "GET"


def script_command(tmp_path, body):
    script = tmp_path / "rewrite.py"
    script.write_text("import sys, time\n" + body + "\n", encoding="utf-8")
    return f'"{sys.executable}" "{script}"'


def test_rewrite_command_receives_text_and_its_output_replaces_it(tmp_path):
    command = script_command(tmp_path, "sys.stdout.write(sys.stdin.read().upper() + '\\n')")
    assert postprocess.run_rewrite("send it", command) == "SEND IT"


@pytest.mark.parametrize("body,timeout,message", [
    ("sys.exit(3)", 10, "exited with code 3"),
    ("time.sleep(5)", 0.5, "longer than"),
])
def test_rewrite_failures_are_reported(tmp_path, body, timeout, message):
    with pytest.raises(PostprocessError, match=message):
        postprocess.run_rewrite("x", script_command(tmp_path, body), timeout=timeout)


def test_missing_rewrite_program_is_reported(tmp_path):
    with pytest.raises(PostprocessError, match="could not start"):
        postprocess.run_rewrite("x", str(tmp_path / "missing-program.exe"))


def test_postprocess_runs_ai_then_rewrite_and_falls_back_on_failure(tmp_path):
    command = script_command(tmp_path, "sys.stdout.write('[' + sys.stdin.read() + ']')")
    settings = ai_settings(rewrite_command=command)
    text, note = postprocess.postprocess("raw", settings, True, opener=FakeOpener(chat("Clean.")), environ={})
    assert (text, note) == ("[Clean.]", "AI cleaned; rewritten")
    failing = FakeOpener(error=urllib.error.URLError("refused"))
    text, note = postprocess.postprocess("raw", ai_settings(), True, opener=failing, environ={})
    assert text == "raw" and note.startswith("AI skipped: AI service unreachable")


def test_postprocess_without_ai_never_contacts_the_network():
    opener = FakeOpener(error=AssertionError("network used"))
    assert postprocess.postprocess("raw", Settings(), False, opener=opener, environ={}) == ("raw", "")
    assert opener.requests == []


def test_local_servers_bypass_system_proxies(monkeypatch):
    handlers = []
    monkeypatch.setattr(postprocess.urllib.request, "build_opener",
                        lambda *items: handlers.extend(items) or SimpleOpener())
    opener = postprocess.default_opener("http://localhost:11434/v1")
    assert opener == "no-proxy-open"
    assert isinstance(handlers[0], postprocess.urllib.request.ProxyHandler) and handlers[0].proxies == {}
    assert postprocess.default_opener("https://api.example.com/v1") is postprocess.urllib.request.urlopen


class SimpleOpener:
    open = "no-proxy-open"

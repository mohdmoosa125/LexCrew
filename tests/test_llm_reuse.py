"""llm.ask reuses the reply to an identical first-attempt request (2026-12-02 speed fix). No Ollama needed."""
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
sys.path[0:0] = [str(HOME), str(HOME / "core")]
import llm  # noqa: E402

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def setup_function(_):
    llm._SAME.clear()


def fake(monkeypatch, replies):
    calls = []
    monkeypatch.setattr(llm, "settings", lambda agent: {"provider": "ollama", "model": "m", "base_url": "u"})

    def reply(s, system, user, schema, temperature=0, seed=1, record=None):
        calls.append((user, temperature))
        value = replies.pop(0)
        if isinstance(value, Exception):
            raise value
        return value
    monkeypatch.setattr(llm, "_reply", reply)
    return calls


def test_same_request_is_asked_once(monkeypatch):
    calls = fake(monkeypatch, [{"ok": True}])
    assert llm.ask("CITE", "sys", "user", SCHEMA) == {"ok": True}
    assert llm.ask("CITE", "sys", "user", SCHEMA) == {"ok": True}
    assert len(calls) == 1


def test_reused_reply_is_a_copy(monkeypatch):
    fake(monkeypatch, [{"ok": True, "list": [1]}])
    first = llm.ask("CITE", "sys", "user", SCHEMA)
    first["list"].append(2)
    assert llm.ask("CITE", "sys", "user", SCHEMA)["list"] == [1]


def test_different_prompt_or_temperature_is_asked_again(monkeypatch):
    calls = fake(monkeypatch, [{"ok": True}, {"ok": False}, {"ok": True}])
    llm.ask("CITE", "sys", "user", SCHEMA)
    assert llm.ask("CITE", "sys", "other", SCHEMA) == {"ok": False}
    llm.ask("CITE", "sys", "user", SCHEMA, temperature=0.5)
    assert len(calls) == 3


def test_retry_reply_is_not_kept(monkeypatch):
    calls = fake(monkeypatch, [ValueError("bad"), {"ok": True}, {"ok": False}])
    assert llm.ask("CITE", "sys", "user", SCHEMA) == {"ok": True}       # from the warmer retry
    assert llm.ask("CITE", "sys", "user", SCHEMA) == {"ok": False}      # asked afresh, not reused
    assert len(calls) == 3

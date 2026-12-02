"""The optional Claude answer-writer (agents/scribe/claude_writer.py) and its place in the graph. Offline: the
Anthropic client is replaced by a stand-in; the real API is never called and no key is needed.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_claude_writer.py -q -p no:cacheprovider
"""
import json
from types import SimpleNamespace

import pytest

import anthropic
import answer_writer
import claude_writer
from jallad_graph import build_graph, run

S103 = ("103. Punishment for murder.— (1) Whoever commits murder shall be punished with death or imprisonment for "
        "life, and shall also be liable to fine.")
CASE = ("The rarest of rare cases doctrine requires that the death sentence be imposed only when the alternative "
        "option is unquestionably foreclosed.")


def state(**extra):
    return {"query": "What is the punishment for murder?",
            "case_file": {"facts": ["What is the punishment for murder?"], "question": "punishment for murder",
                          "missing": []},
            "warnings": [],
            "legal_result": {"status": "found", "notes": [], "hits": [
                {"origin": "pdf", "act": "The Bharatiya Nyaya Sanhita, 2023", "section": "103",
                 "heading": "Punishment for murder", "text": S103, "score": 0.9}]},
            "case_result": {"status": "found", "notes": [], "hits": [
                {"origin": "pdf", "title": "Bachan Singh v. State of Punjab", "citation": "(1980) 2 SCC 684",
                 "date": "1980-05-09", "paragraph": 209, "text": CASE, "role": "holding", "score": 0.8}]},
            **extra}


def reply(points, short="Murder is punished with death or life imprisonment, and a fine may be added.",
          not_covered=()):
    body = json.dumps({"short": short, "points": points, "not_covered": list(not_covered)})
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=body)])


GOOD = {"title": "Punishment for murder", "text": "A person who commits murder faces death or life imprisonment.",
        "source": "L1", "quote": "shall be punished with death or imprisonment for life"}
BAD = {"title": "Made up", "text": "Murder always gets the death penalty.", "source": "L1",
       "quote": "shall always be punished with death in every case"}


class FakeClient:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.answer


@pytest.fixture
def claude_on(monkeypatch):
    monkeypatch.setenv("LEXCREW_WRITER", "claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-real-key")
    monkeypatch.delenv("LEXCREW_CLAUDE_MODEL", raising=False)

    def use(client):
        monkeypatch.setattr(claude_writer, "_client", lambda: client)
        return client
    return use


def test_shape_matches_answer_writer(claude_on):
    client = claude_on(FakeClient(reply([GOOD, {**GOOD, "title": "Rare cases", "source": "C1",
                                                "text": "Death is given only when no other sentence will do.",
                                                "quote": "only when the alternative option is unquestionably "
                                                         "foreclosed"}])))
    written = claude_writer.write_with_claude(state())
    shape = {"version", "short", "points", "important", "citations", "unsimplified", "short_from", "short_source",
             "short_quote", "dropped_points", "coverage", "guard_removed"}       # what answer_writer._rewrite returns
    assert shape <= set(written)
    assert written["version"] == answer_writer.VERSION and written["writer"] == "claude"
    assert len(written["points"]) == 2 and written["dropped_points"] == 0
    for p in written["points"]:
        assert set(p) == {"title", "text", "source", "quote"}
    assert written["points"][0]["source"] == "Bharatiya Nyaya Sanhita, 2023 — Section 103"
    assert written["points"][1]["source"].startswith("Supreme Court of India, Bachan Singh")
    assert all(set(c) == {"name", "quotes"} for c in written["citations"])
    assert answer_writer.DISCLAIMER in written["important"]
    assert "SHORT ANSWER" in answer_writer.as_text(written)                       # the terminal view still works
    call = client.calls[0]                                                        # the request that was sent
    assert call["model"] == claude_writer.DEFAULT_MODEL
    assert call["output_config"]["format"]["schema"] == claude_writer.SCHEMA
    assert "Answer ONLY from what the LexCrew tools returned" in call["system"][0]["text"]   # server.py's rules
    assert "[L1]" in call["messages"][0]["content"] and "[C1]" in call["messages"][0]["content"]


def test_point_whose_quote_is_not_in_source_is_dropped(claude_on):
    claude_on(FakeClient(reply([BAD, GOOD])))
    written = claude_writer.write_with_claude(state())
    assert [p["text"] for p in written["points"]] == [GOOD["text"]]
    assert written["dropped_points"] == 1


def test_unknown_source_label_is_dropped(claude_on):
    claude_on(FakeClient(reply([{**GOOD, "source": "L9"}, GOOD])))
    assert len(claude_writer.write_with_claude(state())["points"]) == 1


def test_no_point_passes_refuses_cleanly(claude_on):
    claude_on(FakeClient(reply([BAD])))
    written = claude_writer.write_with_claude(state())
    assert written["points"] == [] and written["short"] == answer_writer.NOTHING
    assert "word for word" in written["withheld"]


def test_unsupported_act_in_short_answer_is_removed(claude_on):
    claude_on(FakeClient(reply([GOOD], short="Under the Arms Act, 1959 you go to jail. Murder is punished with "
                                             "death or life imprisonment.")))
    written = claude_writer.write_with_claude(state())
    assert "Arms Act" not in written["short"] and written["guard_removed"]


def test_api_error_raises_writer_error(claude_on):
    request = anthropic._exceptions.httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    claude_on(FakeClient(error=anthropic.APIConnectionError(request=request)))
    with pytest.raises(claude_writer.ClaudeWriterError):
        claude_writer.write_with_claude(state())


def test_refusal_stop_reason_raises(claude_on):
    claude_on(FakeClient(SimpleNamespace(stop_reason="refusal", content=[])))
    with pytest.raises(claude_writer.ClaudeWriterError):
        claude_writer.write_with_claude(state())


def test_no_key_raises(monkeypatch):
    monkeypatch.setenv("LEXCREW_WRITER", "claude")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(claude_writer.ClaudeWriterError):
        claude_writer.write_with_claude(state())


def test_env_unset_writer_not_wanted(monkeypatch):
    monkeypatch.delenv("LEXCREW_WRITER", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-real-key")
    assert not claude_writer.wanted() and not claude_writer.enabled()


# ------------------------------------------------------------------ in the graph (stand-in agents, real writer)

def searcher(result):
    def search(s):
        return {"hits": result["hits"]}
    return {"search": search}


def graph(claude_write=None):
    s = state()
    return build_graph(legal=searcher(s["legal_result"]), case=searcher(s["case_result"]),
                       as_text=answer_writer.as_text, claude_write=claude_write)


def test_graph_without_claude_is_unchanged():
    path, pauses, s = run(graph(), "no_claude", {})
    assert "claude_writer" not in path and "legal_analysis" in path and "answer_writer" in path
    assert not s.get("writer_warnings")


def test_graph_with_claude_skips_local_checks(claude_on):
    claude_on(FakeClient(reply([GOOD])))
    path, pauses, s = run(graph(claude_writer.write_with_claude), "claude_ok", {})
    assert "claude_writer" in path and "compliance" in path and path[-1] == "deliver"
    for local in ("legal_analysis", "opposing_counsel", "citation_checker", "answer_writer"):
        assert local not in path
    assert s["written"]["writer"] == "claude" and GOOD["text"] in s["final"]


def test_graph_api_error_falls_back_with_warning(claude_on):
    request = anthropic._exceptions.httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    claude_on(FakeClient(error=anthropic.APITimeoutError(request=request)))
    path, pauses, s = run(graph(claude_writer.write_with_claude), "claude_down", {})
    assert path.count("claude_writer") == 1
    assert "legal_analysis" in path and "citation_checker" in path and "answer_writer" in path
    assert any("could not be used" in w and "timed out" in w for w in s["warnings"])
    assert "test-not-a-real-key" not in json.dumps(s, default=str)               # the key never lands in state

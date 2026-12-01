"""Failure-mode tests for LexCrew's agents. No Ollama, no graphics card, no library: every failure is faked.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests -q -p no:cacheprovider

Tests marked REQUIRED describe behaviour the optimization brief asks for that the code may not have yet.
A failing test is a real gap, not something to skip.
"""
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import analysis            # noqa: E402
import answer_writer       # noqa: E402
import jallad_graph        # noqa: E402
import llm                 # noqa: E402

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


class FakeOllama:
    """Plays a list of replies to llm._request: dicts are Ollama answers, exceptions are raised."""

    def __init__(self, *replies):
        self.replies, self.bodies = list(replies), []

    def __call__(self, url, body=None):
        self.bodies.append(body)
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


def answer(content):
    return {"message": {"content": content}, "prompt_eval_count": 10, "eval_count": 3}


def http(code, text="error"):
    return urllib.error.HTTPError("http://127.0.0.1:11434/api/chat", code, text, {}, io.BytesIO(text.encode()))


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "settings", lambda agent: {"provider": "ollama", "model": "qwen2.5:7b",
                                                        "base_url": "http://127.0.0.1:11434"})


# ------------------------------------------------------------------ the Ollama door (llm.ask)

def test_ollama_unreachable_returns_none_and_is_logged(monkeypatch):
    fake = FakeOllama(urllib.error.URLError("refused"))
    monkeypatch.setattr(llm, "_request", fake)
    assert llm.ask("CITATION", "s", "u", SCHEMA) is None
    assert llm.CALLS[-1]["outcome"] == "unreachable"
    assert len(fake.bodies) == 1                       # nothing to retry against a stopped server


def test_ollama_http_500_retried_once_then_none(monkeypatch):
    fake = FakeOllama(http(500), http(500))
    monkeypatch.setattr(llm, "_request", fake)
    assert llm.ask("CITATION", "s", "u", SCHEMA) is None
    assert len(fake.bodies) == 2


def test_gpu_out_of_memory_500_then_success(monkeypatch):
    fake = FakeOllama(http(500, "CUDA error: out of memory"), answer('{"ok": true}'))
    monkeypatch.setattr(llm, "_request", fake)
    assert llm.ask("CITATION", "s", "u", SCHEMA) == {"ok": True}


def test_retry_is_warmer_than_first_try(monkeypatch):
    fake = FakeOllama(http(500, "prediction aborted, token repeat limit reached"), answer('{"ok": true}'))
    monkeypatch.setattr(llm, "_request", fake)
    llm.ask("CITATION", "s", "u", SCHEMA, temperature=0)
    assert fake.bodies[0]["options"]["temperature"] == 0 and fake.bodies[1]["options"]["temperature"] > 0


def test_invalid_json_retried_then_accepted(monkeypatch):
    fake = FakeOllama(answer("{not json"), answer('{"ok": false}'))
    monkeypatch.setattr(llm, "_request", fake)
    assert llm.ask("CITATION", "s", "u", SCHEMA) == {"ok": False}
    assert [c["outcome"] for c in list(llm.CALLS)[-2:]] == ["bad_json", "ok"]


def test_wrong_fields_twice_gives_none(monkeypatch):
    monkeypatch.setattr(llm, "_request", FakeOllama(answer('{"other": 1}'), answer('{"ok": "yes"}')))
    assert llm.ask("CITATION", "s", "u", SCHEMA) is None


def test_cloud_model_never_used(monkeypatch):
    monkeypatch.setattr(llm, "read_env", lambda: {"LLM_MODEL": "gpt-oss:120b-cloud"})
    monkeypatch.undo()                                   # settings() is faked above; check the real rule
    assert llm.CLOUD_MODEL.search("gpt-oss:120b-cloud")
    assert not llm.runs_here({"model": "qwen2.5:7b", "base_url": "http://example.com:11434"})


# ------------------------------------------------------------------ agents when the model fails

SOURCE = {"L1": {"kind": "law", "name": "Some Act, section 5", "heading": "Arrest", "page": 1, "strong": True,
                 "text": "No person shall be arrested except by an officer of the rank of inspector or above."}}
CLAIM = {"source": "L1", "quote": "No person shall be arrested except by an officer of the rank of inspector",
         "point": "Only an inspector or a higher officer may arrest a person."}


def test_citeproof_unavailable_is_not_a_legal_rejection(monkeypatch):
    """REQUIRED (Phase 2/5): a model failure must come back as 'verification unavailable', separately from
    claims the checker judged unsupported, so it is never counted or shown as a legal finding."""
    monkeypatch.setattr(analysis, "ask_model", lambda *a, **k: None)
    state = {"draft": {"claims": [CLAIM], "not_answered": "", "evidence": SOURCE}, "case_file": {"question": "q"}}
    result = analysis.check(state)
    assert not result["passed"]
    assert result.get("unavailable"), "model failure was filed as an ordinary rejection"
    assert not result["rejected"]


def test_insight_model_failure_is_marked(monkeypatch):
    """REQUIRED: when Insight cannot reach the model, the draft says so in a field, not only in prose."""
    monkeypatch.setattr(analysis, "ask_model", lambda *a, **k: None)
    state = {"case_file": {"question": "q", "understood": "q"},
             "legal_result": {"hits": [{"act": "Some Act", "section": "5", "heading": "h", "page": 1, "text": "t",
                                        "score": 0.9}]},
             "case_result": {"hits": []}}
    draft = analysis.analyse(state)
    assert draft["claims"] == []
    assert draft.get("status") == "model_unavailable"


def test_counterpoint_objecting_to_everything_sends_insight_back():
    node = jallad_graph.real_opposing(lambda s: {"objections": {CLAIM["point"]: "off topic"}, "conditions": [], "figures": []})
    out = node({"draft": {"claims": [CLAIM], "evidence": SOURCE}})
    assert out["problem"]["send_to"] == "legal_analysis" and out["feedback"]


def test_objection_survives_citeproof_label_cleanup(monkeypatch):
    """Counterpoint keys its objection by the drafted words; CiteProof cleans labels out of them."""
    monkeypatch.setattr(analysis, "check_claim", lambda c, ev, q="": ({**c, "source": "L1", "voice": ""}, ""))
    point = "Under L1, only an inspector can arrest."
    state = {"draft": {"claims": [{**CLAIM, "point": point}], "not_answered": "", "evidence": SOURCE},
             "opposing": {"objections": {point: "it is for a different situation"}, "conditions": [], "figures": []},
             "case_file": {"question": "q"}}
    state["verification"] = analysis.check(state)
    view = analysis.view(state)
    assert not view["points"] and view["set_aside"]


# ------------------------------------------------------------------ Scribe

FACT = {"summary": "Only an inspector or a higher officer may arrest a person.", "quote": CLAIM["quote"],
        "source": "Some Act, section 5", "heading": "Arrest", "type": "law", "notes": []}


@pytest.mark.parametrize("bad", ['{"title": "Arrest}", "text": "The police can arrest a嫌疑人."}',
                                 '{"title": "Arrest", "text": "According to section 5 of the Act, only an inspector may arrest."}'])
def test_scribe_corrupt_rewrite_falls_back_to_checked_statement(monkeypatch, bad):
    monkeypatch.setattr(answer_writer, "ask_model", lambda *a, **k: json.loads(bad))
    title, text, left = answer_writer.one_point(FACT)
    assert text == "Only an inspector or a higher officer may arrest a person."
    assert not answer_writer.NOT_ENGLISH.search(text) and not answer_writer.SOURCE_TALK.search(text)


def test_scribe_never_shows_citation_talk_from_a_quote(monkeypatch):
    monkeypatch.setattr(answer_writer, "ask_model", lambda *a, **k: None)
    fact = {**FACT, "summary": None, "quote": "The directions issued in Arnesh Kumar (supra) read thus:- 10. We are"}
    title, text, left = answer_writer.one_point(fact)
    assert text == ""


def test_scribe_with_no_checked_point_refuses():
    state = {"case_file": {"question": "q"}, "draft": {"claims": [], "not_answered": "", "evidence": {}},
             "verification": {"passed": [], "words_only": [], "rejected": []}}
    written = answer_writer.rewrite(state)
    assert written["short"] == answer_writer.NOTHING and written["withheld"]


def test_foreign_law_question_refused_by_code():
    written = answer_writer.rewrite({"case_file": {"question": "q", "foreign": "the United Kingdom"}})
    assert "Indian law" in written["short"] and not written["points"]


# ------------------------------------------------------------------ the graph (stand-ins, no models)

def test_graph_routes_including_missing_results_and_failed_search():
    jallad_graph.route_tests()          # nothing found, search failed, send-backs, lawyer, chat turns

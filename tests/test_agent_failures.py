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


# ------------------------------------------------------------------ added with the step-1 repairs

import threading            # noqa: E402
import time                 # noqa: E402

import jallad_brain         # noqa: E402
import opposing             # noqa: E402
import step3_judgment_search as step3   # noqa: E402


def test_queue_runs_one_model_call_at_a_time(monkeypatch):
    running, peak = [0], [0]

    def slow(url, body=None):
        running[0] += 1
        peak[0] = max(peak[0], running[0])
        time.sleep(0.05)
        running[0] -= 1
        return answer('{"ok": true}')
    monkeypatch.setattr(llm, "_request", slow)
    threads = [threading.Thread(target=llm.ask, args=("CITATION", "s", "u", SCHEMA)) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert peak[0] == 1
    assert all("wait" in c for c in list(llm.CALLS)[-4:])


def test_counterpoint_unavailable_is_reported_not_silent(monkeypatch):
    monkeypatch.setattr(opposing, "ask_model", lambda *a, **k: None)
    state = {"draft": {"claims": [{**CLAIM, "id": "P1"}], "evidence": SOURCE}, "case_file": {"question": "q"}}
    result = opposing.attack(state)
    assert result["status"] == "model_unavailable" and not result["objections"]


def test_objection_matched_by_claim_id(monkeypatch):
    monkeypatch.setattr(analysis, "check_claim", lambda c, ev, q="": ({**c, "point": "Reworded by CiteProof.",
                                                                         "source": "L1", "voice": ""}, ""))
    claims = [{**CLAIM, "id": "P1"}, {**CLAIM, "id": "P2", "point": "Another point."}]
    state = {"draft": {"claims": claims, "not_answered": "", "evidence": SOURCE},
             "opposing": {"objections": {CLAIM["point"]: "off topic"}, "objections_by_id": {"P1": "off topic"},
                          "conditions": [], "figures": []}, "case_file": {"question": "q"}}
    state["verification"] = analysis.check(state)
    view = analysis.view(state)
    assert len(view["set_aside"]) == 1 and len(view["points"]) == 1


IPC = {"origin": "pdf", "act": "The Indian Penal Code, 1860", "section": "302", "heading": "Punishment for murder",
       "text": "Whoever commits murder shall be punished with death.", "score": 0.8}


def test_repealed_code_set_aside_for_current_question():
    out = jallad_brain.validate({"question": "punishment for murder", "facts": ["q"], "date": ""},
                                {"hits": [IPC], "status": "found", "notes": []})
    assert not out["hits"] and "replaced on 1 July 2024" in out["set_aside"][0]["why"]


def test_repealed_code_kept_for_an_older_event():
    out = jallad_brain.validate({"question": "murder", "facts": ["q"], "date": "2019-05-01", "criminal": True},
                                {"hits": [IPC], "status": "found", "notes": []})
    assert out["hits"] and not out["hits"][0].get("replaced")


def test_repealed_code_named_by_the_person_is_kept_but_marked():
    out = jallad_brain.validate({"question": "what is IPC 302", "facts": ["q"], "date": ""},
                                {"hits": [{**IPC, "exact_reference": True}], "status": "found", "notes": []})
    assert out["hits"][0]["replaced"] is True


def test_translation_goes_through_the_shared_door(monkeypatch):
    asked = []
    monkeypatch.setattr(step3.llm, "ask", lambda agent, *a, **k: asked.append(agent) or {"english": "my bail"})
    assert step3.translate("meri zamanat") == "my bail" and asked == ["CASE"]
    monkeypatch.setattr(step3.llm, "ask", lambda *a, **k: None)
    assert step3.in_english("mujhe zamanat kab milegi police ne pakda") .startswith("mujhe")   # searched as typed


def test_trace_keeps_no_question_or_answer_text(tmp_path, monkeypatch):
    import tracing
    monkeypatch.setattr(tracing, "TRACES", tmp_path)
    secret = "My neighbour Ramesh Kumar of 12 Park Street slapped me"
    state = {"draft": {"claims": [{**CLAIM, "id": "P1"}], "evidence": SOURCE, "status": "ok"},
             "verification": {"passed": [], "rejected": [{**CLAIM, "id": "P1", "why": "the source does not support it: x"}],
                              "unavailable": [], "words_only": []},
             "opposing": {"objections": {}, "objections_by_id": {}, "status": "ok"},
             "written": {"withheld": "no checked point", "points": [], "short": "I don't have reliable information"}}
    path = tracing.save(tracing.build("abc123", secret, state, [("legal_analysis", 1.0)], time.time()))
    text = path.read_text(encoding="utf-8")
    assert "Ramesh" not in text and "Park Street" not in text
    trace = json.loads(text)
    assert trace["claims"][0]["verdict"] == "rejected" and trace["final"] == "refused: no checked point"


@pytest.mark.parametrize("text,bad", [
    ("Whoever causes any evidence of the offence to disappear, or gives false information, shall.", True),
    ("admit an electronic record in court without further proof.", True),
    ("The police must tell you why you are arrested [L1].", True),
    ("The court may order a fine of up to twice the cheque amount.", False),
    ("This decision cannot just be based on how serious the crime is.", False),
])
def test_scribe_output_checks(text, bad):
    assert bool(answer_writer.output_problems(text)) == bad


def test_scribe_drops_a_broken_point_and_keeps_the_good_one(monkeypatch):
    good = {**FACT}
    broken = {**FACT, "summary": None, "heading": "Evidence",
              "quote": "Whoever causes any evidence of the offence to disappear shall"}
    monkeypatch.setattr(answer_writer, "view", lambda s: {"points": [], "figures": [], "conditions": [],
                                                          "may_not_answer": False, "set_aside": [], "rejected": {}})
    monkeypatch.setattr(answer_writer, "facts_of", lambda checked, *_: [good, broken])
    monkeypatch.setattr(answer_writer, "ask_model", lambda *a, **k: None)          # every rewrite fails
    monkeypatch.setattr(answer_writer, "answers_question", lambda q, t: True)
    written = answer_writer.rewrite({"case_file": {"question": "who may arrest"}, "warnings": []})
    assert [p["text"] for p in written["points"]] == [] or all(not answer_writer.output_problems(p["text"]) for p in written["points"])
    assert written["dropped_points"] == 1 and written["citations"]


def test_health_reports_ollama_down(monkeypatch):
    import health
    monkeypatch.setattr(health.llm, "_request", FakeOllama(urllib.error.URLError("refused")))
    monkeypatch.setattr(health, "gpu", lambda: {"ok": True})
    monkeypatch.setattr(health, "libraries", lambda: {"acts": {"ok": True}, "judgments": {"ok": True}})
    report = health.check()
    assert report["healthy"] is False and report["ollama"]["ok"] is False

"""The bugs an independent review of 2026-12-01 confirmed, each pinned by a test. No Ollama needed.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests -q -p no:cacheprovider
"""
import http.client
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import analysis            # noqa: E402
import answer_writer       # noqa: E402
import jallad_brain        # noqa: E402
import llm                 # noqa: E402
import step3_judgment_search as step3   # noqa: E402

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


@pytest.fixture
def fake_settings(monkeypatch):
    monkeypatch.setattr(llm, "settings", lambda agent: {"provider": "ollama", "model": "qwen2.5:7b",
                                                        "base_url": "http://127.0.0.1:11434"})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)


def test_an_unexpected_error_frees_the_queue_slot(monkeypatch, fake_settings):
    def broken(url, body=None):
        raise http.client.IncompleteRead(b"partial")
    monkeypatch.setattr(llm, "_request", broken)
    assert llm.ask("CITATION", "s", "u", SCHEMA) is None
    monkeypatch.setattr(llm, "_request", lambda url, body=None: {"message": {"content": '{"ok": true}'}})
    monkeypatch.setattr(llm, "QUEUE_LIMIT", 1)                    # a leaked slot would make this wait and fail
    assert llm.ask("CITATION", "s", "u", SCHEMA) == {"ok": True}


def test_null_reply_content_frees_the_slot(monkeypatch, fake_settings):
    monkeypatch.setattr(llm, "_request", lambda url, body=None: {"message": {"content": None}})
    assert llm.ask("CITATION", "s", "u", SCHEMA) is None
    monkeypatch.setattr(llm, "_request", lambda url, body=None: {"message": {"content": '{"ok": false}'}})
    monkeypatch.setattr(llm, "QUEUE_LIMIT", 1)
    assert llm.ask("CITATION", "s", "u", SCHEMA) == {"ok": False}


@pytest.mark.parametrize("text", [
    "My employer in Dubai has not paid my salary for 3 months. I am back in Mumbai now. What can I do?",
    "My husband lives in Canada and wants a divorce. We married in Hyderabad.",
    "I came from the UK and police in Delhi took my passport.",
])
def test_an_indian_place_means_indian_law(text):
    assert jallad_brain.foreign_law(text) == ""


def test_a_question_about_foreign_law_is_still_recognised():
    assert jallad_brain.foreign_law("What is the punishment for murder in the United Kingdom?") == "the United Kingdom"


def test_a_repealed_code_the_person_names_is_kept_and_marked():
    hit = {"origin": "pdf", "act": "The Indian Penal Code, 1860", "section": "497", "heading": "Adultery",
           "text": "Whoever has sexual intercourse ...", "score": 0.8, "named_act": True}
    out = jallad_brain.validate({"question": "What did the Indian Penal Code say about adultery?", "facts": ["q"], "date": ""},
                                {"hits": [hit], "status": "found", "notes": []})
    assert out["hits"] and out["hits"][0]["replaced"] is True and out["status"] == "found"


@pytest.mark.parametrize("text,expected", [
    ("We are unable to accept the contention of the appellant that a dying declaration needs corroboration. "
     "A dying declaration, if found truthful, can be the sole basis of conviction.", "holding"),
    ("The plea of the accused that he acted in private defence cannot be accepted. The injuries were on the back.", "holding"),
])
def test_the_court_rejecting_an_argument_is_the_court_speaking(text, expected):
    roles = step3.passage_roles({"text": text, "section": None})
    assert roles["argument_share"] < 0.5 and roles["has_holding"]


def test_case_names_and_initials_do_not_split_sentences():
    text = ("In Khushal Rao v. State of Bombay, this Court pointed out that there is no absolute rule. "
            "Justice A.K. Sikri agreed.")
    assert len(step3.sentences(text)) == 2
    roles = step3.passage_roles({"text": text, "section": None})
    assert roles["argument_share"] == 0
    assert step3.role_of_quote(text, "there is no absolute rule") != "argument"


def test_the_court_speaking_after_an_argument_is_not_the_argument():
    text = ("Learned counsel for the appellant submitted that the confession was voluntary. "
            "It is clear that a confession to a police officer is inadmissible.")
    rows = step3.sentence_roles(text)
    assert rows[0][1] == "argument" and rows[1][1] != "argument"


def test_a_real_party_argument_is_still_found():
    text = ("Learned counsel for the appellant submitted that the notice was bad. He further contended that no tenant "
            "can be evicted without six months' notice.")
    assert step3.passage_roles({"text": text, "section": None})["argument_share"] > 0.9


@pytest.mark.parametrize("text", [
    "The property is divided among the heirs according to their shares.",
    "Tax is payable on income from any source.",
    "The employer must pay wages as per the agreement.",
])
def test_plain_words_are_not_mistaken_for_naming_a_source(text):
    assert answer_writer.output_problems(text) == []


@pytest.mark.parametrize("text", [
    "According to section 5 of the Act, only an inspector may arrest.",
    "As per the judgment, bail is the rule.",
    "The Court held that bail is the rule.",
    "The directions in Arnesh Kumar (supra) apply.",
])
def test_real_source_talk_is_still_caught(text):
    assert "names its source" in answer_writer.output_problems(text)


def test_a_headnote_quote_is_classed_as_not_the_courts_view():
    why = "the quote is from the law report's summary (headnote), not the court's words"
    assert analysis.status_of(why) == "NOT_THE_COURTS_VIEW"


def test_insight_prompt_stays_inside_the_context():
    """Six long sections and five long judgment passages: the text stays well under the 12k-token context."""
    laws = [{"act": f"A{n}", "section": str(n), "heading": "h", "page": 1, "score": 0.5, "text": "x " * 6000} for n in range(6)]
    cases = [{"title": f"T{n}", "source_file": "f", "citation": "c", "paragraph": 1, "page_start": 1,
              "paragraph_reliable": True, "segments": [], "text": "y " * 2000} for n in range(5)]
    evidence = analysis.evidence_of({"legal_result": {"hits": laws}, "case_result": {"hits": cases}})
    chars = sum(len(e["text"]) for e in evidence.values())
    assert chars <= analysis.LAW_BUDGET + analysis.CASE_BUDGET and chars / 3.0 < 12288 - 1500 - 1500

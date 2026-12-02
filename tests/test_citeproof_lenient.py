"""CiteProof's relevance ("fit") check is lenient only for the best-scored Act section and leading cases; every
quote / number check stays strict. Insight drafts up to 6 claims (8 and forced top-source claims were reverted).
Offline: the model's replies are mocked; no Ollama, no library.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_citeproof_lenient.py -q -p no:cacheprovider
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in [ROOT, ROOT / "core", *(d for d in (ROOT / "agents").iterdir() if d.is_dir())]:
    sys.path.insert(0, str(p))
sys.dont_write_bytecode = True

import analysis            # noqa: E402

TOP_TEXT = ("A person convicted of any offence and sentenced to imprisonment for not less than two years shall be "
            "disqualified from the date of such conviction for contesting an election.")
LOW_TEXT = ("A person convicted of any offence and sentenced to imprisonment for not less than two years shall be "
            "disqualified from holding the office of a member of a co-operative society.")
QUOTE = "sentenced to imprisonment for not less than two years shall be disqualified"
QUESTION = "Is a person convicted and sentenced to imprisonment disqualified from contesting an election?"


def law(label, text, score):
    return {"id": label, "kind": "law", "name": f"Some Act, section {label}", "heading": "Disqualification",
            "page": 1, "paragraph": None, "text": text, "score": score, "strong": True,
            "authority": {"type": "Act", "named_by_person": False}}


def evidence():
    return {"L1": law("L1", TOP_TEXT, 0.9), "L2": law("L2", LOW_TEXT, 0.2)}


def fake_model(fits):
    """Support check passes; the fit check says the section does not govern (or does, when `fits`)."""
    def ask(system, user, schema, agent=None):
        if system is analysis.SUPPORT_SYSTEM:
            return {"verdict": "supported", "missing": "", "misleading_without_it": False, "reason": "ok"}
        if system is analysis.FIT_SYSTEM:
            return {"applies": fits, "answers": fits, "reason": "different situation"}
        raise AssertionError("unexpected model call")
    return ask


def claim(label, quote=QUOTE):
    return {"id": "P1", "source": label, "quote": quote,
            "point": "A person sentenced to imprisonment for not less than two years is disqualified."}


def test_max_claims_is_back_to_6():
    assert analysis.MAX_CLAIMS == 6
    assert analysis.ANALYSIS_SCHEMA["properties"]["claims"]["maxItems"] == 6
    assert "up to 6 claims" in analysis.ANALYSIS_SYSTEM
    assert not hasattr(analysis, "top_up")          # forced top-source claims were reverted (2026-12-02)


def test_fit_fail_on_top_source_passes_with_caution(monkeypatch):
    monkeypatch.setattr(analysis, "ask_model", fake_model(False))
    verified, why = analysis.check_claim(claim("L1"), evidence(), QUESTION)
    assert why == ""
    assert "may not fit your situation exactly" in verified["caution"]
    assert verified["fit_doubt"].startswith("the section does not govern")


def test_fit_fail_on_low_source_still_rejects(monkeypatch):
    monkeypatch.setattr(analysis, "ask_model", fake_model(False))
    verified, why = analysis.check_claim(claim("L2"), evidence(), QUESTION)
    assert verified is None
    assert why.startswith("the section does not govern")


def test_quote_not_in_source_still_rejects_on_top_source(monkeypatch):
    monkeypatch.setattr(analysis, "ask_model", fake_model(False))
    verified, why = analysis.check_claim(claim("L1", "shall be disqualified for life from every public office"),
                                         evidence(), QUESTION)
    assert verified is None
    assert why == "the quote is not in the source word for word"


def test_number_not_in_source_still_rejects_on_top_source(monkeypatch):
    monkeypatch.setattr(analysis, "ask_model", fake_model(False))
    c = {**claim("L1"), "point": "A person sentenced for six years is disqualified."}
    verified, why = analysis.check_claim(c, evidence(), QUESTION)
    assert verified is None and why.startswith("it states a number")


def test_leading_case_is_privileged_but_ordinary_case_is_not():
    ev = {"C1": {"kind": "case", "score": 0.4, "legal_score": 0.55, "leading_for": "right to livelihood"},
          "C2": {"kind": "case", "score": 0.6, "legal_score": 0.62, "leading_for": ""}}
    assert analysis.privileged("C1", ev)
    assert not analysis.privileged("C2", ev)


def test_caution_shown_in_view():
    ev = evidence()
    state = {"draft": {"evidence": ev, "not_answered": ""},
             "verification": {"passed": [{**claim("L1"), "caution": analysis.FIT_CAUTION}], "words_only": [],
                              "rejected": []}}
    notes = analysis.view(state)["points"][0]["notes"]
    assert analysis.FIT_CAUTION in notes


def test_common_question_words_do_not_reject():
    source = {"text": "No person shall be deprived of his life or personal liberty.", "name": "Constitution, Art 21",
              "heading": "Protection of life"}
    assert analysis.topic_not_in_source("Is it legally allowed?", "It is legally allowed only by law.", source) == ""
    assert analysis.topic_not_in_source("What about sedition?", "Sedition is an offence.", source) == '"sedition"'

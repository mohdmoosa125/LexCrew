"""Owner's v4 design (2026-12-02): a judgment is not forced into every answer.

- LexScan/CaseTrace keeps a judgment passage only at legal score >= 0.65, unless it is a checked leading case or
  the person named it.
- Insight puts law points first when a law section scores >= 0.6 and no court is asked about. (Forced claims from
  the top sources were reverted on 2026-12-02.)
Offline: no model, no library (the judgment search is a stub).
"""
import pytest

import analysis


def hit(title, score, legal=None, leading=""):
    text = "The court held that the accused must be given a fair hearing before any order is passed against him."
    return {"score": score, "legal_score": legal, "leading_for": leading, "title": title, "citation": "[2000] 1 S.C.R. 1",
            "date": "2000-01-01", "paragraph": 5, "page_start": 3, "source_file": f"{title[:5]}.pdf", "text": text,
            "quoted_share": 0.0, "looks_like_argument": False, "paragraph_reliable": True,
            "segments": [{"kind": "court", "text": text}]}


@pytest.fixture
def researchers():
    return pytest.importorskip("researchers")       # needs legal_rag from C:\RAG System (no model is loaded)


def searcher(researchers, found):
    r = object.__new__(researchers.Researchers)
    r.judgments = type("Library", (), {"search": lambda self, question, k: list(found)})()
    return r


# ----------------------------------------------------------------- the 0.65 gate (researchers._search_cases)

def test_weak_judgments_are_dropped_for_a_statute_question(researchers):
    found = [hit("Ramesh Kumar v. State of Punjab", 0.45, 0.50), hit("Suresh Lal v. Union of India", 0.62),
             hit("Mohan Das v. State of Bihar", 0.60, 0.70)]
    hits, notes = searcher(researchers, found)._search_cases("my phone was stolen", "is phone theft a crime")
    assert [h["title"] for h in hits] == ["Mohan Das v. State of Bihar"]      # legal score 0.70 passes
    assert hits[0]["legal_score"] == 0.7
    assert notes and "2 judgment passage(s)" in notes[0]


def test_leading_case_kept_at_0_6(researchers):
    found = [hit("Mithu v. State of Punjab", 0.45, 0.60, leading="mandatory death sentence")]
    hits, _ = searcher(researchers, found)._search_cases("", "is a mandatory death sentence valid")
    assert len(hits) == 1 and hits[0]["leading_for"] == "mandatory death sentence"


def test_a_judgment_the_person_named_is_kept(researchers):
    found = [hit("Kesavananda Bharati Sripadagalvaru v. State of Kerala", 0.40, 0.45)]
    hits, notes = searcher(researchers, found)._search_cases(
        "", "what did the Supreme Court hold in Kesavananda")
    assert len(hits) == 1 and notes == []


def test_party_words_like_state_or_police_do_not_count_as_naming(researchers):
    assert not researchers.named_in("can the police in the state arrest me", "Police Commissioner v. State of Kerala")
    assert researchers.named_in("Maneka Gandhi case on passports", "Maneka Gandhi v. Union of India")


def test_at_most_case_hits_are_kept(researchers):
    found = [hit(f"Party{n} v. State", 0.9) for n in range(researchers.CASE_HITS + 3)]
    hits, _ = searcher(researchers, found)._search_cases("", "q")
    assert len(hits) == researchers.CASE_HITS


# ----------------------------------------------------------------- Insight: when a judgment claim is required

def law(score):
    return {"kind": "law", "text": "Whoever commits theft shall be punished with imprisonment.", "score": score}


def case(score, legal=None, leading=""):
    return {"kind": "case", "text": "The court held.", "score": score, "legal_score": legal, "leading_for": leading}


def test_statute_question_puts_law_first():
    ev = {"L1": law(0.9), "L2": law(0.7), "C1": case(0.66, 0.70)}
    assert analysis.statute_first(ev, "Is phone theft a crime?")


def test_question_about_a_named_case_does_not_put_law_first():
    ev = {"L1": law(0.3), "C1": case(0.4, 0.45)}
    assert not analysis.statute_first(ev, "What did the Supreme Court hold in Kesavananda?")


@pytest.mark.parametrize("question", ["What is the case law on bail for murder?", "Any precedent on this?",
                                      "Explain Maneka Gandhi v. Union of India", "the ruling on dowry deaths"])
def test_court_words_are_recognised(question):
    assert analysis.asks_about_courts(question)
    assert not analysis.statute_first({"L1": law(0.9), "C1": case(0.7)}, question)


def test_forced_top_source_claims_are_gone():
    """Forced claims from the top sources were reverted on 2026-12-02 (blind grading showed harm)."""
    for name in ("top_sources", "top_up", "_missing_top", "judgment_required", "TOP_UP_SYSTEM"):
        assert not hasattr(analysis, name)


def test_analyse_puts_law_points_first_and_does_not_ask_for_a_judgment(monkeypatch):
    calls = []

    def ask(system, user, schema, agent=None):
        calls.append(user)
        return {"claims": [{"source": "C1", "quote": "The court held.", "point": "Courts held so."},
                           {"source": "L1", "quote": "Whoever commits theft", "point": "Theft is punished."}],
                "not_answered": ""}
    monkeypatch.setattr(analysis, "ask_model", ask)
    monkeypatch.setattr(analysis, "sources_left_out", lambda state: [])
    ev = {"L1": {**law(0.9), "id": "L1", "name": "BNS, section 303", "heading": ""},
          "C1": {**case(0.66, 0.70), "id": "C1", "name": "A v. B", "heading": ""}}
    monkeypatch.setattr(analysis, "evidence_of", lambda state: ev)
    out = analysis.analyse({"case_file": {"question": "Is phone theft a crime?"}})
    assert len(calls) == 1                                  # one request, no extra top-up call
    assert "scored best" not in calls[0]
    assert [c["source"] for c in out["claims"]] == ["L1", "C1"] and out["claims"][0]["id"] == "P1"

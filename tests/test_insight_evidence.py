"""Insight (agents/insight/analysis.py): how judgments are shown to the drafting model (step 3, 2026-12-02).
The blame reports showed the right judgment was often found but no point was drafted from it. No Ollama needed."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import analysis            # noqa: E402


def _case(title, score, legal_score=None, leading_for="", has_holding=False):
    return {"title": title, "source_file": f"{title}.pdf", "citation": "2020 INSC 1", "paragraph": 5, "page_start": 1,
            "paragraph_reliable": True, "segments": [], "text": f"{title} passage text.", "score": score,
            "legal_score": legal_score, "leading_for": leading_for, "has_holding": has_holding}


def _state(cases, laws=()):
    return {"legal_result": {"hits": list(laws)}, "case_result": {"hits": cases}}


def test_judgments_are_numbered_by_their_legal_score():
    cases = [_case("A", 0.95, 0.95), _case("B", 0.90, 1.05, leading_for="anticipatory bail"), _case("C", 0.97, None)]
    evidence = analysis.evidence_of(_state(cases))
    assert [evidence[f"C{n}"]["name"].split(" (")[0] for n in (1, 2, 3)] == ["B", "C", "A"]


def test_left_out_list_follows_the_same_order():
    """sources_left_out zips the same ordered list with the same rooms: both must agree."""
    cases = [_case("A", 0.95, 0.95), _case("B", 0.90, 1.05)]
    assert [h["title"] for h in analysis._usable_cases(_state(cases))] == ["B", "A"]
    assert analysis.sources_left_out(_state(cases)) == []


def test_a_leading_case_is_labelled_with_its_topic():
    evidence = analysis.evidence_of(_state([_case("B", 0.9, 1.05, leading_for="anticipatory bail", has_holding=True)]))
    block = analysis.source_blocks(evidence)[0]
    assert "LEADING CASE on anticipatory bail" in block
    assert "THE COURT'S OWN RULING" in block


def test_the_prompt_lets_a_ruling_judgment_add_a_point_without_forcing_one():
    assert "may be a claim of its own" in analysis.ANALYSIS_SYSTEM
    assert "at most 3 claims from one source" in analysis.ANALYSIS_SYSTEM
    assert analysis.MAX_CLAIMS == 6
    assert "give one claim from it" in analysis.STATUTE_FIRST_NOTE
    assert "sections first" in analysis.STATUTE_FIRST_NOTE

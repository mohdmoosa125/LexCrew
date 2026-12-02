"""Scribe's code guards: an Act the sources do not support is removed; the law's own words instead of a silent
refusal; the best-scored point as the short answer. Offline: no model is called.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_scribe_guard.py -q -p no:cacheprovider
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import answer_writer as aw      # noqa: E402

SOURCES = ["The Bharatiya Nyaya Sanhita, 2023, section 318", "Bharatiya Nyaya Sanhita, 2023 — Section 318"]


def _point(text, source="Bharatiya Nyaya Sanhita, 2023 — Section 318"):
    return {"title": "Cheating", "text": text, "source": source, "quote": "q"}


def test_unsupported_act_sentence_is_removed():
    short = ("Cheating is punished with prison of up to seven years. "
             "Under the Consumer Protection Act, 2019 you may also claim compensation.")
    points = [_point("Cheating is punished with prison of up to seven years."),
              _point("The Information Technology Act, 2000 also applies to online fraud.")]
    new_short, kept, removed = aw.guard_unsupported_law(short, points, SOURCES, [])
    assert new_short == "Cheating is punished with prison of up to seven years."
    assert [i for i, _ in kept] == [0]
    assert any("Consumer Protection Act, 2019" in r for r in removed)
    assert any("Information Technology Act, 2000" in r for r in removed)


def test_old_code_after_2024_is_marked_replaced():
    short = "Cheating was punished under the Indian Penal Code with up to seven years."
    new_short, kept, removed = aw.guard_unsupported_law(short, [], SOURCES, ["some other warning"])
    assert "Indian Penal Code (replaced on 1 July 2024 by the Bharatiya Nyaya Sanhita)" in new_short
    assert removed == ["marked as replaced: Indian Penal Code"]
    # before 1 July 2024 and not a source: removed like any other unsupported law
    gone, _, removed = aw.guard_unsupported_law(short, [], SOURCES, ["EVENT BEFORE 1 JULY 2024"])
    assert gone == "" and removed and "Indian Penal Code" in removed[0]


def test_supported_act_stays():
    short = "Under the Bharatiya Nyaya Sanhita, cheating is punished with prison of up to seven years."
    points = [_point("The Industrial Disputes Act, 1947 lets a worker raise a dispute.",
                     "Industrial Disputes Act, 1947 — Section 2A")]
    sources = SOURCES + ["The Industrial Disputes Act, 1947, section 2A"]
    new_short, kept, removed = aw.guard_unsupported_law(short, points, sources, [])
    assert new_short == short and len(kept) == 1 and removed == []
    # an abbreviation of a used Act stays too
    assert aw.guard_unsupported_law("A cheque case goes under the NI Act.", [],
                                    ["Negotiable Instruments Act, 1881, section 138"], [])[2] == []


def test_law_words_fallback_is_verbatim_and_keeps_withheld():
    text = "Whoever cheats shall be punished with imprisonment of either description for a term which may " \
           "extend to three years, or with fine, or with both. " + "More words of the section. " * 40
    state = {"case_file": {"question": "q"}, "warnings": [],
             "draft": {"evidence": {"L1": {"kind": "law", "name": "Bharatiya Nyaya Sanhita, 2023, section 318",
                                           "heading": "Cheating", "text": text, "score": 0.8}}},
             "verification": {"passed": [{"source": "L1", "quote": "Whoever cheats"}]}}
    written = aw.law_words_answer(state, "the checked points do not answer the question asked")
    assert written["short"] == aw.LAW_WORDS_SHORT
    assert written["withheld"] == "the checked points do not answer the question asked"
    point = written["points"][0]
    assert len(point["quote"]) <= aw.LAW_WORDS_MAX and point["text"] == point["quote"]
    assert point["quote"] in " ".join(text.split())                  # the law's own words, nothing added
    assert point["source"] == "Bharatiya Nyaya Sanhita, 2023 — Section 318"
    # nothing with text: no law-words answer, so the refusal stands
    assert aw.law_words_answer({"case_file": {}, "warnings": []}, "x") is None
    assert aw.refuse_or_law_words({"case_file": {}, "warnings": []}, "x")["short"] == aw.NOTHING


def test_short_answer_borrows_the_best_scored_point():
    points = [_point("First rule applies here."), _point("Second rule applies here.")]
    assert aw.best_point(points, [0.2, 0.9], [True, True]) == 1
    assert aw.best_point(points, [None, None], [True, True]) == 0          # no scores: the old behaviour
    state = {"legal_result": {"hits": [{"act": "Some Act", "section": "5", "score": 0.7}]}, "case_result": {"hits": []}}
    assert aw.source_score(state, "Some Act, section 5") == 0.7 and aw.source_score(state, "Other") is None

"""The checked list of leading judgments (library/judgments/leading_judgments.jsonl) and the final list of
judgment search (judgments_aws/search.py), without models, the judgment database or Ollama (2026-12-02)."""
import importlib.util
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

HOME = Path(__file__).resolve().parents[1]


@pytest.fixture
def search(monkeypatch):
    """judgments_aws/search.py with its heavy neighbours (models, citation reader) replaced by empty modules."""
    for name in ("step3_judgment_search", "leading"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    spec = importlib.util.spec_from_file_location("search_under_test", HOME / "judgments_aws" / "search.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def curated_for(search, question, curated=None):
    me = SimpleNamespace(curated=search.load_curated() if curated is None else curated)
    return search.BigJudgmentSearch.curated_for(me, question)


# A person's question -> the leading judgment the checked list must offer for it (lines added 2026-12-02).
SAMPLES = [
    ("When can a court summon someone not named in the chargesheet to be tried with the accused?",
     "sc:2014_2_1_70_EN"),                                     # Hardeep Singh v. State of Punjab
    ("Can a rapist be convicted only on the testimony of the victim without other evidence?",
     "sc:1996_1_532_556_EN"),                                  # State of Punjab v. Gurmit Singh
    ("If a man breaks a promise to marry after a sexual relationship, is it always rape?",
     "sc:2019_11_423_443_EN"),                                 # Pramod Suryabhan Pawar
    ("My brother was arrested 100 days ago and the police still have not filed the chargesheet. Can he get bail?",
     "sc:2020_12_875_914_EN"),                                 # Bikramjit Singh (default bail)
    ("My father died in 2010. Do I, as a daughter, get a share in our Hindu joint family property?",
     "sc:2020_10_135_237_EN"),                                 # Vineeta Sharma
]


@pytest.mark.parametrize("question,case_id", SAMPLES)
def test_checked_list_offers_the_leading_case(search, question, case_id):
    if not search.CURATED.exists():
        pytest.skip("the checked list of leading judgments is not on this computer")
    assert case_id in curated_for(search, question)


def test_a_second_area_name_for_the_same_judgment_is_used(search, tmp_path, monkeypatch):
    rows = [{"sub_area": "basic structure", "case_id": "sc:A", "in_db": True, "holding_one_line": "first"},
            {"sub_area": "amend constitution limits", "case_id": "sc:A", "in_db": True, "holding_one_line": "second"},
            {"sub_area": "amend constitution limits", "case_id": "sc:B", "in_db": True},
            {"sub_area": "not in the library", "case_id": "sc:C", "in_db": False}]
    listed = tmp_path / "leading.jsonl"
    listed.write_text("\n".join(json.dumps(r) for r in rows) + "\n\n", encoding="utf-8")
    monkeypatch.setattr(search, "CURATED", listed)
    curated = search.load_curated()
    assert set(curated) == {"sc:A", "sc:B"}
    assert curated["sc:A"]["holding"] == "first" and curated["sc:A"]["sub_area"] == "basic structure"
    assert len(curated["sc:A"]["names"]) == 2
    # before 2026-12-02 the second line of sc:A was ignored, so only sc:B was found for these words
    assert curated_for(search, "What are the limits on how Parliament can amend the Constitution?",
                       curated) == ["sc:A", "sc:B"]                # sc:A is listed first for that area (rank 0)
    assert curated_for(search, "Can Parliament change the basic structure?", curated) == ["sc:A"]


def test_old_style_entries_without_names_still_match(search):
    curated = {"sc:X": {"sub_area": "living will", "stems": search._stems("living will"), "rank": 0}}
    assert curated_for(search, "Can I make a living will?", curated) == ["sc:X"]


def passages(*names, leading=None):
    return [{"case_id": n, "leading_for": "area" if n == leading else None} for n in names]


def test_one_passage_per_judgment_when_a_leading_case_is_present(search):
    items = passages("a", "a", "b", "lead", "b", "c", "d", "e", leading="lead")
    assert [r["case_id"] for r in search.distinct_first(items, 5)] == ["a", "b", "lead", "c", "d"]


def test_two_passages_per_judgment_without_a_leading_case(search):
    items = passages("a", "a", "a", "b", "b", "c")
    assert [r["case_id"] for r in search.distinct_first(items, 5)] == ["a", "a", "b", "b", "c"]


def test_a_given_per_case_is_kept(search):
    items = passages("a", "a", "lead", "lead", "b", leading="lead")
    assert [r["case_id"] for r in search.distinct_first(items, 5, per_case=2)] == ["a", "a", "lead", "lead", "b"]
    by_citation = [{"citation": "X", "case_id": "1"}, {"citation": "X", "case_id": "2"}, {"case_id": "3"}]
    kept = search.distinct_first(by_citation, 5, 1, key=lambda r: r.get("citation") or r["case_id"])
    assert [r["case_id"] for r in kept] == ["1", "3"]


def scored(*pairs, leading=()):
    return [{"case_id": n, "legal_score": s, "leading_for": "area" if n in leading else None} for n, s in pairs]


def test_the_area_leading_case_keeps_a_place_although_ranked_low(search):
    # 2026-12-02 step 2: a scanned old leading case scored 0.2 against 0.98 for recent restatements and was lost
    items = scored(("a", .99), ("b", .98), ("c", .97), ("d", .96), ("e", .95), ("lead", .35), leading={"lead"})
    kept = search.keep_curated(items, 5, None, ["lead"])
    assert [r["case_id"] for r in kept] == ["a", "b", "c", "d", "lead"]          # the lowest one ("e") gave way


def test_keep_curated_changes_nothing_without_a_match_or_when_already_present(search):
    items = scored(("a", .9), ("lead", .8), ("b", .7), leading={"lead"})
    assert search.keep_curated(items, 2, None, []) == search.distinct_first(items, 2)
    assert [r["case_id"] for r in search.keep_curated(items, 2, None, ["lead"])] == ["a", "lead"]
    # a wanted case the search never offered (e.g. overruled, not in the library) is simply not added
    assert [r["case_id"] for r in search.keep_curated(items, 2, None, ["missing"])] == ["a", "lead"]


def test_two_area_leading_cases_do_not_push_each_other_out(search):
    items = scored(("a", .9), ("b", .8), ("c", .7), ("l1", .2), ("l2", .1), leading={"l1", "l2"})
    kept = search.keep_curated(items, 3, None, ["l1", "l2"])
    assert [r["case_id"] for r in kept] == ["a", "l1", "l2"]

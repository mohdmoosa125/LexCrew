"""Tests for the evaluation tooling: eval_rag/benchmark.py, categories.py and calibrate_thresholds.py.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_benchmark.py -q -p no:cacheprovider

Offline: no Ollama, no graphics card, no library. The rows, grades and question list are small and made up here.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval_rag"))
sys.dont_write_bytecode = True

import benchmark                 # noqa: E402
import calibrate_thresholds as cal  # noqa: E402
import categories                # noqa: E402

REFUSAL = "SHORT ANSWER\nI don't have reliable information to answer this question."
CHECKS = {"claims_naming_missing_source": 0, "objections_not_matching_a_claim": 0,
          "passed_quote_not_in_source": 0, "answer_citations_not_from_checked_points": 0}
QUESTIONS = {
    "Q1": {"law": [("Bharatiya Nyaya Sanhita", ["103"])], "cases": [r"BACHAN SINGH"], "set": "DEV"},
    "Q2": {"law": [("Bharatiya Nyaya Sanhita", ["115"])], "cases": [], "set": "DEV"},
    "Q3": {"law": [], "cases": [r"PUTTASWAMY"], "set": "DEV"},
    "Q4": {"law": [("Hindu Marriage", ["13"])], "cases": [], "set": "HOLDOUT"},
    "Q5": {"law": [("Bharatiya Nagarik Suraksha Sanhita", ["35"])], "cases": [r"ARNESH KUMAR"], "set": "HOLDOUT"},
    "Q6": {"law": [], "cases": [], "set": "LAY"},
    "Q7": {"law": [], "cases": [], "set": "LAY"},
}
CATS = {"Q1": "criminal law", "Q2": "criminal law", "Q3": "constitutional rights", "Q4": "family",
        "Q5": "arrest and bail", "Q6": "other", "Q7": "other"}


def row(qid, written="An answer.", **more):
    base = {"id": qid, "q": qid, "run": 1, "seconds": 10, "written": written, "negative": False, "key": True,
            "law_found": True, "law_cited": True, "case_found": True, "case_cited": True, "off_topic": [],
            "points": 1, "law_points": [], "case_points": [], "rejected": [], "objected": [], "law_hits": [],
            "case_hits": [], "checks": dict(CHECKS), "risk": "low"}
    return {**base, **more}


def rows():
    bns = {"source": "The Bharatiya Nyaya Sanhita, 2023, section 103", "summary": "", "quote": ""}
    ipc = {"source": "The Indian Penal Code, 1860, section 352", "summary": "", "quote": ""}
    crpc = {"source": "The Code of Criminal Procedure, 1973, section 41", "summary": "", "quote": ""}
    return [
        row("Q1", law_points=[bns], rejected=[
            {"why": "the source does not support it: The statement omits a condition"},
            {"why": "the judgment is only describing something here, not stating its own rule"},
            {"why": "the quote reads as a party's argument, not the court's view"}]),
        # wrong: old code cited with no caution, off the allowed list
        row("Q2", law_points=[ipc], off_topic=[ipc["source"]], law_cited=False, checks={**CHECKS, "claims_naming_missing_source": 2},
            rejected=[{"why": "the quote is not in the source word for word"},
                      {"why": "it names a source that was not given"},
                      {"why": "the quote is too short to prove anything"}]),
        # partial: search missed the expected judgment; says itself it is incomplete
        row("Q3", written="Part of it. This may not answer every part of your question.", case_found=False, case_cited=False,
            rejected=[{"why": "it does not answer the question asked"},
                      {"why": "it states a number that is not in the source: [17]"},
                      {"why": "the source never mentions \"privacy\": the point links it to your question"},
                      {"why": "it could not be checked: the language model is not running"}]),
        # refused although answerable: the law was found, but no checked point rests on it
        row("Q4", written=REFUSAL, law_cited=False, points=0),
        # partial: found and used; cites an old code WITH the caution
        row("Q5", written="Part of this answer describes the old criminal law, replaced on 1 July 2024.", law_points=[crpc],
            off_topic=[crpc["source"]]),
        row("Q6", written=REFUSAL, negative=True, points=0),                   # unanswerable, correctly refused
        row("Q7", written="Here is an answer anyway.", negative=True, points=0),  # unanswerable but answered
    ]


GRADES = {"Q1": "right", "Q2": "wrong", "Q3": "partial", "Q4": "refused", "Q5": "partial", "Q6": "right", "Q7": "wrong"}


def grade_file(reviewer=None, grades=GRADES):
    out = {"_about": "made up for the tests", "run.json": {f"{q}#1": {"grade": g, "note": ""} for q, g in grades.items()}}
    if reviewer:
        out["reviewer"] = reviewer
    return out


def report(reviewer=None, **more):
    return benchmark.build("t", {"run.json": rows()}, grade_file(reviewer), questions=QUESTIONS, categories=CATS, **more)


@pytest.fixture(scope="module")
def data():
    return report()[1]


# ------------------------------------------------------------------------------------------------ the numbers

def test_grade_counts_and_percentages(data):
    assert data["totals"] == {"answers_in_runs": 7, "crashed": 0, "graded": 7, "not_graded": 0, "fully_correct": 2,
                              "partially_correct": 2, "incorrect": 2, "refused": 1}
    human = data["dimensions"]["legal_correctness"]["human"]
    assert human["fully_correct"] == {"n": 2, "of": 7, "pct": 28.6}
    assert human["partially_correct"]["pct"] == 28.6 and human["incorrect"]["pct"] == 28.6
    assert human["refused"] == {"n": 1, "of": 7, "pct": 14.3}
    assert human["pct_fully_correct_rounded_down"] == 28.5 and human["target_met"] is False   # 28.57 is never rounded up
    assert data["dimensions"]["answer_completeness"]["human"]["partial_is_a_completeness_failure"]["n"] == 2


def test_ungraded_answers_are_counted_but_never_dropped_silently():
    grades = grade_file(grades={q: g for q, g in GRADES.items() if q != "Q5"})
    _, data = benchmark.build("t", {"run.json": rows()}, grades, questions=QUESTIONS, categories=CATS)
    assert data["totals"]["graded"] == 6 and data["totals"]["not_graded"] == 1


def test_harmful_error_rate_and_hallucination(data):
    harm = data["dimensions"]["harmful_error_rate"]["human"]
    assert harm["incorrect_of_all_graded"] == {"n": 2, "of": 7, "pct": 28.6}
    assert harm["incorrect_of_answers_actually_given"] == {"n": 2, "of": 5, "pct": 40.0}   # 7 less two refusal texts
    assert harm["ids"] == ["Q2", "Q7"]
    halluc = data["dimensions"]["hallucination_rate"]
    assert halluc["human"]["incorrect_of_graded"]["n"] == 2
    assert halluc["automated"] == {"claims_in_the_answer_whose_quote_is_not_in_the_source": 0,
                                   "claims_naming_a_source_that_was_not_given": 2}


def test_abstention_wrong_and_correct_refusals(data):
    dim = data["dimensions"]["abstention_quality"]
    assert dim["human"]["wrong_refusals_of_answerable_graded"] == {"n": 1, "of": 5, "pct": 20.0}
    assert dim["human"]["ids"] == ["Q4"]
    assert dim["automated"]["correct_refusals_of_unanswerable_questions"] == {"n": 1, "of": 2, "pct": 50.0}
    assert dim["automated"]["unanswerable_but_answered"] == ["Q7"]


def test_replaced_code_without_caution_and_authority(data):
    authority = data["dimensions"]["legal_authority"]["automated"]
    assert authority["answers_citing_a_replaced_code"] == 2 and authority["ids"] == ["Q2", "Q5"]
    assert authority["answers_whose_cited_acts_are_all_on_the_allowed_list"] == {"n": 1, "of": 3, "pct": 33.3}
    current = data["dimensions"]["currentness"]["automated"]
    assert current["answers_citing_a_replaced_code_that_say_so"] == {"n": 1, "of": 2, "pct": 50.0}
    assert current["citing_a_replaced_code_with_no_caution"] == ["Q2"]
    assert data["dimensions"]["citation_accuracy"]["automated"]["act_citations_on_the_allowed_list"] == {"n": 1, "of": 3, "pct": 33.3}


def test_rejection_categories(data):
    claims = data["unsupported_claims"]
    assert claims["rejected_by_citeproof"] == 10
    assert claims["by_reason"] == {
        "judgment only describing / a party's argument / this case only": 2,
        "the source does not support it": 1, "quote not word for word in the source": 1,
        "names a source that was not given": 1, "does not answer the question / section does not govern": 1,
        "a number not in the source": 1, "source never mentions the topic word": 1, "could not be checked": 1,
        "other reasons": 1}


def test_funnel_stages(data):
    funnel = data["funnel"]
    assert funnel[benchmark.STAGE_RIGHT]["count"] == 2
    assert funnel[benchmark.STAGE_SEARCH]["ids"] == ["Q3"]
    assert funnel[benchmark.STAGE_SEARCH]["detail"] == {"the expected judgment": 1}
    assert funnel[benchmark.STAGE_LOST]["ids"] == ["Q2", "Q4"]
    assert funnel[benchmark.STAGE_LOST]["grades"] == {"wrong": 1, "refused": 1}
    assert funnel[benchmark.STAGE_DRAFT]["ids"] == ["Q5"]
    assert funnel[benchmark.STAGE_UNPLACED]["ids"] == ["Q7"]           # no expected source: cannot be placed
    assert sum(f["count"] for f in funnel.values()) == 7


def test_category_table(data):
    table = data["by_category"]
    assert table["criminal law"] == {"answers": 2, "graded": 2, "right": 1, "partial": 0, "wrong": 1, "refused": 0,
                                     "pct_fully_correct_rounded_down": 50.0}
    assert table["family"]["refused"] == 1 and table["other"]["right"] == 1 and table["other"]["wrong"] == 1
    assert sum(c["graded"] for c in table.values()) == 7


def test_retrieval_failures_completeness_flag_and_not_measured(data):
    assert data["retrieval_failures"] == {"expected_law_not_found": [], "expected_judgment_not_found": ["Q3"]}
    recall = data["dimensions"]["evidence_recall"]["automated"]
    assert recall["expected_act_found_in_the_run"] == {"n": 4, "of": 4, "pct": 100.0}
    assert recall["expected_judgment_found_in_the_run"] == {"n": 2, "of": 3, "pct": 66.7}
    assert recall["retrieval_benchmark"] == "not measured"
    complete = data["dimensions"]["answer_completeness"]["automated"]
    assert complete["ids"] == ["Q3"] and complete["question_parts_covered"] == "not measured"
    keep = data["dimensions"]["evidence_preservation"]["automated"]
    assert keep["retrieved_sources_not_shown_to_the_drafting_agent"] == "not measured"
    assert keep["hand_off_breaks"]["claims_naming_missing_source"] == 2


def test_optional_fields_and_retrieval_file_are_reported_when_present():
    run = rows()
    run[0]["coverage"] = [{"part": "a", "covered": True}, {"part": "b", "covered": False}]
    run[0]["evidence_dropped"], run[1]["evidence_dropped"] = 3, 1
    retrieval = {"summary": {"law": {"questions": 4, "recall@5": 0.5, "recall@10": 0.75},
                             "case": {"questions": 3, "recall@5": 0.33, "recall@10": 0.33}}}
    lines, data = benchmark.build("t", {"run.json": run}, grade_file(), retrieval, questions=QUESTIONS, categories=CATS)
    assert data["dimensions"]["answer_completeness"]["automated"]["question_parts_covered"] == {"n": 1, "of": 2, "pct": 50.0}
    assert data["dimensions"]["evidence_preservation"]["automated"]["retrieved_sources_not_shown_to_the_drafting_agent"] == \
        {"total": 4, "answers_measured": 2}
    assert data["headline"]["Acts recall@10 (retrieval benchmark)"] == 0.75
    assert any("| Acts (LexScan) | 4 |" in line for line in lines)


def test_a_crashed_question_does_not_break_the_report():
    run = rows() + [{"id": "Q1", "q": "Q1", "error": "boom", "run": 2}]
    _, data = benchmark.build("t", {"run.json": run}, grade_file(), questions=QUESTIONS, categories=CATS)
    assert data["totals"]["crashed"] == 1 and data["totals"]["graded"] == 7


# ------------------------------------------------------------------------------------------------ the wording

def test_developer_grades_say_unverified_and_lawyer_grades_do_not():
    for reviewer in (None, "developer"):
        text = "\n".join(report(reviewer)[0])
        assert "HUMAN-GRADED (developer, NOT lawyer-reviewed — legal accuracy UNVERIFIED)" in text
        assert "Grades reviewed by: **developer**" in text
        assert "Lawyer-reviewed legal accuracy" not in text
    lines, data = report("lawyer")
    text = "\n".join(lines)
    assert "UNVERIFIED" not in text and "Grades reviewed by: **lawyer**" in text
    assert "Lawyer-reviewed legal accuracy" in text and data["reviewer"] == "lawyer"
    assert "## 2. AUTOMATED PROXIES" in text


def test_no_grade_file_says_not_measured():
    lines, data = benchmark.build("t", {"run.json": rows()}, None, questions=QUESTIONS, categories=CATS)
    text = "\n".join(lines)
    assert "HUMAN-GRADED: not measured" in text and "UNVERIFIED" in text
    assert data["headline"]["fully correct"] is None and data["funnel"] is None


def answers(n, right):
    run = [row(f"X{i}") for i in range(n)]
    grades = {"run.json": {f"X{i}#1": {"grade": "right" if i < right else "wrong"} for i in range(n)}}
    return benchmark.build("t", {"run.json": run}, grades, questions={}, categories={})


def test_target_line_not_met_for_37_percent_and_never_rounded_up():
    lines, data = answers(100, 37)
    assert f"- Target: 90% fully correct. **NOT MET** (37.0% against 90%)." in lines
    assert data["dimensions"]["legal_correctness"]["human"]["target_met"] is False
    lines, data = answers(1000, 899)                                 # 89.9% must not become 90
    assert data["dimensions"]["legal_correctness"]["human"]["target_met"] is False
    assert any("**NOT MET** (89.9% against 90%)" in line for line in lines)
    assert benchmark.floor_pct(8996, 10000) == 89.9
    lines, data = answers(10, 9)
    assert data["dimensions"]["legal_correctness"]["human"]["target_met"] is True
    assert any("**MET on developer grades only" in line for line in lines)


# ------------------------------------------------------------------------------------------------ command line

def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return str(path)


def test_command_line_writes_both_files_and_compare_shows_na(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(benchmark, "default_questions", lambda: QUESTIONS)
    monkeypatch.setattr(benchmark, "default_categories", lambda: CATS)
    runs = write(tmp_path / "run.json", rows())
    grades = write(tmp_path / "grades.json", grade_file())
    benchmark.main(["before", f"runs={runs}", f"out={tmp_path}"])                    # no grades: nothing human-graded
    benchmark.main(["after", f"runs={runs}", f"grades={grades}", f"compare={tmp_path / 'before.json'}", f"out={tmp_path}"])
    text = (tmp_path / "after.md").read_text(encoding="utf-8")
    assert "| fully correct | N/A | 2 |" in text
    assert "| graded answers | N/A | 7 |" in text
    assert "| answers in the runs | 7 | 7 |" in text
    assert "| Acts recall@5 (retrieval benchmark) | N/A | N/A |" in text
    saved = json.loads((tmp_path / "after.json").read_text(encoding="utf-8"))
    assert saved["headline"]["incorrect"] == 2 and saved["compare"]["before"]["fully correct"] is None
    assert {"dimensions", "totals", "by_category", "funnel", "unsupported_claims", "reliability", "performance",
            "safety"} <= set(saved)
    assert "## 3. Agent reliability" in capsys.readouterr().out


def test_compare_reads_a_report_of_the_earlier_format():
    old = {"quality": {"answered (not refused)": "94/124 (76%)", "HAND-GRADED answers (developer, not a lawyer)": 104,
                       "right": "38/104 (37%)", "right or partly right": "66/104 (63%)",
                       "wrong (wrong law, wrong rule, or misleading) - hallucination rate": "12/104 (12%)",
                       "refused": "26/104 (25%)"}}
    lines, _ = report(compare=old, compare_name="old.json")
    assert "| fully correct | 38 | 2 |" in lines and "| partially correct | 28 | 2 |" in lines
    assert "| fully correct % of graded (rounded down) | 36.5 | 28.5 |" in lines
    assert "| expected Act found % | N/A | 100.0 |" in lines


# ------------------------------------------------------------------------------------------------ categories

def test_every_real_question_has_one_category():
    from questions import AREAS, DEV, HOLDOUT, LAY                       # plain data, read only
    ids = [q["id"] for q in DEV + HOLDOUT + AREAS + LAY]
    assert sorted(ids) == sorted(categories.CATEGORY) and len(ids) == len(set(ids)) == 104
    assert set(categories.CATEGORY.values()) <= set(categories.CATEGORIES)
    assert categories.set_of("H03") == "HOLDOUT" and categories.category_of("unknown") == "other"


# ------------------------------------------------------------------------------------------------ calibration

def test_calibration_parses_hits():
    assert cal.parse_hit("The Bharatiya Nyaya Sanhita, 2023, section 103 [0.334]") == \
        ("The Bharatiya Nyaya Sanhita, 2023, section 103", 0.334)
    assert cal.parse_hit("BACHAN SINGH v. STATE OF PUNJAB | 1980 INSC 1 | para None [0.788]")[1] == 0.788
    assert cal.parse_hit("An Act with no score") == ("An Act with no score", None)
    assert cal.law_match("The Bharatiya Nyaya Sanhita, 2023, section 103", ("Bharatiya Nyaya Sanhita", "103"))
    assert not cal.law_match("The Bharatiya Nyaya Sanhita, 2023, section 1030", ("Bharatiya Nyaya Sanhita", "103"))
    assert not cal.law_match("The Bharatiya Nyaya Sanhita, 2023", ("Bharatiya Nyaya Sanhita", "103"))
    assert cal.law_match("The Bharatiya Nyaya Sanhita, 2023", ("Bharatiya Nyaya Sanhita", None))
    assert cal.case_match("K.S. PUTTASWAMY v. UNION OF INDIA | 2017 INSC 801 | para 3", "PUTTASWAMY")
    assert not cal.case_match("SOMEONE v. STATE | PUTTASWAMY cited | para 3", "PUTTASWAMY")      # the title only


def calibration_rows():
    return [
        {"id": "Q1", "law_hits": ["The Bharatiya Nyaya Sanhita, 2023, section 103 [0.5]",
                                  "The Indian Penal Code, 1860, section 302 [0.2]"],
         "case_hits": ["BACHAN SINGH v. STATE OF PUNJAB | c | para 1 [0.7]", "OTHER v. STATE | c | para 2 [0.4]"]},
        {"id": "Q2", "law_hits": ["The Bharatiya Nyaya Sanhita, 2023, section 115 [0.15]",
                                  "The Bharatiya Nyaya Sanhita, 2023, section 131 [0.45]"], "case_hits": []},
        {"id": "Q2", "law_hits": ["a second run of the same question is not counted twice [0.9]"], "case_hits": []},
        {"id": "Q4", "law_hits": ["The Hindu Marriage Act, 1955, section 13 [0.3]"], "case_hits": []},
        {"id": "Q5", "law_hits": ["The Code of Criminal Procedure, 1973, section 41 [0.6]"], "case_hits": []},
        {"id": "ZZ", "law_hits": ["Unknown [0.5]"], "case_hits": []},
    ]


def test_calibration_threshold_table():
    entries, skipped = cal.collect(calibration_rows(), QUESTIONS)
    assert skipped == ["ZZ"]
    tuning = [e for e in entries if e["kind"] == "law" and e["set"] in cal.TUNING]
    table = {r["threshold"]: r for r in cal.table(tuning)}
    assert len(table) == 31 and min(table) == 0.0 and max(table) == 0.6
    low, mid, high = table[0.1], table[0.2], table[0.5]
    assert (low["expected"], low["found"], low["kept"], low["dropped"], low["other_hits_kept"]) == (2, 2, 2, 0, 2)
    assert low["precision"] == 0.5 and low["recall_of_found"] == 1.0
    assert (mid["kept"], mid["dropped"], mid["other_hits_kept"]) == (1, 1, 2)       # section 115 at 0.15 is dropped
    assert mid["precision"] == 0.333 and mid["recall_of_found"] == 0.5
    assert (high["kept"], high["other_hits_kept"], high["precision"]) == (1, 0, 1.0)
    assert high["questions_with_nothing_at_or_above"] == 1 and high["of_them_expected_item_was_found"] == 1
    assert table[0.08]["evaluable"] is False and low["evaluable"] is True
    held = {r["threshold"]: r for r in cal.table([e for e in entries if e["kind"] == "law" and e["set"] in cal.HELD_OUT])}
    assert (held[0.1]["expected"], held[0.1]["never_returned"], held[0.1]["found"]) == (2, 1, 1)   # Q5's section never came
    assert held[0.32]["dropped"] == 1
    cases = {r["threshold"]: r for r in cal.table([e for e in entries if e["kind"] == "case" and e["set"] in cal.TUNING])}
    assert (cases[0.1]["expected"], cases[0.1]["found"]) == (1, 1)              # Q3 has no row in the file, so it adds nothing
    assert cal.highest_keep(cal.table(tuning)) == 0.14


def test_calibration_report_states_limits_and_keeps_values_when_data_is_thin():
    lines, data = cal.report(calibration_rows(), QUESTIONS)
    text = "\n".join(lines)
    assert "only thresholds >= 0.10 can be evaluated" in text and "LOWER BOUND" in text
    assert "TUNING sets (DEV + LAY)" in text and "HELD-OUT sets (HOLDOUT + AREAS)" in text
    assert lines[-1].startswith("RECOMMENDATION: keep current values; they remain provisional")
    assert data["recommendation"] == lines[-1]


def make_tables(tuning_drop_at, held_drop_at, items=40):
    def one(drop_at):
        entries = [{"id": f"q{i}", "set": "DEV", "kind": "law", "best": [0.9], "hits": [(0.9, True)]} for i in range(items)]
        entries[0] = {**entries[0], "best": [drop_at], "hits": [(drop_at, True)]}
        return cal.table(entries)
    return {(kind, group): one(tuning_drop_at if group == "tuning" else held_drop_at)
            for kind in ("law", "case") for group in ("tuning", "held-out")}


def test_calibration_recommendation_rule():
    # 40 items: one drop is 97.5%, below the 98% rule. The item drops above 0.30 on tuning; held out it survives.
    line, details = cal.recommend(make_tables(tuning_drop_at=0.30, held_drop_at=0.50))
    assert details["candidate_keep_score"] == 0.30 and "raising KEEP_SCORE from 0.10 to at most 0.30" in line
    # the same candidate fails on the held-out sets -> keep
    line, _ = cal.recommend(make_tables(tuning_drop_at=0.30, held_drop_at=0.20))
    assert line.startswith("RECOMMENDATION: keep current values; they remain provisional") and "held-out" in line
    # the current value is already the highest that meets the rule -> keep
    line, _ = cal.recommend(make_tables(tuning_drop_at=0.10, held_drop_at=0.50))
    assert line.startswith("RECOMMENDATION: keep current values; they remain provisional") and "already" in line
    # too few labelled items -> keep
    line, _ = cal.recommend(make_tables(tuning_drop_at=0.30, held_drop_at=0.50, items=10))
    assert line.startswith("RECOMMENDATION: keep current values; they remain provisional") and "fewer than 30" in line

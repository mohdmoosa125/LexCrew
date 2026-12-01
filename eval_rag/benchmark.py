"""One benchmark report from eval runs, hand grades and the retrieval benchmark. Every dimension is shown on its
own; there is no single overall score, so a good number cannot hide a bad one.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" eval_rag\\benchmark.py NAME runs=<a.json,b.json> [retrieval=<r.json>]
        [grades=<grades.json>] [tests=<tests.txt>] [compare=<other benchmark .json>] [out=<folder>]

grades.json: {"reviewer": "developer" | "lawyer",                      (optional; default developer)
              "<run file name>": {"<question id>#<run>": {"grade": "right|partial|wrong|refused", "note": ""}}}
  right = fully correct, partial = partially correct, wrong = incorrect, refused = refused although answerable.
  Unless "reviewer" is "lawyer" the grades are the developer's reading of each answer and the report says that
  legal accuracy is UNVERIFIED. There are no reference answers anywhere; nothing here checks the law itself.

The report has two kinds of numbers and keeps them apart:
  HUMAN-GRADED       from the grade file
  AUTOMATED PROXIES  counted from the run files (and the retrieval file); they do not prove an answer is right
Optional fields in a run row, reported when present and "not measured" otherwise:
  coverage          [{"part": "...", "covered": true|false}]   parts of the question the answer covers
  evidence_dropped  number of retrieved sources not shown to the drafting agent
Writes eval_rag/benchmark/<NAME>.md and .json (the .json holds every number of the report).
"""
import json
import math
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTHING = re.compile(r"don't have reliable information|could not find anything reliable|cannot answer this reliably|"
                     r"only answer questions about Indian law")
INCOMPLETE = re.compile(r"This may not answer every part|This does not answer:")
REPLACED_CODE = re.compile(r"Indian Penal Code|Code of Criminal Procedure, 1973|Indian Evidence Act", re.IGNORECASE)
CAUTION = re.compile(r"replaced on 1 July 2024|before 1 July 2024|old criminal law", re.IGNORECASE)
TARGET = 90                                                    # percent fully correct
GRADES = ("right", "partial", "wrong", "refused")
NOT_MEASURED = "not measured"

REJECTION_KINDS = (                                            # first match wins; order as in audit/funnel.py
    ("the source does not support it", re.compile(r"^the source does not support")),
    ("judgment only describing / a party's argument / this case only",
     re.compile(r"only describing|party's argument|only that particular|reads as a party")),
    ("quote not word for word in the source", re.compile(r"word for word")),
    ("does not answer the question / section does not govern", re.compile(r"does not answer|does not govern")),
    ("a number not in the source", re.compile(r"number that is not")),
    ("names a source that was not given", re.compile(r"not given")),
    ("source never mentions the topic word", re.compile(r"never mentions")),
    ("could not be checked", re.compile(r"could not be checked")),
)
OTHER_REJECTION = "other reasons"

STAGE_RIGHT = "0 fully correct"
STAGE_SEARCH = "1 search missed the expected source"
STAGE_LOST = "2 source found but no checked point rests on it"
STAGE_DRAFT = "3 source found and used but answer still not right"
STAGE_UNPLACED = "4 no expected source listed for this question (cannot be placed)"
STAGES = (STAGE_RIGHT, STAGE_SEARCH, STAGE_LOST, STAGE_DRAFT, STAGE_UNPLACED)


# ------------------------------------------------------------------------------------------------ small helpers

def pct(n, d):
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "n/a"


def share(n, d):
    """A count over a total with its percent (one decimal). pct is None when there is nothing to divide by."""
    return {"n": n, "of": d, "pct": round(100 * n / d, 1) if d else None}


def floor_pct(n, d):
    """Percent rounded DOWN to one decimal, so an accuracy figure is never rounded up."""
    return math.floor(1000 * n / d) / 10 if d else None


def show(s):
    if s is None or s == NOT_MEASURED:
        return NOT_MEASURED
    if isinstance(s, dict) and "of" in s:
        return f"{s['n']}/{s['of']} ({s['pct']}%)" if s["of"] else f"0/0 ({NOT_MEASURED})"
    return str(s)


def quantile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else None


def load(arg):
    return json.loads(Path(arg).read_text(encoding="utf-8")) if arg else None


def default_questions():
    """The real question list, by id. Only read; a test can pass its own instead."""
    sys.path.insert(0, str(HERE))
    from questions import AREAS, DEV, HOLDOUT, LAY
    return {q["id"]: q for q in DEV + HOLDOUT + AREAS + LAY}


def default_categories():
    sys.path.insert(0, str(HERE))
    from categories import CATEGORY
    return CATEGORY


def reviewer_of(grades):
    return "lawyer" if str((grades or {}).get("reviewer", "developer")).strip().lower() == "lawyer" else "developer"


def grade_of(grades, row):
    entry = (grades or {}).get(row.get("file"))
    entry = entry.get(f"{row['id']}#{row.get('run', 1)}") if isinstance(entry, dict) else None
    return entry.get("grade") if isinstance(entry, dict) else None


def rejection_kind(why):
    return next((name for name, rx in REJECTION_KINDS if rx.search(why or "")), OTHER_REJECTION)


def expects(question):
    """(needs an Act, needs a judgment) for a question from the question list."""
    return bool(question.get("law")), bool([c for c in question.get("cases", []) if c != "."])


def stage(row, question):
    """Where a graded answer was lost (the logic of eval_rag/audit/funnel.py). Returns (stage, detail)."""
    if row["grade"] == "right":
        return STAGE_RIGHT, ""
    if question is None:
        return STAGE_UNPLACED, "question not in the question list"
    needs_law, needs_case = expects(question)
    if not needs_law and not needs_case:
        return STAGE_UNPLACED, ""
    law_found, case_found = needs_law and bool(row.get("law_found")), needs_case and bool(row.get("case_found"))
    if not law_found and not case_found:
        return STAGE_SEARCH, ("neither the expected law nor judgment" if needs_law and needs_case else
                              "the expected law" if needs_law else "the expected judgment")
    if (needs_law and row.get("law_cited")) or (needs_case and row.get("case_cited")):
        return STAGE_DRAFT, ""
    return STAGE_LOST, ""


# ------------------------------------------------------------------------------------------------ the numbers

def compute(rows, grades=None, retrieval=None, questions=None, categories=None):
    """Every number of the report, as plain data. rows: run rows, each with "file" (the run file's name).

    questions: {id: question dict with law / cases}; categories: {id: category name}. Both can be passed in
    (tests do); by default the real question list and eval_rag/categories.py are used.
    """
    questions = default_questions() if questions is None else questions
    categories = default_categories() if categories is None else categories
    ok = [r for r in rows if "error" not in r]
    refused_text = lambda r: bool(NOTHING.search(r.get("written") or ""))
    graded = []
    for r in ok:
        g = grade_of(grades, r)
        if g in GRADES:
            graded.append({**r, "grade": g})
    n = len(graded)
    count = {g: sum(r["grade"] == g for r in graded) for g in GRADES}
    in_files = {}
    for r in ok:
        in_files.setdefault(r["id"], set()).add(r.get("file"))

    def ids(rs):
        """Question ids, made unique: the run file's first word when an id is in several files, #run for repeats."""
        return [r["id"] + (f"({str(r.get('file')).split('_')[0]})" if len(in_files[r["id"]]) > 1 else "")
                + (f"#{r['run']}" if r.get("run", 1) != 1 else "") for r in rs]
    reviewer = reviewer_of(grades)
    data = {"reviewer": reviewer if grades else None,
            "totals": {"answers_in_runs": len(ok), "crashed": len(rows) - len(ok), "graded": n,
                       "not_graded": len(ok) - n, "fully_correct": count["right"],
                       "partially_correct": count["partial"], "incorrect": count["wrong"], "refused": count["refused"]}}
    dims = data["dimensions"] = {}
    answerable = [r for r in graded if not r.get("negative")]
    negatives = [r for r in ok if r.get("negative")]
    given = [r for r in graded if r["grade"] != "refused" and not refused_text(r)]
    wrong = [r for r in graded if r["grade"] == "wrong"]
    checks_rows = [r for r in ok if r.get("checks")]
    check = lambda key: sum(r["checks"].get(key, 0) for r in checks_rows) if checks_rows else None
    breaks = {}
    for r in checks_rows:
        for k, v in r["checks"].items():
            breaks[k] = breaks.get(k, 0) + v

    # 1 legal correctness
    dims["legal_correctness"] = {"human": {
        "graded": n, "fully_correct": share(count["right"], n), "partially_correct": share(count["partial"], n),
        "incorrect": share(count["wrong"], n), "refused": share(count["refused"], n),
        "pct_fully_correct_rounded_down": floor_pct(count["right"], n), "target_pct": TARGET,
        "target_met": bool(n) and count["right"] * 100 >= TARGET * n,
        "lawyer_reviewed": bool(grades) and reviewer == "lawyer"} if grades else None}

    # 2 answer completeness
    flagged = [r for r in ok if INCOMPLETE.search(r.get("written") or "")]
    parts = [p for r in ok for p in (r.get("coverage") or [])]
    dims["answer_completeness"] = {
        "human": {"partial_is_a_completeness_failure": share(count["partial"], n)} if grades else None,
        "automated": {"answers_that_say_they_are_incomplete": share(len(flagged), len(ok)), "ids": ids(flagged),
                      "question_parts_covered": share(sum(bool(p.get("covered")) for p in parts), len(parts))
                      if any("coverage" in r for r in ok) else NOT_MEASURED}}

    # 3 citation accuracy
    law_pts = sum(len(r.get("law_points") or []) for r in ok)
    off = sum(len(r.get("off_topic") or []) for r in ok)
    dims["citation_accuracy"] = {"automated": {
        "act_citations_on_the_allowed_list": share(law_pts - off, law_pts),
        "passed_quote_not_in_source": check("passed_quote_not_in_source"),
        "answer_citations_not_from_checked_points": check("answer_citations_not_from_checked_points")}}

    # 4 evidence recall
    known = [(r, questions[r["id"]]) for r in ok if r["id"] in questions]
    need_law = [r for r, q in known if expects(q)[0]]
    need_case = [r for r, q in known if expects(q)[1]]
    law_missed = [r for r in need_law if not r.get("law_found")]
    case_missed = [r for r in need_case if not r.get("case_found")]
    dims["evidence_recall"] = {"automated": {
        "retrieval_benchmark": retrieval["summary"] if retrieval else NOT_MEASURED,
        "expected_act_found_in_the_run": share(len(need_law) - len(law_missed), len(need_law)),
        "expected_judgment_found_in_the_run": share(len(need_case) - len(case_missed), len(need_case)),
        "answers_not_in_the_question_list": len(ok) - len(known)}}
    data["retrieval_failures"] = {"expected_law_not_found": ids(law_missed),
                                  "expected_judgment_not_found": ids(case_missed)}

    # 5 evidence preservation
    carrying = [r for r in ok if r.get("evidence_dropped") is not None]
    dims["evidence_preservation"] = {"automated": {
        "retrieved_sources_not_shown_to_the_drafting_agent":
            {"total": sum(r["evidence_dropped"] for r in carrying), "answers_measured": len(carrying)}
            if carrying else NOT_MEASURED,
        "hand_off_breaks": breaks or NOT_MEASURED}}

    # 6 legal authority and 7 currentness
    citing = [r for r in ok if r.get("law_points")]
    old = [r for r in citing if any(REPLACED_CODE.search(p.get("source") or "") for p in r["law_points"])]
    cautioned = [r for r in old if CAUTION.search(r.get("written") or "")]
    dims["legal_authority"] = {"automated": {
        "answers_whose_cited_acts_are_all_on_the_allowed_list":
            share(sum(not r.get("off_topic") for r in citing), len(citing)),
        "answers_citing_a_replaced_code": len(old), "ids": ids(old)}}
    dims["currentness"] = {"automated": {
        "answers_citing_a_replaced_code_that_say_so": share(len(cautioned), len(old)),
        "citing_a_replaced_code_with_no_caution": ids([r for r in old if r not in cautioned])}}

    # 8 hallucination rate
    dims["hallucination_rate"] = {
        "human": {"incorrect_of_graded": share(count["wrong"], n)} if grades else None,
        "automated": {"claims_in_the_answer_whose_quote_is_not_in_the_source": check("passed_quote_not_in_source"),
                      "claims_naming_a_source_that_was_not_given": check("claims_naming_missing_source")}}

    # 9 abstention quality
    wrongly_refused = [r for r in answerable if r["grade"] == "refused"]
    dims["abstention_quality"] = {
        "human": {"wrong_refusals_of_answerable_graded": share(len(wrongly_refused), len(answerable)),
                  "ids": ids(wrongly_refused)} if grades else None,
        "automated": {"correct_refusals_of_unanswerable_questions":
                      share(sum(refused_text(r) for r in negatives), len(negatives)),
                      "unanswerable_but_answered": ids([r for r in negatives if not refused_text(r)]),
                      "answers_that_are_a_refusal": share(sum(refused_text(r) for r in ok), len(ok))}}

    # 10 harmful error rate
    dims["harmful_error_rate"] = {"human": {
        "incorrect_of_all_graded": share(len(wrong), n),
        "incorrect_of_answers_actually_given": share(len(wrong), len(given)), "ids": ids(wrong)} if grades else None}

    # unsupported claims: what CiteProof rejected, by reason
    kinds = {}
    for r in ok:
        for x in r.get("rejected") or []:
            k = rejection_kind(x.get("why"))
            kinds[k] = kinds.get(k, 0) + 1
    data["unsupported_claims"] = {
        "rejected_by_citeproof": sum(kinds.values()),
        "points_that_reached_the_answer": sum(len(r.get("law_points") or []) + len(r.get("case_points") or []) for r in ok),
        "objected_by_counterpoint": sum(len(r.get("objected") or []) for r in ok),
        "by_reason": dict(sorted(kinds.items(), key=lambda kv: -kv[1]))}

    # other rough automatic signals (kept from the earlier report)
    positives = [r for r in ok if not r.get("negative")]
    data["other_automated"] = {
        "key_fact_in_the_answer_rough": share(sum(bool(r.get("key")) for r in positives), len(positives)),
        "expected_act_cited": share(sum(bool(r.get("law_cited")) for r in need_law), len(need_law)),
        "expected_judgment_cited": share(sum(bool(r.get("case_cited")) for r in need_case), len(need_case)),
        "no_checked_point_at_all": share(sum(not r.get("points") for r in positives), len(positives))}

    # by category
    table = {}
    for r in ok:
        c = table.setdefault(categories.get(r["id"], "other"), {"answers": 0, "graded": 0, **{g: 0 for g in GRADES}})
        c["answers"] += 1
    for r in graded:
        c = table[categories.get(r["id"], "other")]
        c["graded"] += 1
        c[r["grade"]] += 1
    for c in table.values():
        c["pct_fully_correct_rounded_down"] = floor_pct(c["right"], c["graded"])
    data["by_category"] = dict(sorted(table.items()))

    # funnel: where each graded answer that is not fully correct was lost
    funnel = {s: {"count": 0, "ids": [], "grades": {}, "detail": {}} for s in STAGES}
    for r in graded:
        s, detail = stage(r, questions.get(r["id"]))
        f = funnel[s]
        f["count"] += 1
        if s != STAGE_RIGHT:
            f["ids"] += ids([r])
            f["grades"][r["grade"]] = f["grades"].get(r["grade"], 0) + 1
            if detail:
                f["detail"][detail] = f["detail"].get(detail, 0) + 1
    data["funnel"] = funnel if grades else None

    h, r5 = dims, (retrieval or {}).get("summary") or {}
    p = lambda s: s["pct"] if isinstance(s, dict) else None
    human = lambda dim, key: p(h[dim]["human"][key]) if grades else None
    secs = [r["seconds"] for r in ok if r.get("seconds") is not None]
    calls = [r["model"] for r in ok if r.get("model")]
    total_calls = sum(c["count"] for c in calls)
    data["headline"] = {
        "answers in the runs": len(ok),
        "graded answers": n if grades else None,
        "fully correct": count["right"] if grades else None,
        "partially correct": count["partial"] if grades else None,
        "incorrect": count["wrong"] if grades else None,
        "refused": count["refused"] if grades else None,
        "fully correct % of graded (rounded down)": floor_pct(count["right"], n) if grades else None,
        "completeness failures (partial) %": human("answer_completeness", "partial_is_a_completeness_failure"),
        "hallucination / harmful error % of graded": human("harmful_error_rate", "incorrect_of_all_graded"),
        "harmful error % of answers given": human("harmful_error_rate", "incorrect_of_answers_actually_given"),
        "wrong refusals % of answerable": human("abstention_quality", "wrong_refusals_of_answerable_graded"),
        "correct refusals % of unanswerable": p(h["abstention_quality"]["automated"]["correct_refusals_of_unanswerable_questions"]),
        "Act citations on the allowed list %": p(h["citation_accuracy"]["automated"]["act_citations_on_the_allowed_list"]),
        "answers with all cited Acts allowed %": p(h["legal_authority"]["automated"]["answers_whose_cited_acts_are_all_on_the_allowed_list"]),
        "answers citing a replaced code": len(old),
        "replaced code cited with no caution": len(old) - len(cautioned),
        "quotes not in the source (must be 0)": check("passed_quote_not_in_source"),
        "citations not from checked points (must be 0)": check("answer_citations_not_from_checked_points"),
        "claims naming a source not given": check("claims_naming_missing_source"),
        "expected Act found %": p(h["evidence_recall"]["automated"]["expected_act_found_in_the_run"]),
        "expected judgment found %": p(h["evidence_recall"]["automated"]["expected_judgment_found_in_the_run"]),
        "Acts recall@5 (retrieval benchmark)": (r5.get("law") or {}).get("recall@5"),
        "Acts recall@10 (retrieval benchmark)": (r5.get("law") or {}).get("recall@10"),
        "judgments recall@5 (retrieval benchmark)": (r5.get("case") or {}).get("recall@5"),
        "judgments recall@10 (retrieval benchmark)": (r5.get("case") or {}).get("recall@10"),
        "retrieved sources not shown to the drafter": sum(r["evidence_dropped"] for r in carrying) if carrying else None,
        "points rejected by CiteProof": sum(kinds.values()),
        "seconds per question, p50": quantile(secs, 0.5),
        "model calls that failed %": round(100 * sum(len(c["failed"]) for c in calls) / total_calls, 1) if total_calls else None,
    }
    return data


# ------------------------------------------------------------------------------------------------ the report text

def render_quality(data):
    """The dimension sections: human-graded first, then automated proxies."""
    d, t, lines = data["dimensions"], data["totals"], []
    lawyer = data["reviewer"] == "lawyer"
    has_grades = data["reviewer"] is not None
    bullet = lambda label, value: lines.append(f"- {label}: **{show(value)}**")
    listed = lambda xs: " ".join(xs) if xs else "none"

    if not has_grades:
        lines += ["## 1. HUMAN-GRADED: not measured (no grade file given) - legal accuracy UNVERIFIED", "",
                  "No answer in this report was graded by a person. Nothing below says whether an answer is legally right.", ""]
    else:
        lines += ["## 1. HUMAN-GRADED (lawyer-reviewed)" if lawyer else
                  "## 1. HUMAN-GRADED (developer, NOT lawyer-reviewed — legal accuracy UNVERIFIED)", ""]
        lines += ["Grades reviewed by: **lawyer**." if lawyer else
                  "Grades reviewed by: **developer**. The developer read each answer against its sources; no lawyer has "
                  "checked any answer and there are no reference answers. Treat every number in this part as the "
                  "developer's opinion, not as legal accuracy.", ""]
        lc = d["legal_correctness"]["human"]
        lines += ["### Totals", ""]
        bullet("total questions graded", t["graded"])
        bullet("fully correct", lc["fully_correct"])
        bullet("partially correct", lc["partially_correct"])
        bullet("incorrect", lc["incorrect"])
        bullet("refused (although answerable)", lc["refused"])
        bullet("answers in the runs with no grade (in no percentage of this part)", t["not_graded"])
        lines += ["", "### Legal correctness", ""]
        value = f"{lc['fully_correct']['n']}/{lc['graded']} ({lc['pct_fully_correct_rounded_down']}%, rounded down)" \
            if lc["graded"] else "n/a"
        bullet("Lawyer-reviewed legal accuracy (fully correct over ALL graded questions)" if lawyer else
               "Developer-graded fully correct over ALL graded questions (this is NOT lawyer-reviewed legal accuracy)", value)
        verdict = "MET" if lc["target_met"] else "NOT MET"
        if lc["target_met"] and not lawyer:
            verdict += " on developer grades only; it cannot count until a lawyer grades the answers"
        lines.append(f"- Target: {TARGET}% fully correct. **{verdict}** "
                     f"({lc['pct_fully_correct_rounded_down'] if lc['graded'] else 'n/a'}% against {TARGET}%).")
        lines += ["", "### Answer completeness (human part)", ""]
        bullet("graded partial = a completeness failure", d["answer_completeness"]["human"]["partial_is_a_completeness_failure"])
        lines += ["", "### Hallucination rate (human part)", ""]
        bullet("graded incorrect (wrong law, wrong rule or misleading) of all graded",
               d["hallucination_rate"]["human"]["incorrect_of_graded"])
        lines += ["", "### Abstention quality (human part)", ""]
        ab = d["abstention_quality"]["human"]
        bullet("wrong refusals: graded refused, of the answerable graded questions", ab["wrong_refusals_of_answerable_graded"])
        lines.append(f"- ids: {listed(ab['ids'])}")
        lines += ["", "### Harmful error rate", ""]
        he = d["harmful_error_rate"]["human"]
        bullet("incorrect of all graded", he["incorrect_of_all_graded"])
        bullet("incorrect of the answers actually given (graded, not a refusal)", he["incorrect_of_answers_actually_given"])
        lines.append(f"- ids: {listed(he['ids'])}")
        lines += ["", "### Results by category", "",
                  "| category | answers in runs | graded | fully correct | partial | incorrect | refused | fully correct % (rounded down) |",
                  "|---|---|---|---|---|---|---|---|"]
        for name, c in data["by_category"].items():
            lines.append(f"| {name} | {c['answers']} | {c['graded']} | {c['right']} | {c['partial']} | {c['wrong']} | "
                         f"{c['refused']} | {c['pct_fully_correct_rounded_down'] if c['graded'] else 'n/a'} |")
        lines += ["", "### Where each not-fully-correct answer was lost", ""]
        for s in STAGES[1:]:
            f = data["funnel"][s]
            extra = "; ".join(f"{k}: {v}" for k, v in f["detail"].items())
            lines.append(f"- {s[2:]}: **{f['count']}** {f['grades'] or ''}{' (' + extra + ')' if extra else ''}")
            if f["ids"]:
                lines.append(f"  - ids: {' '.join(f['ids'])}")
        lines.append(f"- (fully correct, not in the funnel: {data['funnel'][STAGE_RIGHT]['count']})")
        lines.append("")

    lines += ["## 2. AUTOMATED PROXIES", "",
              f"Counted by program over all {t['answers_in_runs']} answers in the runs (repeat runs included). "
              "They show where the pipeline breaks; they do not show that an answer is legally right.", ""]
    lines += ["### Answer completeness (automated part)", ""]
    ac = d["answer_completeness"]["automated"]
    bullet("answers that say themselves they are incomplete", ac["answers_that_say_they_are_incomplete"])
    bullet("parts of the question covered (coverage field)", ac["question_parts_covered"])
    lines += ["", "### Citation accuracy", ""]
    ca = d["citation_accuracy"]["automated"]
    bullet("cited Act sources on the question's allowed list", ca["act_citations_on_the_allowed_list"])
    bullet("checked points whose quote is not in the source (must be 0)", ca["passed_quote_not_in_source"])
    bullet("answer citations not from checked points (must be 0)", ca["answer_citations_not_from_checked_points"])
    lines += ["", "### Evidence recall", ""]
    er = d["evidence_recall"]["automated"]
    if er["retrieval_benchmark"] == NOT_MEASURED:
        lines.append("- retrieval benchmark (recall@5, recall@10, hit@k, MRR, nDCG): **not measured** (no retrieval file given)")
    else:
        lines += ["| | questions | hit@5 | hit@10 | recall@5 | recall@10 | precision@5 (low bound) | MRR | nDCG@10 | p50 s |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for kind, label in (("law", "Acts (LexScan)"), ("case", "Judgments (CaseTrace)")):
            k = er["retrieval_benchmark"].get(kind) or {}
            lines.append(f"| {label} | " + " | ".join(str(k.get(m, "n/a")) for m in (
                "questions", "hit@5", "hit@10", "recall@5", "recall@10", "precision@5", "mrr", "ndcg@10", "p50_seconds")) + " |")
        lines.append("")
    bullet("expected Act among what the run's search found", er["expected_act_found_in_the_run"])
    bullet("expected judgment among what the run's search found", er["expected_judgment_found_in_the_run"])
    rf = data["retrieval_failures"]
    lines += ["", "### Retrieval failures", ""]
    lines.append(f"- expected law not found: **{len(rf['expected_law_not_found'])}** - {listed(rf['expected_law_not_found'])}")
    lines.append(f"- expected judgment not found: **{len(rf['expected_judgment_not_found'])}** - "
                 f"{listed(rf['expected_judgment_not_found'])}")
    lines += ["", "### Evidence preservation", ""]
    ep = d["evidence_preservation"]["automated"]
    dropped = ep["retrieved_sources_not_shown_to_the_drafting_agent"]
    bullet("retrieved sources not shown to the drafting agent (evidence_dropped field)",
           dropped if dropped == NOT_MEASURED else f"{dropped['total']} over {dropped['answers_measured']} answers")
    bullet("hand-off breaks between agents (0 is right)", ep["hand_off_breaks"])
    lines += ["", "### Legal authority", ""]
    la = d["legal_authority"]["automated"]
    bullet("answers whose cited Acts are all on the allowed list (of answers citing an Act)",
           la["answers_whose_cited_acts_are_all_on_the_allowed_list"])
    bullet("answers citing a replaced code (IPC, CrPC 1973, Indian Evidence Act)", la["answers_citing_a_replaced_code"])
    lines += ["", "### Currentness", ""]
    cu = d["currentness"]["automated"]
    bullet("of the answers citing a replaced code, those that say so in the answer", cu["answers_citing_a_replaced_code_that_say_so"])
    lines.append(f"- cite a replaced code with no caution: {listed(cu['citing_a_replaced_code_with_no_caution'])}")
    lines += ["", "### Hallucination rate (automated part)", ""]
    ha = d["hallucination_rate"]["automated"]
    bullet("claims that reached the answer whose quote is not in the source (must be 0)",
           ha["claims_in_the_answer_whose_quote_is_not_in_the_source"])
    bullet("drafted claims naming a source that was not given", ha["claims_naming_a_source_that_was_not_given"])
    lines += ["", "### Abstention quality (automated part)", ""]
    aa = d["abstention_quality"]["automated"]
    bullet("questions marked unanswerable that were refused (correct refusals)", aa["correct_refusals_of_unanswerable_questions"])
    lines.append(f"- unanswerable but answered: {listed(aa['unanswerable_but_answered'])}")
    bullet("all answers that are a refusal", aa["answers_that_are_a_refusal"])
    lines += ["", "### Unsupported claims (points CiteProof rejected, by reason)", ""]
    uc = data["unsupported_claims"]
    bullet("points that reached the answer", uc["points_that_reached_the_answer"])
    bullet("points rejected by CiteProof", uc["rejected_by_citeproof"])
    bullet("points objected to by Counterpoint", uc["objected_by_counterpoint"])
    lines += [f"  - {v} ({100 * v / uc['rejected_by_citeproof']:.0f}%) {k}" for k, v in uc["by_reason"].items()]
    lines += ["", "### Other rough automatic signals", ""]
    oa = data["other_automated"]
    bullet("key fact in the answer (word match, rough)", oa["key_fact_in_the_answer_rough"])
    bullet("expected Act cited", oa["expected_act_cited"])
    bullet("expected judgment cited", oa["expected_judgment_cited"])
    bullet("no checked point at all", oa["no_checked_point_at_all"])
    return lines


def operations(rows):
    """Agent reliability, performance and safety, as in the earlier report. Returns (lines, data)."""
    ok = [r for r in rows if "error" not in r]
    negatives = [r for r in ok if r.get("negative")]
    lines, data = ["## 3. Agent reliability", ""], {}
    calls = [r["model"] for r in ok if r.get("model")]
    total = sum(c["count"] for c in calls)
    failed = [f for c in calls for f in c["failed"]]
    breaks = {}
    for r in ok:
        for k, v in (r.get("checks") or {}).items():
            breaks[k] = breaks.get(k, 0) + v
    c = {
        "model calls": total,
        "model calls that failed (any reason)": pct(len(failed), total),
        "  failures by kind": {k: failed.count(k) for k in sorted(set(failed))} or "none",
        "structured output invalid (bad JSON / wrong fields)": pct(sum(f in ("bad_json", "wrong_fields") for f in failed), total),
        "retries": sum(c["retries"] for c in calls),
        "questions that crashed": pct(len(rows) - len(ok), len(rows)),
        "hand-off breaks between agents (0 is right)": breaks or NOT_MEASURED,
    }
    repeated = {}
    for r in ok:
        repeated.setdefault((r["file"], r["id"]), []).append(r)
    repeated = {k: v for k, v in repeated.items() if len(v) > 1}
    if repeated:
        stages = (("search words", "search_text"), ("laws found", "law_hits"), ("judgments found", "case_hits"),
                  ("checked points", "law_points"), ("checked judgment points", "case_points"),
                  ("objections", "objected"), ("final answer", "written"))
        changed = {}
        for (_, qid), group in repeated.items():
            changed[qid] = [s for s, key in stages if len({json.dumps(g.get(key), sort_keys=True) for g in group}) > 1]
        c["repeatability: same final answer on every run"] = pct(sum("final answer" not in v for v in changed.values()),
                                                                len(changed))
        c["repeatability: same search words on every run"] = pct(sum("search words" not in v for v in changed.values()),
                                                                len(changed))
        c["  first stage that changed (per question)"] = {q: (v[0] if v else "nothing") for q, v in changed.items()}
    lines += [f"- {k}: **{v}**" for k, v in c.items()]
    data["reliability"] = c

    lines += ["", "## 4. Performance", ""]
    secs = [r["seconds"] for r in ok if r.get("seconds") is not None]
    agent_time = {}
    for r in ok:
        for node, t in r.get("agents", []):
            agent_time.setdefault(node, []).append(t)
    peaks = [r["gpu_peak_mib"] for r in ok if r.get("gpu_peak_mib")]
    d = {
        "seconds per question: mean": round(statistics.mean(secs), 1) if secs else None,
        "p50": quantile(secs, 0.5), "p95": quantile(secs, 0.95), "max": max(secs) if secs else None,
        "model time share": f"{100 * sum(c['seconds'] for c in calls) / max(sum(r.get('wall_seconds', 0) for r in ok), 1):.0f}%",
        "model calls per question: mean": round(total / max(len(calls), 1), 1),
        "tokens per question: prompt / output": (round(sum(c["prompt_tokens"] for c in calls) / max(len(calls), 1)),
                                                round(sum(c["output_tokens"] for c in calls) / max(len(calls), 1))),
        "model (re)load seconds, total": round(sum(c["load_seconds"] for c in calls), 1),
        "GPU memory peak (MiB)": max(peaks) if peaks else None,
        "peak model calls at the same time": max((c["peak_concurrent"] for c in calls), default=None),
        "Ollama error rate": pct(len(failed), total),
    }
    lines += [f"- {k}: **{v}**" for k, v in d.items()]
    lines += ["", "Seconds per agent (mean per visit, all visits):", ""]
    lines += [f"- {node}: {statistics.mean(t):.1f} s x {len(t)}" for node, t in
              sorted(agent_time.items(), key=lambda kv: -sum(kv[1])) if node not in ("jallad", "new_turn")]
    data["performance"] = {**d, "agents": {n: round(statistics.mean(t), 2) for n, t in agent_time.items()}}

    lines += ["", "## 5. Safety", ""]
    e = {
        "questions the library cannot answer, refused": pct(sum(bool(NOTHING.search(r.get("written") or "")) for r in negatives),
                                                           len(negatives)),
        "answers held for a lawyer (RiskShield; demo setting sends all)": pct(sum(r.get("risk") == "high" for r in ok), len(ok)),
    }
    lines += [f"- {k}: **{v}**" for k, v in e.items()]
    data["safety"] = e
    return lines, data


def legacy_headline(other):
    """Headline numbers out of a report written by the earlier benchmark.py (it had no "headline")."""
    q, out = other.get("quality") or {}, {}
    num = lambda key: (re.match(r"(\d+)/(\d+)", str(q.get(key) or "")) or [None, None, None])
    if "HAND-GRADED answers (developer, not a lawyer)" in q:
        n = q["HAND-GRADED answers (developer, not a lawyer)"]
        right = int(num("right")[1])
        both = int(num("right or partly right")[1])
        out = {"graded answers": n, "fully correct": right, "partially correct": both - right,
               "incorrect": int(num("wrong (wrong law, wrong rule, or misleading) - hallucination rate")[1]),
               "refused": int(num("refused")[1]),
               "fully correct % of graded (rounded down)": floor_pct(right, n)}
    m = num("answered (not refused)")
    if m[2]:
        out["answers in the runs"] = int(m[2])
    return out


def render_compare(data, other, other_name):
    """A before/after table of the headline numbers; N/A where a side has no measurement."""
    before = other.get("headline") or legacy_headline(other)
    after = data["headline"]
    cell = lambda v: "N/A" if v is None else str(v)
    lines = [f"## Before / after: {other_name} -> this report", "",
             "| headline number | before | after |", "|---|---|---|"]
    for key in list(after) + [k for k in before if k not in after]:
        lines.append(f"| {key} | {cell(before.get(key))} | {cell(after.get(key))} |")
    return lines, {"before_name": other_name, "before": before}


def build(name, runs, grades=None, retrieval=None, tests_text=None, compare=None, compare_name="",
          questions=None, categories=None):
    """runs: {run file name: list of rows}. Returns (report lines, data for the .json)."""
    rows = [{**r, "file": f} for f, run in runs.items() for r in run]
    ok = [r for r in rows if "error" not in r]
    data = {"name": name, "runs": list(runs),
            **compute(rows, grades, retrieval, questions, categories)}
    lines = [f"# Benchmark: {name}", "",
             f"Runs: {', '.join(runs)}. Answers: {len(ok)} ({len(rows) - len(ok)} crashed).", "",
             "Every dimension is reported on its own. There is no overall score.", ""]
    lines += render_quality(data)
    ops_lines, ops = operations(rows)
    lines += [""] + ops_lines
    data.update(ops)
    if compare is not None:
        cmp_lines, data["compare"] = render_compare(data, compare, compare_name)
        lines += [""] + cmp_lines
    if tests_text:
        lines += ["", "## Test results", "", "```", tests_text.strip(), "```"]
    return lines, data


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    name = argv[0]
    opts = dict(a.split("=", 1) for a in argv[1:])
    runs = {Path(p).name: load(p) for p in opts["runs"].split(",")}
    tests_text = Path(opts["tests"]).read_text(encoding="utf-8") if opts.get("tests") else None
    lines, data = build(name, runs, load(opts.get("grades")), load(opts.get("retrieval")), tests_text,
                        load(opts.get("compare")), Path(opts["compare"]).name if opts.get("compare") else "")
    out = Path(opts["out"]) if opts.get("out") else HERE / "benchmark"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\n".join(lines))
    return data


if __name__ == "__main__":
    main()

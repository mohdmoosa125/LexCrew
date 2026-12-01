"""Offline check of the hand-picked retrieval thresholds, from existing eval result files. No model, no search.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" eval_rag\\calibrate_thresholds.py results\\<run>.json [more runs]

The thresholds (all marked untuned in the code; this script changes none of them):
  researchers.py  KEEP_SCORE = 0.10   a passage whose reranker score is below this is dropped
  researchers.py  GOOD_SCORE = 0.30   if nothing reaches this, the results are labelled weak
  analysis.py     STRONG_LAW = 0.30   a section scoring below this is only a weak match

Each result row lists what the search kept: "law_hits" ("Act, section N [score]") and "case_hits"
("title | citation | para N [score]"). A hit is relevant when it matches an expected item of that question in
questions.py: an (Act, section) pair, or a judgment title pattern. For a grid of thresholds the script prints, for
Acts and judgments apart and for tuning sets and held-out sets apart, what a threshold would keep and drop.
"""
import re
import sys
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEEP_SCORE, GOOD_SCORE, STRONG_LAW = 0.10, 0.30, 0.30       # the current values, copied here to print and compare
LAW_HITS, CASE_HITS = 6, 5                                  # how many hits a run keeps per question
GRID = [round(0.02 * i, 2) for i in range(31)]              # 0.00 to 0.60
KEEP_RULE = 0.98                                            # keep at least this share of the expected items found
MIN_ITEMS = 30                                              # fewer labelled items than this cannot support a change
TUNING, HELD_OUT = ("DEV", "LAY"), ("HOLDOUT", "AREAS")
SCORE = re.compile(r"\s*\[(-?\d+(?:\.\d+)?)\]\s*$")

LIMITS = f"""LIMITS OF THIS CALIBRATION (read before using any number below)
 (a) The result files only hold hits that ALREADY passed KEEP_SCORE {KEEP_SCORE:.2f}, and only the top {LAW_HITS} Acts / top
     {CASE_HITS} judgments per question. So only thresholds >= {KEEP_SCORE:.2f} can be evaluated; rows below that (marked *) just
     repeat the {KEEP_SCORE:.2f} row. The files cannot show what a LOWER threshold or a longer list would add.
     A section the person named exactly is kept whatever its score; the files do not mark those hits.
 (b) Only the expected items listed in questions.py count as relevant (labels by the developer, not a lawyer).
     Another correct section or judgment counts as not relevant, so precision is a LOWER BOUND.
 (c) DEV and LAY were used while fixing (tuning sets); HOLDOUT and AREAS are held out. A threshold is chosen on
     the tuning sets only and then checked on the held-out sets; the tables are printed apart.
 (d) "expected items found" counts only items the search returned at all. Items the search never returned are in
     the "never returned" column and no threshold can bring them back."""


def parse_hit(text):
    """"...name... [0.374]" -> (name, 0.374). A string with no score at its end gives (text, None)."""
    m = SCORE.search(text or "")
    return ((text or "")[:m.start()].strip(), float(m[1])) if m else ((text or "").strip(), None)


def law_units(question):
    return [(act, s) for act, sections in question.get("law", []) for s in (sections or [None])]


def case_units(question):
    return [p for p in question.get("cases", []) if p != "."]


def law_match(name, unit):
    """Same rule as law_match in run_eval.py, for one (Act, section) pair; section None = any section."""
    act, section = unit
    if act.lower() not in name.lower():
        return False
    m = re.search(r"section (\S+)$", name)
    return section is None or bool(m and m[1] == section)


def case_match(name, unit):
    return bool(re.search(unit, name.split(" | ")[0], re.IGNORECASE))


def default_questions():
    sys.path.insert(0, str(HERE))
    from questions import AREAS, DEV, HOLDOUT, LAY
    return {q["id"]: {**q, "set": name} for name, items in
            (("DEV", DEV), ("HOLDOUT", HOLDOUT), ("AREAS", AREAS), ("LAY", LAY)) for q in items}


def collect(rows, questions):
    """One entry per question and kind: its expected items and its scored hits.

    questions: {id: {"law": [...], "cases": [...], "set": "DEV"|"HOLDOUT"|"AREAS"|"LAY"}}; ids not in it are skipped.
    Returns (entries, skipped ids). A hit is (score, relevant?); best[i] is the top score of expected item i or None.
    """
    entries, skipped, seen = [], [], set()
    for row in rows:
        q = questions.get(row.get("id"))
        if "error" in row or row.get("id") in seen:              # one entry per question: the first run given
            continue
        if q is None:
            skipped.append(row.get("id"))
            continue
        seen.add(row["id"])
        for kind, units, match, key in (("law", law_units(q), law_match, "law_hits"),
                                        ("case", case_units(q), case_match, "case_hits")):
            if not units:
                continue
            hits = [parse_hit(h) for h in row.get(key) or []]
            hits = [(name, score) for name, score in hits if score is not None]
            best = [max((s for n, s in hits if match(n, u)), default=None) for u in units]
            entries.append({"id": row["id"], "set": q.get("set"), "kind": kind, "best": best,
                            "hits": [(s, any(match(n, u) for u in units)) for n, s in hits]})
    return entries, skipped


def table(entries, grid=GRID):
    """For each threshold: what would be kept. entries: one kind, one group of sets."""
    expected = sum(len(e["best"]) for e in entries)
    found = sum(b is not None for e in entries for b in e["best"])
    out = []
    for t in grid:
        kept = sum(b is not None and b >= t for e in entries for b in e["best"])
        hits = [(s, rel) for e in entries for s, rel in e["hits"] if s >= t]
        relevant = sum(rel for _, rel in hits)
        weak = [e for e in entries if not any(s >= t for s, _ in e["hits"])]
        out.append({
            "threshold": t, "evaluable": t >= KEEP_SCORE, "expected": expected, "never_returned": expected - found,
            "found": found, "kept": kept, "dropped": found - kept, "other_hits_kept": len(hits) - relevant,
            "precision": round(relevant / len(hits), 3) if hits else None,
            "recall_of_found": round(kept / found, 3) if found else None,
            "recall_of_expected": round(kept / expected, 3) if expected else None,
            "questions": len(entries),
            "questions_keeping_an_expected_item": sum(any(b is not None and b >= t for b in e["best"]) for e in entries),
            "questions_with_nothing_at_or_above": len(weak),
            "of_them_expected_item_was_found": sum(any(b is not None for b in e["best"]) for e in weak)})
    return out


def highest_keep(rows, rule=KEEP_RULE):
    """The highest evaluable threshold that still keeps `rule` of the expected items found; None if there are none."""
    good = [r["threshold"] for r in rows if r["evaluable"] and r["found"] and r["kept"] >= rule * r["found"]]
    return max(good) if good else None


def recommend(tables):
    """tables: {(kind, "tuning"|"held-out"): rows}. Returns (the recommendation line, details per kind).

    One KEEP_SCORE serves both searches, so the candidate is the lower of the two kinds' highest thresholds that
    meet the rule on the tuning sets, and both kinds must also meet the rule at it on the held-out sets.
    """
    labels = (("law", "Acts"), ("case", "judgments"))
    at = lambda rows, t: next((r for r in rows if r["threshold"] == t), None)
    details, reasons = {}, []
    for kind, label in labels:
        tuning, held = tables[(kind, "tuning")], tables[(kind, "held-out")]
        found = tuning[0]["found"] if tuning else 0
        details[kind] = {"tuning_items_found": found, "held_out_items_found": held[0]["found"] if held else 0,
                         "highest_threshold_meeting_the_rule_on_tuning": highest_keep(tuning)}
        if found < MIN_ITEMS:
            reasons.append(f"{label}: only {found} expected items found on the tuning sets, fewer than {MIN_ITEMS}")
    bests = [details[k]["highest_threshold_meeting_the_rule_on_tuning"] for k, _ in labels]
    candidate = None if None in bests else min(bests)
    for kind, label in labels:
        row = at(tables[(kind, "held-out")], candidate) if candidate is not None else None
        details[kind]["held_out_recall_of_found_at_candidate"] = row["recall_of_found"] if row else None
        if candidate is not None and candidate > KEEP_SCORE and not (row and row["found"] and row["kept"] >= KEEP_RULE * row["found"]):
            reasons.append(f"{label}: at {candidate:.2f} the held-out sets keep only {row['kept']}/{row['found']} "
                           f"of the expected items found, below {KEEP_RULE:.0%}" if row and row["found"] else
                           f"{label}: {candidate:.2f} cannot be checked on the held-out sets (no expected item found there)")
    details["candidate_keep_score"] = candidate
    if candidate is None or candidate <= KEEP_SCORE:
        reasons.insert(0, f"the current {KEEP_SCORE:.2f} is already the highest value that meets the rule on the tuning sets")
    if reasons:
        return "RECOMMENDATION: keep current values; they remain provisional (" + "; ".join(reasons) + ").", details
    return (f"RECOMMENDATION: the data would support raising KEEP_SCORE from {KEEP_SCORE:.2f} to at most {candidate:.2f} "
            f"(meets the {KEEP_RULE:.0%} rule on the tuning sets and on the held-out sets, for Acts and judgments); it "
            "stays provisional until checked on a run that records unfiltered hits. researchers.py is not changed "
            "by this script."), details


def render(rows):
    head = ("  thr   expected  never     found  kept  dropped  other-hits  precision  recall    recall     questions keeping  nothing >= thr\n"
            "                  returned                       kept        (low bnd)  of found  of expctd  an expected item   (of them: expected was found)")
    lines = [head]
    for r in rows:
        f = lambda v: "  n/a" if v is None else f"{v:.3f}"
        lines.append(f" {'*' if not r['evaluable'] else ' '}{r['threshold']:.2f}  {r['expected']:8} {r['never_returned']:6} {r['found']:9} "
                     f"{r['kept']:5} {r['dropped']:8} {r['other_hits_kept']:11}  {f(r['precision']):>9}  {f(r['recall_of_found']):>8}  "
                     f"{f(r['recall_of_expected']):>9}  {r['questions_keeping_an_expected_item']:8}/{r['questions']:<8}  "
                     f"{r['questions_with_nothing_at_or_above']:4} ({r['of_them_expected_item_was_found']})")
    return lines


def report(rows, questions=None, names=()):
    """The whole printed report as a list of lines, and the data behind it."""
    questions = default_questions() if questions is None else questions
    entries, skipped = collect(rows, questions)
    lines = ["RETRIEVAL THRESHOLD CALIBRATION (offline, from existing result files)", "",
             f"Result files: {', '.join(names) if names else '(given rows)'}",
             f"Current values: KEEP_SCORE {KEEP_SCORE:.2f}, GOOD_SCORE {GOOD_SCORE:.2f} (researchers.py), "
             f"STRONG_LAW {STRONG_LAW:.2f} (analysis.py). All hand-picked.", "", LIMITS, ""]
    if skipped:
        lines += [f"Skipped (id not in the question list): {' '.join(map(str, skipped))}", ""]
    tables = {}
    for group, sets in (("tuning", TUNING), ("held-out", HELD_OUT)):
        for kind, label in (("law", "ACTS (LexScan)"), ("case", "JUDGMENTS (CaseTrace)")):
            chosen = [e for e in entries if e["kind"] == kind and e["set"] in sets]
            tables[(kind, group)] = table(chosen)
            lines += [f"== {label} - {group.upper()} sets ({' + '.join(sets)}): {len(chosen)} questions that expect "
                      f"{'an Act' if kind == 'law' else 'a judgment'}"]
            lines += render(tables[(kind, group)]) + [""]
    lines += ["How to read: 'kept' / 'dropped' are expected items at or above / below the threshold; 'other-hits kept' are",
              "hits that match no expected item. The last column is what a GOOD_SCORE / STRONG_LAW at that value would",
              "label weak: questions with no hit that high, and in brackets how many of them did have the expected item.",
              "* = below the KEEP_SCORE already applied when the files were made: not evaluable.", ""]
    line, details = recommend(tables)
    lines += [f"Rule: the highest KEEP threshold that keeps >= {KEEP_RULE:.0%} of the expected items found on the tuning sets, "
              f"then checked on the held-out sets; at least {MIN_ITEMS} expected items found are needed per kind.",
              *(f"  {label}: expected items found on tuning sets {d['tuning_items_found']}, highest threshold meeting the "
                f"rule there {d['highest_threshold_meeting_the_rule_on_tuning']}; held-out recall of found at the shared "
                f"candidate {details['candidate_keep_score']}: {d['held_out_recall_of_found_at_candidate']} "
                f"({d['held_out_items_found']} items)"
                for label, d in (("Acts", details["law"]), ("judgments", details["case"]))),
              "GOOD_SCORE and STRONG_LAW: no rule is applied to them here; the last column shows the cost of each value.",
              "", line]
    return lines, {"tables": {f"{k}/{g}": v for (k, g), v in tables.items()}, "recommendation": line, "details": details}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    rows = [r for p in argv for r in json.loads(Path(p).read_text(encoding="utf-8"))]
    lines, _ = report(rows, names=[Path(p).name for p in argv])
    print("\n".join(lines))


if __name__ == "__main__":
    main()

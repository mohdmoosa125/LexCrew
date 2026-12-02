"""Write eval_rag/results_ab/COMPARISON.md: every store's scores and every answer, in one file.
    python -B eval_rag/results_ab/make_comparison.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "loop"))
from bench_loop import render  # noqa: E402

RETRIEVAL = [("Library", "library"), ("data (filled from library)", "data_filled"),
             ("build_full, as it is", "build_full"), ("build_full, judgments removed", "build_full_acts"),
             ("build_full, owner's filters (D)", "owner_fixed"),
             ("build_full, owner's filters + Central when no State named (E)", "owner_fixed_central"),
             ("build_full, E + jurisdiction corrections (F)", "owner_fixed_central_corr")]
ANSWERS = [("Library", "gen_library"), ("build_full, judgments removed", "gen_build_full"),
           ("build_full, filters E", "gen_build_full_E"), ("build_full, filters F", "gen_build_full_F")]
GRADES = HERE / "grades.json"            # {"gen_library": [good, weak, bad], ...} filled in by the graders


def newest(folder, prefix):
    files = sorted((HERE / folder).glob(f"{prefix}_*.json")) if (HERE / folder).exists() else []
    return files[-1] if files else None


out = ["# Store comparison: library vs data vs build_full (2 December 2026)", "",
       "Developer's automatic checks and Claude's grading, not a lawyer's. Same questions and same code for every store.", "",
       "## Retrieval: right source in the top 10", "", "| Store | Law sections | Judgments |", "|---|---|---|"]
for name, folder in RETRIEVAL:
    f = newest(folder, "retrieval")
    if f:
        s = json.loads(f.read_text(encoding="utf-8"))["summary"]
        out.append(f"| {name} | {s['law']['hit@10']:.0%} | {s['case']['hit@10']:.0%} |")
grades = json.loads(GRADES.read_text(encoding="utf-8-sig")) if GRADES.exists() else {}
out += ["", "## Answers: holdout set (12 questions never tuned on)", "", "| Store | Good | Weak | Bad |", "|---|---|---|---|"]
for name, folder in ANSWERS:
    if newest(folder, "holdout"):
        g = grades.get(folder)
        out.append(f"| {name} | " + (" | ".join(str(x) for x in g) if g else "not graded yet | | ") + " |")
shown = {folder for _, folder in ANSWERS}
for key, g in grades.items():                     # every other graded run (blind grades, Claude-writer runs ...)
    if key not in shown and isinstance(g, list):
        out.append(f"| {key} | " + " | ".join(str(x) for x in g) + " |")
for note in sorted(HERE.glob("*/GRADE_NOTES.md")):  # graders' notes per run, appended in full
    out += ["", f"# Grading notes: {note.parent.name}", "", note.read_text(encoding="utf-8")]
for name, folder in ANSWERS:
    f = newest(folder, "holdout")
    if f:
        md, _ = render(f, "holdout")
        out += ["", f"# Answers: {name}", "", md]
(HERE / "COMPARISON.md").write_text("\n".join(out), encoding="utf-8")
print("written", HERE / "COMPARISON.md")

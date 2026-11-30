"""Score Opposing Counsel on the labelled cases. Needs Ollama and data_v2.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" test_opposing_counsel.py
"""
import collections
import json
import sys
from pathlib import Path

import test_opposing_cases as cases
from opposing import judge

CHUNKS = Path(__file__).parent / "data_v2" / "chunks" / "708468c80129" / "chunks.jsonl"


def headings():
    wanted = {(act, section) for _, act, section, _, _ in cases.DEV + cases.HELD_OUT}
    found = {}
    with CHUNKS.open(encoding="utf-8") as lines:
        for row in map(json.loads, lines):
            key = (row["act_title"], row["section_no"])
            if key in wanted and row["schedule"] is None:
                found.setdefault(key, row["section_heading"])
    return found


def score(name, rows, heading):
    groups = collections.OrderedDict()
    for question, act, section, point, bad in rows:
        groups.setdefault(question, []).append((heading[(act, section)], point, bad, section))
    caught = attacked = total_bad = total_good = 0
    for question, items in groups.items():
        for (_, point, bad, section), why in zip(items, judge(question, [(h, p) for h, p, _, _ in items])):
            total_bad += bad
            total_good += not bad
            caught += bad and bool(why)
            attacked += (not bad) and bool(why)
            if bad != bool(why):
                print(f"   {'missed' if bad else 'wrongly attacked'}: s.{section} {point[:70]}")
    print(f"{name}: bad points caught {caught} of {total_bad} | sound points attacked {attacked} of {total_good}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    heading = headings()
    score("first set", cases.DEV, heading)
    score("kept-aside set", cases.HELD_OUT, heading)


if __name__ == "__main__":
    main()

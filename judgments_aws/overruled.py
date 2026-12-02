"""Find judgments that LATER judgments say were overruled, so the app never relies on them.

    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/overruled.py          writes index/overruled.json

A judgment counts as overruled only when at least two OTHER judgments say so in the form
  "<name> v. <name> (year) ... was/stands/is/has been overruled"
with that citation as the nearest one before the word "overruled", and no "not" just before it.
Each entry keeps the sentences as evidence, so a person can check it.
"""
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import leading                                                              # noqa: E402

DB = HERE.parent / "library" / "judgments" / "judgments.db"
OUT = HERE.parent / "library" / "judgments" / "overruled.json"
SAID = re.compile(r"\b(was|stands|stand|are|is|has\s+been|had\s+been|were|have\s+been|stood|being|be)\s+"
                  r"((expressly|impliedly|since|later|subsequently|thus|accordingly|hereby|rightly)\s+)?over-?\s?ruled\b",
                  re.IGNORECASE)
# law-report case lists: "[1977] 2 SCR 719 - overruled" or "... SCR 719 overruled Para 5"
LISTED = re.compile(r"[\[(]\s*((?:19|20)\d\d)\s*[\])]\s*(SUPPL?\.?\s*)?(\d+)?\s*(?:SUPPL?\.?\s*)?(?:S\.?\s?C\.?\s?R\.?|SCR)\s*(\d+)"
                    r"[\s\-–—:.,]{0,6}(?:Para\s*\d+\s*)?over-?\s?ruled\b", re.IGNORECASE)
NEGATED = re.compile(r"\bnot\s+(been\s+)?$|\bnever\s+$|\bcannot\s+be\s+$", re.IGNORECASE)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    cases = []
    titles = {}
    for case_id, data in db.execute("SELECT case_id, data FROM cases"):
        c = json.loads(data)
        titles[case_id] = (c.get("title"), c.get("date"))
        cases.append((case_id, c.get("title"), (c.get("date") or "")[:4] or c.get("year"), c.get("report_citation")))
    finder = leading.LeadingCases(cases)
    said_by = defaultdict(dict)                      # overruled case -> {judgment saying so: sentence}
    listed = defaultdict(dict)                       # the same, from the law report's own case list (exact)
    for case_id, data in db.execute("SELECT case_id, data FROM chunks WHERE data LIKE '%verrul%'"):
        text = json.loads(data)["text"]
        for m in LISTED.finditer(text):
            year, supp, volume, page = m.groups()
            target = finder.scr_lookup(year, supp, volume, page)
            if target and target != case_id:
                listed[target][case_id] = " ".join(text[max(0, m.start() - 120):m.end()].split())
        for sentence in re.split(r"(?<=[.;])\s+(?=[A-Z(])", text):
            for m in SAID.finditer(sentence):
                if NEGATED.search(sentence[:m.start()][-25:]):
                    continue
                before = sentence[:m.start()]
                cites = list(leading.CITATION.finditer(before))
                if not cites:
                    continue
                last = cites[-1]                     # the citation nearest before "overruled"
                found = finder.cited_in(before[last.start():])
                for target in found:
                    if target != case_id:
                        said_by[target][case_id] = " ".join(sentence.split())[:400]
    result = {}
    for target in set(said_by) | set(listed):
        sayers = {**said_by.get(target, {}), **listed.get(target, {})}
        if listed.get(target) or len(said_by.get(target, {})) >= 2:
            title, date = titles[target]
            result[target] = {"title": title, "date": date, "said_by": len(sayers),
                              "evidence": [f"{titles[s][0]} ({titles[s][1]}): {t}" for s, t in list(sayers.items())[:3]]}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(result)} judgments said to be overruled by at least two later judgments -> {OUT.name}")
    for target, r in sorted(result.items(), key=lambda kv: -kv[1]["said_by"])[:25]:
        print(f"  {r['said_by']:3}  {r['title'][:60]} ({r['date']})")


if __name__ == "__main__":
    main()

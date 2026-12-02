"""Which passage does each leading case get? usage: probe.py old|new  (no language model)."""
import json, re, sys
from pathlib import Path
H = Path(r"c:\agentic AI")
S7 = Path(__file__).resolve().parent
paths = [str(H), str(H / "core"), *[str(p) for p in sorted((H / "agents").glob("*"))], str(H / "judgments_aws")]
if sys.argv[1] == "new":
    paths.insert(0, str(S7))
sys.path[0:0] = paths
sys.stdout.reconfigure(encoding="utf-8")
import search
print("search module:", search.__file__)
search.INDEX = H / "library" / "judgments"
search.DB, search.VECTORS = search.INDEX / "judgments.db", search.INDEX / "vectors.f16"
search.CURATED = search.INDEX / "leading_judgments.jsonl"
sys.path.insert(0, str(H / "eval_rag"))
from questions import DEV, HOLDOUT, LAY, AREAS
Q = {q["id"]: q for q in DEV + HOLDOUT + LAY + AREAS}
R = {}
for f in ["holdout_20261202-201931", "lay_20261202-204737", "dev_20261202-205806", "areas_20261202-102412"]:
    d = json.load(open(H / "eval_rag/results" / f"{f}.json", encoding="utf-8"))
    for r in (d["rows"] if isinstance(d, dict) else d):
        R[r["id"]] = r
s = search.AllJudgments()
ids = sys.argv[2:] or [i for i in R if i[0] in "HDLA"]
out = {}
for i in ids:
    r = R[i]
    hits = s.search(r["search_text"], k=5)
    pats = [p for p in (Q[i].get("cases") or []) if p != "."]
    rows = []
    for h in hits:
        exp = any(re.search(p, h.get("title") or "", re.I) for p in pats)
        rows.append({"title": (h.get("title") or "")[:45], "para": h.get("paragraph"), "expected": exp,
                     "leading": bool(h.get("leading_for")), "garbled": round(search.garbled_share(h["text"]), 3) if hasattr(search, "garbled_share") else None,
                     "text": h["text"][:300].replace("\n", " ")})
    out[i] = rows
    for x in rows:
        if x["expected"] or x["leading"]:
            print(f"{i} {'EXP' if x['expected'] else '   '} {x['title']} para {x['para']} | {x['text'][:220]}")
json.dump(out, open(S7 / f"probe_{sys.argv[1]}.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)

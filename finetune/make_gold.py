"""Build ready/train_gold.jsonl = only the highest-quality examples.

Rules:
  * Sonnet-written: only those the grader scored 5/5 (score-4 ones are left out)
  * Code-made: all (every quote is verified word-for-word), except the very repetitive
    "Result of the case: ..." answers, capped at 120 so they do not dominate
  * same test set as before (ready/test_all.jsonl) so scores stay comparable
"""
import json, random
from collections import Counter
from pathlib import Path
HERE = Path(__file__).resolve().parent
D = HERE / "data"
rng = random.Random(7)
rows, seen = [], set()
def add(e):
    u = e["messages"][1]["content"]
    if u in seen: return
    seen.add(u); rows.append({"task": e["task"], "messages": e["messages"]})
for l in (D / "distill_kept.jsonl").open(encoding="utf-8"):
    e = json.loads(l)
    if e["split"] == "train" and e["judge"]["score"] == 5:
        add(e)
code = [json.loads(l) for l in (D / "code_kept.jsonl").open(encoding="utf-8")]
code = [e for e in code if e["split"] == "train"]
outcome = [e for e in code if "concluding part" in e["messages"][2]["content"]]
rng.shuffle(outcome)
drop = {id(e) for e in outcome[120:]}
for e in code:
    if id(e) not in drop: add(e)
rng.shuffle(rows)
test = {json.loads(l)["messages"][1]["content"] for l in (HERE / "ready/test_all.jsonl").open(encoding="utf-8")}
rows = [r for r in rows if r["messages"][1]["content"] not in test]
with (HERE / "ready/train_gold.jsonl").open("w", encoding="utf-8") as f:
    for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")
print(len(rows), dict(Counter(r["task"] for r in rows)))

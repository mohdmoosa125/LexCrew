"""Where do answers get lost? A stage-by-stage funnel over the graded baseline (104 questions). Read-only."""
import json, sys, re, collections, sqlite3, random
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r"c:/agentic AI/eval_rag")
from questions import DEV, HOLDOUT, AREAS, LAY
C = collections.Counter
Q = {q["id"]: q for q in DEV + HOLDOUT + AREAS + LAY}
R = r"c:/agentic AI/eval_rag/results/"
grades = json.load(open(r"c:/agentic AI/eval_rag/grades/baseline.json", encoding="utf-8"))
rows = []
for f in ("lay_20261201-135808.json", "all_20261201-141127.json", "areas_20261201-143742.json"):
    for r in json.load(open(R + f, encoding="utf-8")):
        r["grade"] = grades[f][f"{r['id']}#1"]["grade"]
        rows.append(r)
print("graded answers:", len(rows), dict(C(r["grade"] for r in rows)))


def stage(r):
    q = Q[r["id"]]
    if r["grade"] == "right":
        return "0 right"
    needs_law = bool(q["law"])
    needs_case = bool([c for c in q["cases"] if c != "."])
    law_ok = (not needs_law) or r["law_found"]
    case_ok = (not needs_case) or r["case_found"]
    if not law_ok and not case_ok:
        return "1 search found NEITHER the expected law nor judgment"
    if (needs_law and not r["law_found"]) and not (needs_case and r["case_found"]):
        return "1 search missed the expected law"
    if (needs_case and not r["case_found"]) and not (needs_law and r["law_found"]):
        return "1 search missed the expected judgment"
    used = (needs_law and r["law_cited"]) or (needs_case and r["case_cited"])
    if not used:
        return "2 right source FOUND, but lost between the agents (no checked point rests on it)"
    return "3 right source found AND used, answer still partial/wrong (drafting or writing)"


by = collections.defaultdict(list)
for r in rows:
    by[stage(r)].append(r)
print("\n== WHERE EACH NOT-RIGHT ANSWER WAS LOST")
for k in sorted(by):
    g = C(r["grade"] for r in by[k])
    print(f" {len(by[k]):3}  {k}   {dict(g) if not k.startswith('0') else ''}")
    if not k.startswith("0"):
        print("      ", " ".join(r["id"] for r in by[k]))

print("\n== WHAT HAPPENS TO THE POINTS INSIGHT DRAFTS (all 104 questions)")
passed = sum(len(r["law_points"]) + len(r["case_points"]) for r in rows)
objected = sum(len(r["objected"]) for r in rows)
reasons = C()
for r in rows:
    for x in r["rejected"]:
        w = x["why"]
        key = ("the source does not support it" if w.startswith("the source does not support") else
               "judgment only describing / argument / one case only" if re.search(r"only describing|party's argument|only that particular|reads as a party", w) else
               "quote not found word for word in the source" if "word for word" in w else
               "does not answer the question / section does not govern" if re.search(r"does not answer|does not govern", w) else
               "a number not in the source" if "number that is not" in w else
               "names a source that was not given" if "not given" in w else
               "source never mentions the topic word" if "never mentions" in w else
               "old code passage for a 'still in force' question" if "old IPC" in w else w[:40])
        reasons[key] += 1
rej = sum(reasons.values())
print(f" points that reached the answer: {passed} | rejected by CiteProof: {rej} | objected by Counterpoint: {objected}")
for k, v in reasons.most_common():
    print(f"   {v:4} ({100 * v / rej:.0f}%)  {k}")
lost = by["2 right source FOUND, but lost between the agents (no checked point rests on it)"]
rr = C()
for r in lost:
    for x in r["rejected"]:
        rr["support" if x["why"].startswith("the source does not support") else "holding" if re.search(r"only describing|argument|particular", x["why"]) else
           "quote" if "word for word" in x["why"] else "relevance" if re.search(r"does not answer|govern", x["why"]) else "other"] += 1
print(f"\n in the {len(lost)} 'found but lost' questions, CiteProof's rejections were:", dict(rr), "| Counterpoint objections:", sum(len(r["objected"]) for r in lost))

print("\n== HOW THE JUDGMENT CHUNKS ARE CUT")
db = sqlite3.connect(r"file:c:/agentic AI/judgments_aws/index/judgments.db?mode=ro", uri=True)
random.seed(2)
ids = ",".join(map(str, random.sample(range(1, 1150000), 900)))
sample = [json.loads(d) for (d,) in db.execute(f"select data from chunks where id in ({ids})")]
print(" split_by:", dict(C(str(c.get("split_by")) for c in sample)), "| section:", dict(C(str(c.get("section")) for c in sample).most_common(6)))
print(" pieces per paragraph:", dict(C(min(c.get("pieces") or 1, 5) for c in sample)))

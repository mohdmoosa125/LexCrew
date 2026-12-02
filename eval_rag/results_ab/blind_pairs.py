"""Blind A/B packets for Claude graders (not a lawyer's grade).

    python -B eval_rag/results_ab/blind_pairs.py <out_dir> --before a.json b.json ... --after x.json y.json ...

Writes <out_dir>/packet.md (question, what a right answer should rest on, Answer A, Answer B: the order is random
per question) and <out_dir>/key.json (which side is "after"). After grading, `score <out_dir> verdict_*.json` counts
GOOD / WEAK / BAD for before and after and the pairwise preference, by majority of the graders.
Each verdict file: {"<id>": {"A": "GOOD|WEAK|BAD", "B": "...", "better": "A|B|tie"}}.
"""
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from questions import AREAS, DEV, HOLDOUT, LAY, NEW, OLDSEC        # noqa: E402

ITEMS = {i["id"]: i for i in DEV + HOLDOUT + AREAS + LAY + OLDSEC + NEW}


def answers(paths):
    out = {}
    for path in paths:
        for r in json.loads(Path(path).read_text(encoding="utf-8")):
            if "error" not in r:
                out[r["id"]] = r["written"] or "(no answer)"
    return out


def expected(item):
    laws = "; ".join(f"{act} s. {', '.join(secs) or 'any'}" for act, secs in item["law"]) or "none named"
    cases = ", ".join(re.sub(r"[\\^$?.]|\\s\??", " ", c).strip() for c in item["cases"]) or "none named"
    return f"Expected law: {laws}. Expected leading judgments: {cases}. Key idea: /{item['key']}/"


def make(out, before, after, seed=20261202):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rng, key, parts = random.Random(seed), {}, []
    ids = [i for i in before if i in after]
    for qid in ids:
        after_is = rng.choice("AB")
        key[qid] = after_is
        a, b = (after[qid], before[qid]) if after_is == "A" else (before[qid], after[qid])
        body = lambda t: re.split(r"\n\s*IMPORTANT\b", t, maxsplit=1)[0].strip()   # the notes are fixed text
        parts.append(f"## {qid}\nQUESTION: {ITEMS[qid]['q']}\n{expected(ITEMS[qid])}\n\n### Answer A\n{body(a)}\n\n"
                     f"### Answer B\n{body(b)}\n")
    (out / "packet.md").write_text("\n".join(parts), encoding="utf-8")
    (out / "key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    print(f"{len(ids)} pairs -> {out / 'packet.md'}")


def score(out, verdicts):
    key = json.loads((Path(out) / "key.json").read_text(encoding="utf-8"))
    votes = [json.loads(Path(v).read_text(encoding="utf-8")) for v in verdicts]
    grade = {"before": Counter(), "after": Counter()}
    better, per = Counter(), {}
    for qid, after_is in key.items():
        before_is = "B" if after_is == "A" else "A"
        got = [v[qid] for v in votes if qid in v]
        if not got:
            continue
        majority = lambda side: Counter(g[side] for g in got).most_common(1)[0][0]
        b, a = majority(before_is), majority(after_is)
        grade["before"][b] += 1
        grade["after"][a] += 1
        pref = Counter("after" if g["better"] == after_is else "before" if g["better"] == before_is else "tie"
                       for g in got).most_common(1)[0][0]
        better[pref] += 1
        per[qid] = {"before": b, "after": a, "better": pref}
    result = {k: {g: grade[k][g] for g in ("GOOD", "WEAK", "BAD")} for k in grade}
    result["pairwise"] = dict(better)
    result["per_question"] = per
    (Path(out) / "score.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "per_question"}))
    return result


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[0] == "score":
        score(args[1], args[2:])
    else:
        at_b, at_a = args.index("--before"), args.index("--after")
        make(args[0], answers(args[at_b + 1:at_a]), answers(args[at_a + 1:]))

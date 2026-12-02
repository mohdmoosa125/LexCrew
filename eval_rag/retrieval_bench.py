"""Retrieval-only benchmark: how well LexScan (Acts) and CaseTrace (judgments) rank what a right answer needs.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" eval_rag\\retrieval_bench.py results\\<run>.json [more runs]

It reuses the search text each question actually got in an eval run (results "search_text"), so it measures
retrieval apart from Nexus's run-to-run changes. Read-only: nothing is written except the report JSON.

Expected items come from questions.py: each (Act, section) and each judgment pattern is one expected item;
an Act with no sections listed means any section of it. Patterns "." (anything) are not counted.

Metrics (per kind, over questions that expect something of that kind):
  hit@k      at least one expected item in the top k
  recall@k   expected items found in the top k / expected items
  precision@5  top-5 results that match an expected item / 5. A LOW BOUND: only the listed items count,
             so another correct section or judgment counts as wrong
  mrr        1 / rank of the first expected item (0 if none in the top 10)
  ndcg@10    binary relevance
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[1]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import math
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import researchers                                                       # noqa: E402
from questions import AREAS, DEV, HOLDOUT, LAY                           # noqa: E402

K = 10
QUESTIONS = {q["id"]: q for q in DEV + HOLDOUT + AREAS + LAY}


def law_units(item):
    return [(act, s) for act, sections in item["law"] for s in (sections or [None])]


def law_match(hit, unit):
    act, section = unit
    return act.lower() in (hit["act"] or "").lower() and (section is None or str(hit["section"]) == section)


def case_units(item):
    return [p for p in item["cases"] if p != "."]


def case_match(hit, unit):
    return bool(re.search(unit, hit.get("title") or "", re.IGNORECASE))


def scores(hits, units, match):
    rel = [any(match(h, u) for u in units) for h in hits[:K]]
    found = lambda k: sum(any(match(h, u) for h in hits[:k]) for u in units)
    first = next((i for i, r in enumerate(rel, 1) if r), None)
    ideal = min(K, max(len(units), sum(rel)))
    dcg = sum(r / math.log2(i + 1) for i, r in enumerate(rel, 1))
    idcg = sum(1 / math.log2(i + 1) for i in range(1, ideal + 1))
    return {"hit@5": found(5) > 0, "hit@10": found(10) > 0, "recall@5": found(5) / len(units),
            "recall@10": found(10) / len(units), "precision@5": sum(rel[:5]) / 5,
            "mrr": 1 / first if first else 0.0, "ndcg@10": dcg / idcg if idcg else 0.0}


def mean(rows, key):
    return round(sum(r[key] for r in rows) / len(rows), 3) if rows else None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    runs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:]]
    researchers.LAW_HITS = K                                    # look deeper than the chatbot's 6, for recall@10
    team = researchers.Researchers()
    per_question, seen = [], set()
    for row in (r for run in runs for r in run):
        item, text = QUESTIONS.get(row["id"]), row.get("search_text")
        if not item or not text or row["id"] in seen:          # one entry per question (first run given)
            continue
        seen.add(row["id"])
        entry = {"id": row["id"], "search_text": text}
        if law_units(item):
            started = time.time()
            hits, _ = team._search_law(item["q"], text)
            entry["law_seconds"] = round(time.time() - started, 2)
            entry["law"] = scores(hits, law_units(item), law_match)
            entry["law_top"] = [f"{h['act']}, s. {h['section']} [{h['score']}]" for h in hits[:5]]
        if case_units(item):
            started = time.time()
            hits = team.judgments.search(text, k=K)
            entry["case_seconds"] = round(time.time() - started, 2)
            entry["case"] = scores(hits, case_units(item), case_match)
            entry["case_top"] = [f"{(h.get('title') or h.get('source_file') or '')[:60]} para {h.get('paragraph')} [{h['score']:.2f}]" for h in hits[:5]]
        per_question.append(entry)
        print(row["id"], {k: entry[k] for k in ("law", "case") if k in entry}, flush=True)
    summary = {}
    for kind in ("law", "case"):
        rows = [e[kind] for e in per_question if kind in e]
        summary[kind] = {"questions": len(rows), **{m: mean(rows, m) for m in
                         ("hit@5", "hit@10", "recall@5", "recall@10", "precision@5", "mrr", "ndcg@10")}}
        secs = sorted(e[f"{kind}_seconds"] for e in per_question if f"{kind}_seconds" in e)
        summary[kind]["p50_seconds"] = secs[len(secs) // 2] if secs else None
    out = HERE / "results" / f"retrieval_{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps({"summary": summary, "questions": per_question}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print("->", out.relative_to(HERE.parent))


if __name__ == "__main__":
    main()

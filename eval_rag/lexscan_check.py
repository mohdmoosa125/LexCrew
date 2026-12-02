"""LexScan alone: does the Acts search find the expected section? No model is asked anything (no Ollama).

For every question in NEW, DEV, HOLDOUT, LAY and AREAS that expects law ("law" not empty), the search text is built
the way collect_sources.py builds it (question + the law's own words from statute_words), Researchers()._search_law
is run, and "law hit@6" is counted: an expected (Act words, section) among the returned hits (run_eval.law_match).

    python -B eval_rag/lexscan_check.py <label> [set ...]       saves eval_rag/results/lexscan_<label>_<time>.json
    python -B eval_rag/lexscan_check.py --compare <a.json> <b.json>   which questions changed between two runs

It loads the search models on the graphics card (a minute or two to start).
"""
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in [ROOT, ROOT / "core", *sorted((ROOT / "agents").iterdir()), ROOT / "eval_rag"]:
    if p.is_dir():
        sys.path.insert(0, str(p))

SETS = ["new", "dev", "holdout", "lay", "areas"]


def law_match(name, expected):
    """The same test as run_eval.law_match (copied: importing run_eval loads the whole chatbot)."""
    for act, sections in expected:
        if act.lower() in name.lower():
            m = re.search(r"section (\S+)$", name)
            if not sections or (m and m[1] in sections):
                return True
    return False


def hit_name(h):
    return f"{h['act']}, section {h['section']}" if h.get("section") else (h.get("act") or "")


def compare(a, b):
    old = {r["id"]: r for r in json.loads(Path(a).read_text(encoding="utf-8"))["rows"]}
    new = {r["id"]: r for r in json.loads(Path(b).read_text(encoding="utf-8"))["rows"]}
    for qid in sorted(set(old) & set(new)):
        if old[qid]["hit"] != new[qid]["hit"]:
            print(f"{qid}: {'LOST' if old[qid]['hit'] else 'GAINED'}  {new[qid]['q'][:80]}")
            print(f"   before: {old[qid]['hits'][:6]}")
            print(f"   after : {new[qid]['hits'][:6]}")


def main(argv):
    if argv and argv[0] == "--compare":
        return compare(argv[1], argv[2])
    sys.stdout.reconfigure(encoding="utf-8")
    label = argv[0] if argv else "run"
    which = [s for s in argv[1:] if s in SETS] or SETS

    import questions
    import researchers
    from jallad_brain import statute_words

    started = time.time()
    team = researchers.Researchers()
    print(f"models loaded ({time.time() - started:.0f} s)", flush=True)
    rows, totals = [], {}
    for name in which:
        items = [i for i in getattr(questions, name.upper(), []) if i.get("law")]
        got = 0
        for item in items:
            q = item["q"]
            search = " ".join([q] + statute_words(q))
            try:
                laws, notes = team._search_law(q, search)
            except Exception as e:  # noqa: BLE001
                laws, notes = [], [f"law search failed: {e!r}"]
            names = [hit_name(h) for h in laws]
            hit = any(law_match(n, item["law"]) for n in names)
            got += hit
            rows.append({"set": name, "id": item["id"], "q": q, "hit": hit, "expected": item["law"],
                         "hits": names, "notes": notes, "search_text": search})
            print(f"{name} {item['id']}: {'HIT ' if hit else 'miss'} {names[:3]}", flush=True)
        totals[name] = (got, len(items))
    every = sum(g for g, _ in totals.values()), sum(n for _, n in totals.values())
    print("\nlaw hit@6")
    for name, (g, n) in totals.items():
        print(f"  {name:8s} {g:3d} / {n:3d}")
    print(f"  {'all':8s} {every[0]:3d} / {every[1]:3d}   ({time.time() - started:.0f} s)")
    out = ROOT / "eval_rag" / "results" / f"lexscan_{label}_{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"label": label, "totals": totals, "rows": rows}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"saved -> {out}")


if __name__ == "__main__":
    main(sys.argv[1:])

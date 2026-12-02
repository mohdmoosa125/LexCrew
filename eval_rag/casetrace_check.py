"""CaseTrace alone: does the judgment search find the expected judgment? No model is asked anything (no Ollama).

For every question in NEW, DEV, HOLDOUT, LAY and AREAS that expects a judgment ("cases" not empty; the "." wildcard,
"any judgment", is left out, and a question with only "." is skipped), the search text is built the way
collect_sources.py builds it (question + the law's own words from statute_words), Researchers()._search_cases is run
(the 0.65 gate included), and "case hit@5" is counted: an expected title pattern matches a returned judgment's title
(the same test as run_eval's case_found).

    python -B eval_rag/casetrace_check.py <label> [set ...]       saves eval_rag/results/casetrace_<label>_<time>.json
    python -B eval_rag/casetrace_check.py --compare <a.json> <b.json>   which questions changed between two runs

For a diagnosis, each row also keeps what the search had before the gate (titles, scores, legal scores).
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


def expected_patterns(item):
    return [r for r in item.get("cases") or [] if r != "."]


def case_hit(titles, patterns):
    rx = [re.compile(r, re.IGNORECASE) for r in patterns]
    return any(r.search(t or "") for t in titles for r in rx)


def compare(a, b):
    old = {(r["set"], r["id"]): r for r in json.loads(Path(a).read_text(encoding="utf-8"))["rows"]}
    new = {(r["set"], r["id"]): r for r in json.loads(Path(b).read_text(encoding="utf-8"))["rows"]}
    for key in sorted(set(old) & set(new)):
        if old[key]["hit"] != new[key]["hit"]:
            print(f"{key[0]} {key[1]}: {'LOST' if old[key]['hit'] else 'GAINED'}  {new[key]['q'][:80]}")
            print(f"   before: {old[key]['titles'][:5]}")
            print(f"   after : {new[key]['titles'][:5]}")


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
        items = [i for i in getattr(questions, name.upper(), []) if expected_patterns(i)]
        got = 0
        for item in items:
            q = item["q"]
            search = " ".join([q] + statute_words(q))
            patterns = expected_patterns(item)
            try:
                cases, notes = team._search_cases(q, search)
            except Exception as e:  # noqa: BLE001
                cases, notes = [], [f"judgment search failed: {e!r}"]
            # what the search had before the gate (the same call _search_cases makes; the search is deterministic)
            try:
                raw = team.judgments.search(search, k=researchers.CASE_HITS)
            except Exception:  # noqa: BLE001
                raw = []
            titles = [h.get("title") or "" for h in cases]
            hit = case_hit(titles, patterns)
            got += hit
            rows.append({"set": name, "id": item["id"], "q": q, "hit": hit, "expected": patterns,
                         "titles": titles, "notes": notes, "search_text": search,
                         "kept": [{"title": h.get("title"), "score": h.get("score"), "legal": h.get("legal_score"),
                                   "leading_for": h.get("leading_for")} for h in cases],
                         "before_gate": [{"title": h.get("title"), "score": round(float(h.get("score") or 0), 3),
                                          "legal": None if h.get("legal_score") is None else round(float(h["legal_score"]), 3),
                                          "leading_for": h.get("leading_for", "")} for h in raw],
                         "before_gate_hit": case_hit([h.get("title") or "" for h in raw], patterns)})
            print(f"{name} {item['id']}: {'HIT ' if hit else 'miss'} {titles[:3]}", flush=True)
        totals[name] = (got, len(items))
    every = sum(g for g, _ in totals.values()), sum(n for _, n in totals.values())
    print("\ncase hit@5")
    for name, (g, n) in totals.items():
        print(f"  {name:8s} {g:3d} / {n:3d}")
    print(f"  {'all':8s} {every[0]:3d} / {every[1]:3d}   ({time.time() - started:.0f} s)")
    out = ROOT / "eval_rag" / "results" / f"casetrace_{label}_{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"label": label, "totals": totals, "rows": rows}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"saved -> {out}")


if __name__ == "__main__":
    main(sys.argv[1:])

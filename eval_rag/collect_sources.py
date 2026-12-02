"""Run LexCrew's own search (what the MCP tools return) for a question set and save every source, so a writer
model can answer from exactly these sources (2026-12-02: Claude-as-writer benchmark).

    python -B eval_rag/collect_sources.py <set> <out.json>          set: new | holdout | lay | dev | areas

For each question: the search text Nexus builds (question + the law's own words), the Act sections LexScan returns
(full section text, trimmed to 4,000 characters around the matched piece) and the judgments CaseTrace returns (passage text, 2,500 characters),
plus the date note (old codes before 1 July 2024).
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in [ROOT, ROOT / "core", *sorted((ROOT / "agents").iterdir()), ROOT / "eval_rag"]:
    if p.is_dir():
        sys.path.insert(0, str(p))

import questions                                                  # noqa: E402
import researchers                                                # noqa: E402
from jallad_brain import NEW_CODES_FROM, find_date, statute_words  # noqa: E402

which, out = sys.argv[1], Path(sys.argv[2])
items = {"new": getattr(questions, "NEW", []), "holdout": questions.HOLDOUT, "lay": questions.LAY,
         "dev": questions.DEV, "areas": questions.AREAS}[which]
team = researchers.Researchers()
rows, started = [], time.time()
for item in items:
    q = item["q"]
    search = " ".join([q] + statute_words(q))
    when, _ = find_date(q)
    try:
        laws, notes = team._search_law(q, search)
    except Exception as e:  # noqa: BLE001
        laws, notes = [], [f"law search failed: {e!r}"]
    try:
        cases, _ = team._search_cases(q, search)
    except Exception as e:  # noqa: BLE001
        cases = []
        notes = list(notes) + [f"judgment search failed: {e!r}"]
    rows.append({
        "id": item["id"], "q": q, "search_text": search,
        "date_note": ("event before 1 July 2024: the old IPC/CrPC/Evidence Act may apply" if when and when < NEW_CODES_FROM
                      else "assume on or after 1 July 2024: BNS/BNSS/BSA apply"),
        "notes": list(notes),
        "acts": [{"act": h.get("act"), "section": h.get("section"), "heading": h.get("heading"),
                  "score": h.get("score"), "jurisdiction": h.get("jurisdiction"),
                  # kept around the matched piece, heading first (researchers.trim_around, 2026-12-02 step 1)
                  "text": researchers.trim_around(h.get("text"), 4000, h.get("match_at") or 0)[0]} for h in laws],
        "judgments": [{"title": h.get("title"), "citation": h.get("citation"), "date": h.get("date"),
                       "paragraph": h.get("paragraph"), "score": h.get("score"), "leading_for": h.get("leading_for"),
                       "role": h.get("role"), "text": (h.get("text") or "")[:2500]} for h in cases],
    })
    print(f"{item['id']}: {len(laws)} sections, {len(cases)} judgments ({time.time() - started:.0f} s)", flush=True)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"saved {len(rows)} questions -> {out}")

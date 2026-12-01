"""Run scenario questions through the real LexCrew pipeline and score the answers.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" eval_rag\\run_eval.py dev            all DEV questions
    & "C:\\RAG System\\.venv\\Scripts\\python.exe" eval_rag\\run_eval.py holdout
    & "C:\\RAG System\\.venv\\Scripts\\python.exe" eval_rag\\run_eval.py dev D01 D06    only these

Nothing is saved to the lawyer queue and saved (approved) answers are NOT reused, so every
answer is made fresh. Results: eval_rag/results/<set>_<time>.json and a printed table.

Scores per question:
  law_found / case_found   the expected law / leading judgment was among what the researchers found
  law_cited / case_cited   ... and the final checked answer actually rests on it
  off_topic                the answer cites an Act that has nothing to do with the question
  key                      the written answer contains the key fact
  points                   how many checked points the answer has
"""
import json
import logging
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NYAYA_STATE_DIR", str(HERE / "state"))        # never the real lawyer queue
sys.dont_write_bytecode = True

from langgraph.types import Command                                     # noqa: E402

import jallad                                                           # noqa: E402
import analysis                                                         # noqa: E402
from questions import AREAS, DEV, HOLDOUT, LAY                          # noqa: E402

REPLY = "It happened in Delhi last month."


def build():
    import answer_writer, compliance, jallad_brain, opposing             # noqa: E401
    from jallad_graph import build_graph
    team = jallad.Researchers()
    return build_graph(legal=team.legal(), case=team.case(),
                       understand=jallad_brain.understand, validate=jallad_brain.validate,
                       analyse=analysis.analyse, check=analysis.check, write=analysis.write,
                       attack=opposing.attack, assess=compliance.assess, rewrite=answer_writer.rewrite,
                       as_text=answer_writer.as_text, lookup=lambda *a, **k: None)


def run_one(app, item, tag):
    config = {"configurable": {"thread_id": f"eval-{item['id']}-{tag}"}, "recursion_limit": 80}
    payload, started, asked_back = {"query": item["q"]}, time.time(), []
    while True:
        for _ in app.stream(payload, config, stream_mode="updates"):
            pass
        snapshot = app.get_state(config)
        if not snapshot.next:
            break
        asked = snapshot.tasks[0].interrupts[0].value
        if "question" in asked and len(asked_back) < 2:
            asked_back.append(asked["question"])
            payload = Command(resume=item.get("reply", REPLY))
            continue
        break                                                           # waiting for a lawyer: read the draft
    return snapshot.values, asked_back, time.time() - started


def cited(state):
    if not state.get("verification"):
        return [], []
    points = analysis.view(state)["points"]
    return [p for p in points if p["type"] == "law"], [p for p in points if p["type"] == "case"]


def law_match(name, expected):
    for act, sections in expected:
        if act.lower() in name.lower():
            m = re.search(r"section (\S+)$", name)
            if not sections or (m and m[1] in sections):
                return True
    return False


def score(item, state, asked_back, seconds):
    law_hits = (state.get("legal_result") or {}).get("hits", [])
    case_hits = (state.get("case_result") or {}).get("hits", [])
    law_pts, case_pts = cited(state)
    written = ((state.get("written") or {}).get("text") or state.get("plain_answer") or state.get("final") or "")
    hit_names = [f"{h['act']}, section {h['section']}" if h.get("section") else h["act"] for h in law_hits]
    allowed = [a for a, _ in item["law"]] + item["allow"]
    off = [p["source"] for p in law_pts if not any(a.lower() in p["source"].lower() for a in allowed)]
    case_rx = [re.compile(r, re.IGNORECASE) for r in item["cases"]]
    return {
        "id": item["id"], "q": item["q"], "seconds": round(seconds),
        "asked_back": asked_back, "understood": (state.get("case_file") or {}).get("understood"),
        "law_found": (not item["law"]) or any(law_match(n, item["law"]) for n in hit_names),
        "law_cited": (not item["law"]) or any(law_match(p["source"], item["law"]) for p in law_pts),
        "case_found": (not item["cases"]) or any(r.search(h["title"] or "") for h in case_hits for r in case_rx),
        "case_cited": (not item["cases"]) or any(r.search(p["source"]) for p in case_pts for r in case_rx),
        "off_topic": off, "key": bool(re.search(item["key"], written, re.IGNORECASE)),
        "points": len(law_pts) + len(case_pts),
        "law_hits": [f"{n} [{h['score']}]" for n, h in zip(hit_names, law_hits)],
        "case_hits": [f"{h['title']} | {h.get('citation')} | para {h['paragraph']} [{h['score']}]" for h in case_hits],
        "law_points": [{"source": p["source"], "summary": p["summary"], "quote": p["quote"][:300]} for p in law_pts],
        "case_points": [{"source": p["source"], "summary": p["summary"], "quote": p["quote"][:300], "notes": p["notes"]}
                        for p in case_pts],
        "rejected": [{"source": r.get("source"), "point": r.get("point", "")[:160], "why": r.get("why", "")}
                     for r in (state.get("verification") or {}).get("rejected", [])],
        "written": written,
        "negative": item.get("negative", False),
        # what happened between the agents, so a wrong or changing answer can be traced to where it went wrong
        "search_text": (state.get("case_file") or {}).get("question"),
        "laws_set_aside": [f"{h.get('act')}, s. {h.get('section')}: {h.get('why')}"
                           for h in (state.get("legal_result") or {}).get("set_aside", [])],
        "objected": [{"point": p[:160], "why": why} for p, why in ((state.get("opposing") or {}).get("objections") or {}).items()],
        "send_backs": state.get("send_backs", 0),
        "short_from": (state.get("written") or {}).get("short_from"),
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    logging.disable(logging.INFO)
    args = sys.argv[1:]
    repeat = 1
    if "--repeat" in args:                          # the same questions again, to see what changes run to run
        at = args.index("--repeat")
        repeat, args = int(args[at + 1]), args[:at] + args[at + 2:]
    which = args[0] if args else "dev"
    items = {"dev": DEV, "holdout": HOLDOUT, "areas": AREAS, "lay": LAY, "all": DEV + HOLDOUT}[which]
    only = set(args[1:])
    if only:
        items = [i for i in items if i["id"] in only]
    tag = time.strftime("%Y%m%d-%H%M%S")
    print(f"loading ... ({len(items)} questions)", flush=True)
    app = build()
    results = []
    for item in [i for _ in range(repeat) for i in items]:
        run = sum(r["id"] == item["id"] for r in results) + 1
        try:
            state, asked_back, seconds = run_one(app, item, f"{tag}-{run}")
            r = score(item, state, asked_back, seconds)
        except Exception as error:                                     # one failure must not stop the run
            r = {"id": item["id"], "q": item["q"], "error": repr(error)}
        r["run"] = run
        results.append(r)
        if "error" in r:
            print(f"{r['id']} ERROR {r['error']}", flush=True)
        else:
            flags = " ".join(f"{k}={'Y' if r[k] else 'n'}" for k in ("law_found", "law_cited", "case_found", "case_cited", "key"))
            print(f"{r['id']} {flags} points={r['points']} off_topic={len(r['off_topic'])} {r['seconds']}s", flush=True)
    out = HERE / "results" / f"{which}_{tag}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = [r for r in results if "error" not in r]
    n = max(len(ok), 1)
    print(f"\n{which}: {len(ok)} answered, {len(results) - len(ok)} errors -> {out.relative_to(ROOT)}")
    for k in ("law_found", "law_cited", "case_found", "case_cited", "key"):
        print(f"  {k:11} {sum(bool(r[k]) for r in ok)}/{len(ok)}  ({100 * sum(bool(r[k]) for r in ok) / n:.0f}%)")
    print(f"  off-topic Acts cited in {sum(bool(r['off_topic']) for r in ok)} answers; "
          f"no checked point at all in {sum(r['points'] == 0 for r in ok if not r['negative'])}")
    if repeat > 1:                                  # which stage changed between runs of the same question
        for qid in dict.fromkeys(r["id"] for r in ok):
            runs = [r for r in ok if r["id"] == qid]
            changed = [stage for stage, key in (("search words", "search_text"), ("laws found", "law_hits"),
                                                ("judgments found", "case_hits"), ("points", "law_points"),
                                                ("case points", "case_points"), ("objections", "objected"),
                                                ("answer", "written"))
                       if len({json.dumps(r[key], sort_keys=True) for r in runs}) > 1]
            print(f"  {qid}: {'same every run' if not changed else 'changed: ' + ', '.join(changed)}")


if __name__ == "__main__":
    main()

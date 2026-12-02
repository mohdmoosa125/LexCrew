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
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[1]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import logging
import os
import re
import subprocess
import sys
import threading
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
import llm                                                              # noqa: E402
import tracing                                                          # noqa: E402
from questions import AREAS, DEV, HOLDOUT, LAY, NEW, OLDSEC                   # noqa: E402

REPLY = "It happened in Delhi last month."


def build():
    import answer_writer, compliance, jallad_brain, opposing             # noqa: E401
    from jallad_graph import build_graph
    team = jallad.Researchers()
    return build_graph(legal=team.legal(), case=team.case(),
                       understand=jallad_brain.understand, validate=jallad_brain.validate,
                       analyse=analysis.analyse, repair=analysis.repair_claims, check=analysis.check, write=analysis.write,
                       attack=opposing.attack, assess=compliance.assess, rewrite=answer_writer.rewrite,
                       as_text=answer_writer.as_text, lookup=lambda *a, **k: None)


class GPU:
    """Samples the graphics card's used memory every 2 seconds (nvidia-smi), for the benchmark."""

    def __init__(self):
        self.samples, self._stop = [], threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self._stop.is_set():
            try:
                used = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                                      capture_output=True, text=True, timeout=10).stdout.split(",")
                self.samples.append((time.time(), int(used[0]), int(used[1])))
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                pass
            self._stop.wait(2)

    def peak(self, since):
        values = [mib for t, mib, _ in self.samples if t >= since]
        return max(values) if values else None


def library_fingerprint():
    """Which Acts library and judgment index answered: if this changes inside a run, the run mixed libraries."""
    meta = ROOT / "library" / "acts" / "indexes" / "full" / "index_meta.json"
    acts = json.loads(meta.read_text(encoding="utf-8")).get("chunks_sha256", "")[:12] if meta.exists() else "none"
    vectors = ROOT / "library" / "judgments" / "vectors.f16"      # moved from judgments_aws/index on 2026-12-01
    judgments = f"{vectors.stat().st_size}-{int(vectors.stat().st_mtime)}" if vectors.exists() else "none"
    return f"acts:{acts} judgments:{judgments}"


def model_calls(since):
    """The model calls made since a time, summed up (from llm.CALLS)."""
    calls = [c for c in list(llm.CALLS) if c["start"] >= since]
    by_agent = {}
    for c in calls:
        a = by_agent.setdefault(c["agent"], {"calls": 0, "seconds": 0.0})
        a["calls"] += 1
        a["seconds"] = round(a["seconds"] + c["seconds"], 2)
    ends = sorted([(c["start"], 1) for c in calls] + [(c["start"] + c["seconds"], -1) for c in calls])
    running = peak = 0
    for _, step in ends:
        running += step
        peak = max(peak, running)
    return {"count": len(calls), "failed": [c["outcome"] for c in calls if c["outcome"] != "ok"],
            "retries": sum(c["attempt"] > 1 for c in calls), "seconds": round(sum(c["seconds"] for c in calls), 1),
            "prompt_tokens": sum(c.get("prompt_tokens") or 0 for c in calls),
            "output_tokens": sum(c.get("output_tokens") or 0 for c in calls),
            "load_seconds": round(sum(c.get("load_seconds") or 0 for c in calls), 1),
            "peak_concurrent": peak, "by_agent": by_agent}


def run_one(app, item, tag):
    config = {"configurable": {"thread_id": f"eval-{item['id']}-{tag}"}, "recursion_limit": 80}
    payload, started, asked_back = {"query": item["q"]}, time.time(), []
    steps, last = [], time.time()
    while True:
        for update in app.stream(payload, config, stream_mode="updates"):
            now = time.time()
            for node in update:
                if node != "__interrupt__":
                    steps.append((node, round(now - last, 2)))   # time since the previous agent reported
            last = now
        snapshot = app.get_state(config)
        if not snapshot.next:
            break
        asked = snapshot.tasks[0].interrupts[0].value
        if "question" in asked and len(asked_back) < 2:
            asked_back.append(asked["question"])
            payload = Command(resume=item.get("reply", REPLY))
            last = time.time()
            continue
        break                                                           # waiting for a lawyer: read the draft
    RUN_STEPS[:] = steps
    return snapshot.values, asked_back, time.time() - started


RUN_STEPS = []          # the agents of the last run_one, in order, with seconds each


def handoff_checks(state):
    """Did each agent's work reach the next one intact? Counts of breaks, so 0 everywhere is the goal."""
    draft, checked = state.get("draft") or {}, state.get("verification") or {}
    evidence, claims = draft.get("evidence") or {}, draft.get("claims") or []
    label = lambda c: c.get("source", "").strip().strip("[]").upper()
    drafted = {c.get("point") for c in claims}
    objections = (state.get("opposing") or {}).get("objections") or {}
    shown = {p["source"] for p in analysis.view(state)["points"]} if checked else set()
    cited = [c["name"] for c in ((state.get("written") or {}).get("citations") or [])]
    from answer_writer import citation_name
    return {
        "claims_naming_missing_source": sum(label(c) not in evidence for c in claims),     # Insight -> CiteProof
        "objections_not_matching_a_claim": sum(k not in drafted for k in objections),     # Counterpoint -> CiteProof
        "passed_quote_not_in_source": sum(analysis.plain(c["quote"]).strip(" .\"'") not in
                                          analysis.plain(evidence.get(c["source"], {}).get("text", ""))
                                          for c in checked.get("passed", [])),           # CiteProof -> Scribe
        "answer_citations_not_from_checked_points": sum(n not in {citation_name(s) for s in shown} for n in cited),
        # researchers -> Insight: every retrieved source is either in the evidence or listed as left out, with a reason
        "retrieved_sources_missing_from_evidence": max(0, len((state.get("legal_result") or {}).get("hits", []))
                                                       + len((state.get("case_result") or {}).get("hits", []))
                                                       - len(evidence) - len(draft.get("left_out") or []))
        if draft else 0,
    }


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
    # 2026-12-02 (benchmark audit): the key was searched in the whole text, so the fixed footer "not legal advice"
    # passed keys containing "not" even on a refusal. Only the answer itself is searched now.
    body = re.split(r"\n\s*IMPORTANT\b", written, maxsplit=1)[0]
    final = (state.get("written") or {})
    shown = [c["name"] for c in final.get("citations") or []]          # what the person actually sees
    shown_laws = [re.sub(r"\s+—\s+Section\s+", ", section ", n) for n in shown]
    return {
        "id": item["id"], "q": item["q"], "seconds": round(seconds),
        "asked_back": asked_back, "understood": (state.get("case_file") or {}).get("understood"),
        "law_found": (not item["law"]) or any(law_match(n, item["law"]) for n in hit_names),
        "law_cited": (not item["law"]) or any(law_match(p["source"], item["law"]) for p in law_pts),
        "case_found": (not item["cases"]) or any(r.search(h["title"] or "") for h in case_hits for r in case_rx),
        "case_cited": (not item["cases"]) or any(r.search(p["source"]) for p in case_pts for r in case_rx),
        "off_topic": off, "key": bool(re.search(item["key"], body, re.IGNORECASE)) and not final.get("withheld"),
        "key_loose": bool(re.search(item["key"], written, re.IGNORECASE)),      # the old check, for comparison
        # cited in the answer the person sees (the old law_cited / case_cited read CiteProof's list, before Scribe)
        "law_shown": (not item["law"]) or any(law_match(n, item["law"]) for n in shown_laws),
        "case_shown": (not item["cases"]) or any(r.search(n) for n in shown for r in case_rx),
        "withheld": final.get("withheld"),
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
        "risk": state.get("risk"), "risk_reasons": state.get("risk_reasons"),
        "coverage": (state.get("written") or {}).get("coverage") or [],
        "parts": (state.get("case_file") or {}).get("parts") or [],
        "evidence_dropped": len(((state.get("draft") or {}).get("left_out")) or []),
        # why each was left out: by design (a party's argument, an overruled judgment) or lost (no reading room)
        "evidence_left_out": [x.get("why", "")[:80] for x in ((state.get("draft") or {}).get("left_out")) or []],
        "model_calls_reused": llm.REUSED["calls"],
        "repairs": state.get("repairs", 0),
        "repair_history": [{k: h.get(k) for k in ("id", "stage", "outcome", "new_id")}
                           for h in ((state.get("draft") or {}).get("history") or [])],
        "claim_statuses": [{"id": c.get("id"), "status": c.get("status")} for bucket in ("passed", "rejected", "unavailable")
                           for c in (state.get("verification") or {}).get(bucket, [])],
        "short_from": (state.get("written") or {}).get("short_from"),
        # verified points Scribe did not use, each with its reason (step 9: never a silent drop)
        "scribe_left_out": [{"source": x.get("source", "")[:90], "why": x.get("why", "")[:120]}
                            for x in (state.get("written") or {}).get("left_out") or []],
    }


def capture(item, state):
    """EVAL_CAPTURE=<file.jsonl>: keep Scribe's exact input (the checked points) and output, so another writer can
    be compared on the SAME verified points (step 9 model comparison). Off unless the variable is set."""
    path = os.environ.get("EVAL_CAPTURE")
    if not path or not state.get("verification"):
        return
    case = state.get("case_file") or {}
    row = {"id": item["id"], "q": item["q"], "understood": case.get("understood"), "parts": case.get("parts") or [],
           "warnings": state.get("warnings") or [], "checked": analysis.view(state),
           "written": state.get("written") or {}}
    with open(path, "a", encoding="utf-8") as out:
        out.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    logging.disable(logging.INFO)
    args = sys.argv[1:]
    repeat = 1
    if "--repeat" in args:                          # the same questions again, to see what changes run to run
        at = args.index("--repeat")
        repeat, args = int(args[at + 1]), args[:at] + args[at + 2:]
    which = args[0] if args else "dev"
    items = {"dev": DEV, "holdout": HOLDOUT, "areas": AREAS, "lay": LAY, "all": DEV + HOLDOUT, "old": OLDSEC,
             "new": NEW,
             "every": DEV + HOLDOUT + AREAS + LAY + OLDSEC + NEW}[which]  # "every" + ids: pick questions from any set
    only = set(args[1:])
    if only:
        items = [i for i in items if i["id"] in only]
    tag = time.strftime("%Y%m%d-%H%M%S")
    print(f"loading ... ({len(items)} questions)", flush=True)
    app = build()
    results, gpu = [], GPU()
    for item in [i for _ in range(repeat) for i in items]:
        run = sum(r["id"] == item["id"] for r in results) + 1
        started = time.time()
        try:
            state, asked_back, seconds = run_one(app, item, f"{tag}-{run}")
            r = score(item, state, asked_back, seconds)
            r["agents"] = list(RUN_STEPS)
            r["checks"] = handoff_checks(state)
            r["trace"] = tracing.save(tracing.build(tracing.new_id(), item["q"], state, RUN_STEPS, started)).stem
            capture(item, state)
        except Exception as error:                                     # one failure must not stop the run
            r = {"id": item["id"], "q": item["q"], "error": repr(error)}
        r.update(run=run, model=model_calls(started), gpu_peak_mib=gpu.peak(started),
                 wall_seconds=round(time.time() - started, 1), library=library_fingerprint())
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

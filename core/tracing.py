"""Trace one question through LexCrew's agents: which agent ran when, every model call, the evidence ids,
each claim's verdict and the final status. One JSON file per question.

Privacy: no question text and no answer text are stored - only their length and a fingerprint - so a trace
can be kept and shared for debugging. Evidence is identified by Act/section or judgment/paragraph.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" tracing.py <request id>      show one trace
    & "C:\\RAG System\\.venv\\Scripts\\python.exe" tracing.py --last 5          the latest five, one line each
"""
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

import llm

ROOT = Path(__file__).resolve().parents[1]
TRACES = (Path(os.environ["NYAYA_STATE_DIR"]) if os.environ.get("NYAYA_STATE_DIR") else ROOT / "library") / "traces"


def new_id():
    return uuid.uuid4().hex[:12]


def fingerprint(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


def evidence_ids(state):
    law = [{"id": f"{h.get('act')} s.{h.get('section')}", "score": h.get("score"), "replaced": h.get("replaced", False)}
           for h in (state.get("legal_result") or {}).get("hits", [])]
    aside = [{"id": f"{h.get('act')} s.{h.get('section')}", "why": h.get("why")}
             for h in (state.get("legal_result") or {}).get("set_aside", [])]
    cases = [{"id": f"{h.get('citation') or h.get('title')} para {h.get('paragraph')}", "score": h.get("score")}
             for h in (state.get("case_result") or {}).get("hits", [])]
    return {"law": law, "law_set_aside": aside, "cases": cases}


def verdicts(state):
    """Each claim by its stable id: source, CiteProof's verdict and Counterpoint's objection."""
    draft, checked = state.get("draft") or {}, state.get("verification") or {}
    opposing = state.get("opposing") or {}
    by_id = opposing.get("objections_by_id") or {}
    names = {k: v.get("name") for k, v in (draft.get("evidence") or {}).items()}
    out = []
    for c in draft.get("claims") or []:
        label = (c.get("source") or "").strip().strip("[]").upper()
        out.append({"id": c.get("id"), "source": names.get(label, label), "verdict": "not checked",
                    "objection": by_id.get(c.get("id")) or opposing.get("objections", {}).get(c.get("point"))})
    by_claim = {c["id"]: c for c in out if c["id"]}
    for verdict, items in (("passed", checked.get("passed", [])), ("rejected", checked.get("rejected", [])),
                           ("unavailable", checked.get("unavailable", [])), ("law words only", checked.get("words_only", []))):
        for item in items:
            entry = by_claim.get(item.get("id"))
            if entry:
                entry["verdict"] = verdict
                if item.get("why"):
                    entry["reason"] = item["why"].split(":")[0]
    return out


def final_status(state, held=False):
    written = state.get("written") or {}
    if held:
        return "held for a lawyer"
    if written.get("withheld"):
        return f"refused: {written['withheld']}"
    if written.get("points"):
        return "answered"
    return "no answer written" if not state.get("final") else "answered (no checked points)"


def build(request_id, question, state, steps, since, held=False, error=None):
    calls = [c for c in list(llm.CALLS) if c["start"] >= since]
    return {
        "request_id": request_id, "started": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(since)),
        "seconds": round(time.time() - since, 2),
        "question": {"length": len(question or ""), "fingerprint": fingerprint(question)},
        "agents": [{"agent": node, "seconds": secs} for node, secs in steps],
        "model_calls": [{k: c.get(k) for k in ("agent", "attempt", "outcome", "wait", "seconds",
                                               "prompt_tokens", "output_tokens")} for c in calls],
        "evidence": evidence_ids(state),
        "claims": verdicts(state),
        "statuses": {"insight": (state.get("draft") or {}).get("status"),
                     "counterpoint": (state.get("opposing") or {}).get("status"),
                     "risk": state.get("risk"), "risk_reasons": state.get("risk_reasons"),
                     "send_backs": state.get("send_backs", 0), "escalated": state.get("escalate", False)},
        "final": "error" if error else final_status(state, held),
        "error": error,
    }


def save(trace):
    folder = TRACES / trace["started"][:10]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{trace['request_id']}.json"
    path.write_text(json.dumps(trace, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return path


def find(request_id):
    return next(TRACES.glob(f"*/{request_id}.json"), None)


def show(trace):
    print(f"request {trace['request_id']}  {trace['started']}  {trace['seconds']} s  -> {trace['final']}")
    print("agents: " + " > ".join(f"{a['agent']} {a['seconds']}s" for a in trace["agents"] if a["agent"] != "jallad"))
    calls = trace["model_calls"]
    failed = [c for c in calls if c["outcome"] != "ok"]
    print(f"model calls: {len(calls)}, failed {len(failed)}, waited {sum(c.get('wait') or 0 for c in calls):.1f} s")
    for kind in ("law", "law_set_aside", "cases"):
        for e in trace["evidence"][kind]:
            print(f"  {kind:14} {e['id']}  {e.get('score', '')}{'  ' + e['why'] if e.get('why') else ''}")
    for c in trace["claims"]:
        print(f"  claim {c['id']}: {c['verdict']:12} {c['source']}"
              + (f"  [{c['reason']}]" if c.get("reason") else "") + (f"  objection: {c['objection']}" if c.get("objection") else ""))
    print("statuses:", trace["statuses"])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["--last"]:
        files = sorted(TRACES.glob("*/*.json"), key=lambda p: p.stat().st_mtime)[-int(sys.argv[2] if len(sys.argv) > 2 else 5):]
        for f in files:
            t = json.loads(f.read_text(encoding="utf-8"))
            print(f"{t['request_id']}  {t['started']}  {t['seconds']:6.1f} s  {t['final']}")
        return
    path = find(sys.argv[1])
    print("No such trace." if not path else "") if not path else show(json.loads(path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()

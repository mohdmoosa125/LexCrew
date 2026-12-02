"""Score an Ollama model on the held-out test set (no AI judge: everything is checked by code).

  python eval_ft.py --model qwen2.5:7b            # baseline (before fine-tuning)
  python eval_ft.py --model lexcrew-v1            # after fine-tuning
  python eval_ft.py --model X --test ready/test_code_only.jsonl --limit 40

Per task, "pass" means:
  grounded/mapping/case/explain : every "double-quoted" passage is word-for-word in the sources
                                  AND every [S#] citation points at a real source AND at least one citation
  not_in_sources               : says the sources do not cover it AND invents no quote
  relevance                    : JSON with the right relevant true/false
  risk                         : JSON with the right needs_lawyer true/false
  understand                   : JSON with the right area
  check                        : JSON with the right overall pass/fail
"""
import argparse
import json
import re
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "distill"))
import gen  # noqa: E402  (reuse its quote/citation checkers)

REFUSE = re.compile(r"(do(es)? not|don't|doesn't|cannot|can't|unable)\b.{0,40}\b(contain|cover|answer|address|say|include|mention|provide|find|specif)|"
                    r"\bnot (covered|in the sources|found|provided|addressed)|no (information|provision)", re.I | re.S)


def chat(model, messages, url="http://127.0.0.1:11434/api/chat"):
    body = {"model": model, "stream": False, "messages": messages, "keep_alive": "10m",
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 700}}
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())["message"]["content"]


def as_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None


def score(task, ref, out, user):
    if task in ("relevance", "risk", "understand", "check"):
        j, r = as_json(out), json.loads(ref)
        if j is None:
            return {"json": False, "pass": False}
        field = {"relevance": "relevant", "risk": "needs_lawyer", "understand": "area", "check": "overall"}[task]
        return {"json": True, "pass": j.get(field) == r.get(field)}
    srcs = user.split("Question:")[0]
    qerr = gen.quotes_ok(out, srcs, need=0)
    n = len(re.findall(r"\[S\d+\]", srcs))
    cerr = gen.cites_ok(out, n, need=(task != "not_in_sources"))
    if task == "not_in_sources":
        return {"pass": bool(REFUSE.search(out)) and not qerr, "fake_quote": bool(qerr)}
    return {"pass": not qerr and not cerr, "fake_quote": bool(qerr), "bad_cite": bool(cerr)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--test", default="ready/test_all.jsonl")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    rows = [json.loads(l) for l in (HERE / a.test).open(encoding="utf-8")]
    if a.limit:
        rows = rows[:a.limit]
    res, t0, samples = defaultdict(list), time.time(), []
    for i, r in enumerate(rows, 1):
        m = r["messages"]
        try:
            out = chat(a.model, m[:2])
        except OSError as e:
            sys.exit(f"Ollama error: {e}")
        s = score(r["task"], m[2]["content"], out, m[1]["content"])
        res[r["task"]].append(s)
        samples.append({"task": r["task"], "pass": s["pass"], "output": out[:600]})
        print(f"\r{i}/{len(rows)} {time.time() - t0:.0f}s", end="", flush=True)
    print()
    summary, tot, ok = {}, 0, 0
    for t, v in sorted(res.items()):
        p = sum(x["pass"] for x in v)
        summary[t] = {"n": len(v), "pass": p, "pct": round(100 * p / len(v), 1),
                      "fake_quote": sum(x.get("fake_quote", False) for x in v),
                      "bad_json": sum(not x.get("json", True) for x in v)}
        tot += len(v)
        ok += p
        print(f"{t:15} {p:3}/{len(v):3} = {summary[t]['pct']:5.1f}%  fake quotes {summary[t]['fake_quote']}  bad json {summary[t]['bad_json']}")
    print(f"{'OVERALL':15} {ok}/{tot} = {100 * ok / tot:.1f}%")
    out_path = HERE / "ready" / f"eval_{re.sub(r'[^A-Za-z0-9.]+', '_', a.model)}.json"
    out_path.write_text(json.dumps({"model": a.model, "overall_pct": round(100 * ok / tot, 1), "by_task": summary,
                                    "samples": samples}, indent=1), encoding="utf-8")
    print("saved", out_path)


if __name__ == "__main__":
    main()

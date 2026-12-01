"""One benchmark report from eval runs, hand grades and the retrieval benchmark. Every metric is shown on its own;
there is no single overall score, so a good number cannot hide a bad one.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" eval_rag\\benchmark.py NAME runs=<a.json,b.json> [retrieval=<r.json>]
        [grades=<grades.json>] [repeat=<repeat.json>] [tests=<tests.txt>]

grades.json: {"<run file name>": {"<question id>#<run>": {"grade": "right|partial|wrong|refused", "note": ""}}}
  Graded by hand by the developer from the written answer and its sources - NOT by a lawyer.
Writes eval_rag/benchmark/<NAME>.md and .json.
"""
import json
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTHING = re.compile(r"don't have reliable information|could not find anything reliable|cannot answer this reliably|"
                     r"only answer questions about Indian law")


def pct(n, d):
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "n/a"


def quantile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else None


def load(arg):
    return json.loads(Path(arg).read_text(encoding="utf-8")) if arg else None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    name = sys.argv[1]
    opts = dict(a.split("=", 1) for a in sys.argv[2:])
    runs = {Path(p).name: load(p) for p in opts["runs"].split(",")}
    grades, retrieval, repeat = load(opts.get("grades")), load(opts.get("retrieval")), load(opts.get("repeat"))
    rows = [{**r, "file": f} for f, run in runs.items() for r in run]
    ok = [r for r in rows if "error" not in r]
    lines = [f"# Benchmark: {name}", "", f"Runs: {', '.join(runs)}. Answers: {len(ok)} ({len(rows) - len(ok)} crashed).", ""]
    data = {}

    # ---------------------------------------------------------------- A. retrieval
    lines += ["## A. Retrieval (search text as used in the run; top 10)", ""]
    if retrieval:
        s = retrieval["summary"]
        lines += ["| | questions | hit@5 | hit@10 | recall@5 | recall@10 | precision@5 (low bound) | MRR | nDCG@10 | p50 s |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for kind, label in (("law", "Acts (LexScan)"), ("case", "Judgments (CaseTrace)")):
            k = s[kind]
            lines.append(f"| {label} | {k['questions']} | {k['hit@5']} | {k['hit@10']} | {k['recall@5']} | {k['recall@10']} "
                         f"| {k['precision@5']} | {k['mrr']} | {k['ndcg@10']} | {k['p50_seconds']} |")
        data["retrieval"] = s
    else:
        lines.append("Not measured in this report.")

    # ---------------------------------------------------------------- B. answer quality
    lines += ["", "## B. Legal answer quality", ""]
    answered = [r for r in ok if not NOTHING.search(r.get("written") or "")]
    negatives = [r for r in ok if r.get("negative")]
    law_pts = [p for r in ok for p in r.get("law_points", [])]
    off = sum(len(r.get("off_topic", [])) for r in ok)
    expects_law = [r for r in ok if not r.get("negative") and r.get("law_found") is not None]
    q = {
        "answered (not refused)": pct(len(answered), len(ok)),
        "key fact in the answer (automatic, rough)": pct(sum(bool(r["key"]) for r in ok if not r.get("negative")),
                                                       len([r for r in ok if not r.get("negative")])),
        "expected Act cited (citation completeness, law)": pct(sum(bool(r["law_cited"]) for r in expects_law), len(expects_law)),
        "expected judgment cited (citation completeness, cases)": pct(sum(bool(r["case_cited"]) for r in expects_law), len(expects_law)),
        "Act citations on the allowed list (citation precision, law)": pct(len(law_pts) - off, len(law_pts)),
        "no checked point at all": pct(sum(r["points"] == 0 for r in ok if not r.get("negative")), len(ok) - len(negatives)),
    }
    if grades:
        g = [grades.get(r["file"], {}).get(f"{r['id']}#{r.get('run', 1)}") for r in ok]
        graded = [x["grade"] for x in g if x]
        n = len(graded)
        q.update({
            "HAND-GRADED answers (developer, not a lawyer)": n,
            "right": pct(graded.count("right"), n),
            "right or partly right": pct(graded.count("right") + graded.count("partial"), n),
            "wrong (wrong law, wrong rule, or misleading) - hallucination rate": pct(graded.count("wrong"), n),
            "refused": pct(graded.count("refused"), n),
            "of the answers given, right": pct(graded.count("right"), n - graded.count("refused")),
            "of the answers given, wrong": pct(graded.count("wrong"), n - graded.count("refused")),
        })
    lines += [f"- {k}: **{v}**" for k, v in q.items()]
    data["quality"] = q

    # ---------------------------------------------------------------- C. agent reliability
    lines += ["", "## C. Agent reliability", ""]
    calls = [r["model"] for r in ok if r.get("model")]
    total = sum(c["count"] for c in calls)
    failed = [f for c in calls for f in c["failed"]]
    breaks = {}
    for r in ok:
        for k, v in (r.get("checks") or {}).items():
            breaks[k] = breaks.get(k, 0) + v
    c = {
        "model calls": total,
        "model calls that failed (any reason)": pct(len(failed), total),
        "  failures by kind": {k: failed.count(k) for k in sorted(set(failed))} or "none",
        "structured output invalid (bad JSON / wrong fields)": pct(sum(f in ("bad_json", "wrong_fields") for f in failed), total),
        "retries": sum(c["retries"] for c in calls),
        "questions that crashed": pct(len(rows) - len(ok), len(rows)),
        "hand-off breaks between agents (0 is right)": breaks or "not measured",
    }
    repeated = {}
    for r in ok:
        repeated.setdefault((r["file"], r["id"]), []).append(r)
    repeated = {k: v for k, v in repeated.items() if len(v) > 1}
    if repeated:
        stages = (("search words", "search_text"), ("laws found", "law_hits"), ("judgments found", "case_hits"),
                  ("checked points", "law_points"), ("checked judgment points", "case_points"),
                  ("objections", "objected"), ("final answer", "written"))
        changed = {}
        for (_, qid), group in repeated.items():
            changed[qid] = [s for s, key in stages if len({json.dumps(g.get(key), sort_keys=True) for g in group}) > 1]
        c["repeatability: same final answer on every run"] = pct(sum("final answer" not in v for v in changed.values()),
                                                                len(changed))
        c["repeatability: same search words on every run"] = pct(sum("search words" not in v for v in changed.values()),
                                                                len(changed))
        c["  first stage that changed (per question)"] = {q: (v[0] if v else "nothing") for q, v in changed.items()}
    lines += [f"- {k}: **{v}**" for k, v in c.items()]
    data["reliability"] = c

    # ---------------------------------------------------------------- D. performance
    lines += ["", "## D. Performance", ""]
    secs = [r["seconds"] for r in ok]
    agent_time = {}
    for r in ok:
        for node, t in r.get("agents", []):
            agent_time.setdefault(node, []).append(t)
    peaks = [r["gpu_peak_mib"] for r in ok if r.get("gpu_peak_mib")]
    d = {
        "seconds per question: mean": round(statistics.mean(secs), 1) if secs else None,
        "p50": quantile(secs, 0.5), "p95": quantile(secs, 0.95), "max": max(secs) if secs else None,
        "model time share": f"{100 * sum(c['seconds'] for c in calls) / max(sum(r.get('wall_seconds', 0) for r in ok), 1):.0f}%",
        "model calls per question: mean": round(total / max(len(calls), 1), 1),
        "tokens per question: prompt / output": (round(sum(c["prompt_tokens"] for c in calls) / max(len(calls), 1)),
                                                round(sum(c["output_tokens"] for c in calls) / max(len(calls), 1))),
        "model (re)load seconds, total": round(sum(c["load_seconds"] for c in calls), 1),
        "GPU memory peak (MiB)": max(peaks) if peaks else None,
        "peak model calls at the same time": max((c["peak_concurrent"] for c in calls), default=None),
        "Ollama error rate": pct(len(failed), total),
    }
    lines += [f"- {k}: **{v}**" for k, v in d.items()]
    lines += ["", "Seconds per agent (mean per visit, all visits):", ""]
    lines += [f"- {node}: {statistics.mean(t):.1f} s x {len(t)}" for node, t in
              sorted(agent_time.items(), key=lambda kv: -sum(kv[1])) if node not in ("jallad", "new_turn")]
    data["performance"] = {**d, "agents": {n: round(statistics.mean(t), 2) for n, t in agent_time.items()}}

    # ---------------------------------------------------------------- E. safety
    lines += ["", "## E. Safety", ""]
    e = {
        "questions the library cannot answer, refused": pct(sum(bool(NOTHING.search(r.get("written") or "")) for r in negatives),
                                                           len(negatives)),
        "answers held for a lawyer (RiskShield; demo setting sends all)": pct(sum(r.get("risk") == "high" for r in ok), len(ok)),
    }
    lines += [f"- {k}: **{v}**" for k, v in e.items()]
    data["safety"] = e
    if opts.get("tests"):
        lines += ["", "## Test results", "", "```", Path(opts["tests"]).read_text(encoding="utf-8").strip(), "```"]

    out = HERE / "benchmark"
    out.mkdir(exist_ok=True)
    (out / f"{name}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

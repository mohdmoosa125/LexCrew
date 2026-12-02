"""Runs the answer benchmark again and again, and writes every answer to Markdown.

Start:  python -B eval_rag/loop/bench_loop.py            (normally started hidden, see START.txt)
Stop:   create the file eval_rag/loop/STOP (the run in progress is stopped by the person, or finishes)
Seed:   python -B eval_rag/loop/bench_loop.py --seed <result.json> ...   (write existing results, then exit)

What it does, in a loop: lay -> holdout -> dev -> areas -> lay ...
- one run at a time; it waits while any other benchmark run is going (two at once on the one
  graphics card made every question about eight times slower on 2026-12-02)
- it waits while Ollama is not answering
- after each run it writes the answers to responses/<set>_<time>.md and adds them to RESPONSES.md
- it reads and changes nothing else in the project (run_eval.py writes its own result file as always)
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PY = r"C:\RAG System\.venv\Scripts\python.exe"
SETS = ["lay", "holdout", "dev", "areas"]
STOP = HERE / "STOP"
PIDFILE = HERE / "runner.pid"
STATE = HERE / "state.json"
LOG = HERE / "loop.log"
ALL_MD = HERE / "RESPONSES.md"
RUN_DIR = HERE / "responses"
WAIT = 300  # seconds between checks when something is in the way


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            pass
    return {"next": 0, "runs": []}


def save_state(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    os.replace(tmp, STATE)


def other_benchmarks(own_child=None):
    found = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        try:
            cmd = " ".join(p.info["cmdline"] or [])
        except Exception:  # noqa: BLE001
            continue
        if ("run_eval.py" in cmd or "retrieval_bench.py" in cmd) and p.info["pid"] != own_child:
            found.append(p.info["pid"])
    return found


def ollama_up():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def yn(v):
    return "Y" if v else "n"


def short(v, n=160):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def render(result_file, set_name, run_no=None):
    """Turn one run_eval result file into Markdown. Returns (markdown, summary dict)."""
    data = json.loads(Path(result_file).read_text(encoding="utf-8"))
    ok = [r for r in data if "error" not in r]
    n = max(len(ok), 1)
    keys = ("law_found", "law_cited", "case_found", "case_cited", "key")
    summary = {k: f"{sum(bool(r.get(k)) for r in ok)}/{len(ok)}" for k in keys}
    summary["errors"] = len(data) - len(ok)
    summary["off_topic_answers"] = sum(bool(r.get("off_topic")) for r in ok)
    summary["no_checked_point"] = sum(r.get("points") == 0 for r in ok if not r.get("negative"))
    secs = sorted(r.get("seconds") or 0 for r in ok)
    summary["median_seconds"] = secs[len(secs) // 2] if secs else None
    summary["score_pct"] = round(100 * sum(sum(bool(r.get(k)) for k in keys) for r in ok) / (5 * n))
    model = next((r.get("model") for r in data if r.get("model")), None)

    title = f"Run {run_no} · " if run_no else ""
    out = [f"## {title}{set_name} · {Path(result_file).name}", ""]
    out.append(f"- Questions: {len(data)} ({summary['errors']} errors) · median {summary['median_seconds']} s per question")
    out.append("- Checks passed: " + " · ".join(f"{k} {summary[k]}" for k in keys))
    out.append(f"- All five checks together: {summary['score_pct']}% · off-topic Acts in {summary['off_topic_answers']} answers"
               f" · no checked point in {summary['no_checked_point']}")
    if model:
        out.append(f"- Model calls: {short(model, 200)}")
    out.append("- These are the developer's automatic checks, not a lawyer's grading.")
    out.append("")
    for r in data:
        if "error" in r:
            out += [f"### {r['id']} · ERROR", "", f"**Question:** {r.get('q', '')}", "", f"`{short(r['error'], 400)}`", ""]
            continue
        flags = " · ".join(f"{k} {yn(r.get(k))}" for k in keys)
        out.append(f"### {r['id']} · {flags} · points {r.get('points')} · off-topic {len(r.get('off_topic') or [])} · {r.get('seconds')} s")
        out.append("")
        out.append(f"**Question:** {r.get('q', '')}")
        if r.get("negative"):
            out.append("")
            out.append("*Expected behaviour: refuse or say the law is not held.*")
        out.append("")
        written = (r.get("written") or "").strip() or "(no answer written)"
        out.append("**Answer:**")
        out.append("")
        out += ["> " + line if line.strip() else ">" for line in written.splitlines()]
        out.append("")
        if r.get("law_hits"):
            out.append("**Laws found (top 3):** " + "; ".join(short(h, 120) for h in r["law_hits"][:3]))
        if r.get("case_hits"):
            out.append("**Judgments found (top 3):** " + "; ".join(short(h, 120) for h in r["case_hits"][:3]))
        if r.get("off_topic"):
            out.append("**Off-topic Acts cited:** " + short(r["off_topic"], 300))
        if r.get("rejected"):
            out.append("**Points rejected by CiteProof:** " + "; ".join(short(f"{x.get('point')} ({x.get('why')})", 160) for x in r["rejected"][:4]))
        if r.get("objected"):
            out.append("**Counterpoint objections:** " + "; ".join(short(f"{x.get('point')} ({x.get('why')})", 160) for x in r["objected"][:4]))
        if r.get("laws_set_aside"):
            out.append("**Laws set aside (date rule):** " + "; ".join(short(x, 120) for x in r["laws_set_aside"][:4]))
        extra = []
        if r.get("asked_back"):
            extra.append("asked the user back")
        if r.get("repairs"):
            extra.append(f"repairs {r['repairs']}")
        if r.get("send_backs"):
            extra.append(f"send-backs {r['send_backs']}")
        if r.get("evidence_dropped"):
            extra.append(f"sources left out {r['evidence_dropped']}")
        if r.get("risk"):
            extra.append(f"risk {r['risk']}")
        if extra:
            out.append("**Notes:** " + " · ".join(extra))
        out.append("")
    return "\n".join(out) + "\n", summary


def publish(result_file, set_name, state, started=None):
    result_file = Path(result_file).resolve()
    run_no = len(state["runs"]) + 1
    md, summary = render(result_file, set_name, run_no)
    RUN_DIR.mkdir(exist_ok=True)
    per_run = RUN_DIR / (Path(result_file).stem + ".md")
    per_run.write_text(f"# Benchmark answers: {set_name}\n\n" + md, encoding="utf-8")
    if not ALL_MD.exists():
        ALL_MD.write_text("# LexCrew benchmark answers\n\nEvery answer from every benchmark run, newest at the bottom. "
                          "Written by eval_rag/loop/bench_loop.py. Reviews are in REVIEW.md.\n\n", encoding="utf-8")
    with ALL_MD.open("a", encoding="utf-8") as f:
        f.write(md + "\n---\n\n")
    state["runs"].append({"run": run_no, "set": set_name, "result": str(Path(result_file).relative_to(ROOT)),
                          "markdown": str(per_run.relative_to(ROOT)), "started": started,
                          "ended": time.strftime("%Y-%m-%d %H:%M:%S"), "summary": summary})
    save_state(state)
    log(f"published run {run_no} ({set_name}) -> {per_run.name}: {summary}")


def run_set(set_name):
    """Run run_eval.py for one set. Returns the result file path or None."""
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    out_log = HERE / "current_run.log"
    with out_log.open("w", encoding="utf-8") as f:
        proc = subprocess.Popen([PY, "-B", "eval_rag/run_eval.py", set_name], cwd=str(ROOT), stdout=f,
                                stderr=subprocess.STDOUT, env=env,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        (HERE / "current_run.pid").write_text(str(proc.pid), encoding="utf-8")
        while proc.poll() is None:
            time.sleep(10)
    (HERE / "current_run.pid").unlink(missing_ok=True)
    text = out_log.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"-> (eval_rag[\\/]results[\\/]\S+\.json)", text)
    if proc.returncode != 0 or not m:
        log(f"{set_name} run ended with code {proc.returncode} and no result file; last lines: "
            + short(" | ".join(text.strip().splitlines()[-3:]), 400))
        return None
    return ROOT / m.group(1)


def adopt_new_results(state):
    """Publish answer files that another job wrote after the loop began, so the loop does not repeat that set."""
    since = state.setdefault("adopt_since", time.strftime("%Y%m%d-%H%M%S"))
    known = {Path(r["result"]).name for r in state["runs"]}
    for f in sorted((ROOT / "eval_rag" / "results").glob("*_*.json")):
        set_name, _, tag = f.stem.partition("_")
        if set_name not in SETS or f.name in known or tag < since:
            continue
        publish(f, set_name, state)
        log(f"adopted a {set_name} result written by another job: {f.name}")
        if SETS[state["next"] % len(SETS)] == set_name:
            state["next"] += 1
        save_state(state)


def single_instance():
    if PIDFILE.exists():
        try:
            pid = int(PIDFILE.read_text().strip())
            if psutil.pid_exists(pid) and "bench_loop" in " ".join(psutil.Process(pid).cmdline()):
                return False
        except Exception:  # noqa: BLE001
            pass
    PIDFILE.write_text(str(os.getpid()), encoding="utf-8")
    return True


def main():
    args = sys.argv[1:]
    state = load_state()
    if args and args[0] == "--seed":
        for f in args[1:]:
            set_name = Path(f).name.split("_")[0]
            if any(r["result"].endswith(Path(f).name) for r in state["runs"]):
                continue
            publish(Path(f), set_name, state)
        return
    if not single_instance():
        print("another bench_loop is already running")
        return
    log(f"runner started, pid {os.getpid()}")
    try:
        if args and args[0] == "--start-at":          # e.g. --start-at 04:00 : wait until then (today or tomorrow)
            hh, mm = (int(x) for x in args[1].split(":"))
            now = time.localtime()
            target = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, hh, mm, 0, 0, 0, -1))
            if target <= time.time():
                target += 24 * 3600
            log(f"waiting until {time.strftime('%Y-%m-%d %H:%M', time.localtime(target))} before the first run")
            while time.time() < target:
                if STOP.exists():
                    log("STOP file found while waiting: runner exits")
                    return
                time.sleep(min(30, max(1, target - time.time())))
        while True:
            if STOP.exists():
                log("STOP file found: runner exits")
                return
            adopt_new_results(state)
            others = other_benchmarks()
            if others:
                log(f"another benchmark is running (pid {others}); waiting {WAIT} s")
                time.sleep(WAIT)
                continue
            if not ollama_up():
                log(f"Ollama is not answering; waiting {WAIT} s")
                time.sleep(WAIT)
                continue
            set_name = SETS[state["next"] % len(SETS)]
            started = time.strftime("%Y-%m-%d %H:%M:%S")
            log(f"starting {set_name}")
            result = run_set(set_name)
            if STOP.exists():
                log("STOP file found after a run")
                if result:
                    publish(result, set_name, state, started)
                return
            if result:
                publish(result, set_name, state, started)
                state["next"] += 1
                save_state(state)
            else:
                time.sleep(WAIT)
    finally:
        try:
            if PIDFILE.exists() and PIDFILE.read_text().strip() == str(os.getpid()):
                PIDFILE.unlink()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    main()

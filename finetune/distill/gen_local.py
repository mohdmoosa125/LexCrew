"""Fill the missing training-example types with a LOCAL Ollama model (free, no outside API).

Reuses gen.py's data loading, prompts and code checks (verbatim quotes, valid citations,
no leaks). Output is kept apart from the earlier Claude-written files:
  data/local_kept.jsonl, local_rejected.jsonl, local_train.jsonl, local_test.jsonl

Usage:
  python gen_local.py --pilot      # 3 per type, to look at quality and speed
  python gen_local.py              # full run, resumes where it stopped (Ctrl+C is safe)
  python gen_local.py --build      # rebuild local_train/test from what is kept
"""
import argparse
import json
import random
import re
import time
import urllib.request
from collections import Counter

import gen

MODEL = "qwen2.5:14b"
URL = "http://127.0.0.1:11434/api/chat"
KEPT = gen.OUT / "local_kept.jsonl"
REJECTED = gen.OUT / "local_rejected.jsonl"
FIRST_IDX = 200_000  # different random samples from the earlier runs

# What is still missing from the 5,000 plan (grounded and not_in_sources are already full).
TARGETS = {"relevance": 508, "mapping": 484, "case": 745, "check": 489,
           "risk": 240, "understand": 117, "explain": 120}


def ask(system, user, schema, temperature, max_tokens):
    body = {"model": MODEL, "stream": False, "format": schema, "keep_alive": "5m",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"num_ctx": 8192, "temperature": temperature, "num_predict": max_tokens}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        out = json.loads(r.read())
    if out.get("done_reason") == "length":
        return None, "too long"
    try:
        return json.loads(out["message"]["content"]), None
    except json.JSONDecodeError:
        return None, "bad json"


QUOTE_RULE = ("\nInside the answer text, every quotation from a source MUST use double quotation marks, "
              "never single quotes.")


def fix_quotes(answer, prompt):
    """Turn 'single-quoted' passages into "double-quoted" ones, only when word-for-word in the sources."""
    src = gen.norm(prompt)

    def swap(m):
        found = gen.norm(m.group(1)).strip(" .,;:") in src
        return f'"{m.group(1)}"' if found else m.group(0)
    return re.sub(r"(?<![A-Za-z])'([^'\n]{12,}?)'(?![A-Za-z])", swap, answer)


def one(task, idx, D):
    prompt, schema, finish = gen.BUILDERS[task](random.Random(f"{task}-{idx}"), D)
    g, err = ask(gen.GEN_SYSTEM + QUOTE_RULE, prompt, schema, 0.6, 1500)
    if g is None:
        return [], f"gen: {err}"
    if isinstance(g.get("answer"), str):
        g["answer"] = fix_quotes(g["answer"], prompt)
    try:
        err, exs = finish(g)
    except (KeyError, TypeError, ValueError) as e:
        return [], f"shape: {e}"
    if err:
        return [], err
    for n, ex in enumerate(exs):
        view = "\n\n".join(f"### {m['role'].upper()}\n{m['content']}" for m in ex["messages"])
        j, jerr = ask(gen.JUDGE_SYSTEM, view, gen.JUDGE_SCHEMA, 0.0, 600)
        if j is None:
            return [], f"judge: {jerr}"
        if not (j["pass"] and j["score"] >= 4):
            return [], "judge: " + "; ".join(j["problems"])[:200]
        ex["judge"] = j
        ex["writer"] = MODEL
        ex["split"] = "test" if gen.is_test(ex["key"]) else "train"
        ex["id"] = f"{task}-{idx}" + (f"-{n}" if len(exs) > 1 else "")
    return exs, None


def read(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")] if path.exists() else []


def run(targets):
    D = gen.Data()
    kept = read(KEPT)
    have = Counter(e["task"] for e in kept)
    next_idx = Counter({t: FIRST_IDX for t in targets})
    for e in kept:
        next_idx[e["task"]] = max(next_idx[e["task"]], int(e["id"].split("-")[1]) + 1)
    for r in read(REJECTED):
        next_idx[r["task"]] = max(next_idx[r["task"]], r["idx"] + 1)
    rejected, new, t0, errors = 0, 0, time.time(), 0
    with KEPT.open("a", encoding="utf-8") as fk, REJECTED.open("a", encoding="utf-8") as fr:
        while True:
            open_tasks = [t for t in targets
                          if have[t] < targets[t] and next_idx[t] - FIRST_IDX < targets[t] * 4 + 10]
            if not open_tasks:
                break
            task = min(open_tasks, key=lambda t: have[t] / targets[t])  # keep types balanced
            idx = next_idx[task]
            next_idx[task] += 1
            try:
                exs, err = one(task, idx, D)
                errors = 0
            except OSError as e:  # Ollama busy or down
                errors += 1
                if errors >= 5:
                    raise SystemExit(f"Ollama not answering: {e}")
                time.sleep(30)
                continue
            if err:
                rejected += 1
                fr.write(json.dumps({"task": task, "idx": idx, "why": err}, ensure_ascii=False) + "\n")
                fr.flush()
            for ex in exs:
                fk.write(json.dumps(ex, ensure_ascii=False) + "\n")
                have[task] += 1
                new += 1
            fk.flush()
            per = (time.time() - t0) / max(new, 1)
            left = sum(max(0, targets[t] - have[t]) for t in targets)
            print(f"{task:10} {'ok ' if exs else 'rej'} | kept {sum(have.values())} rejected {rejected} | "
                  f"{per:.0f}s per kept | about {per * left / 3600:.1f} h left", flush=True)
    print("kept:", dict(have))


def build():
    kept = read(KEPT)
    random.Random(1).shuffle(kept)
    for split in ("train", "test"):
        rows = [e for e in kept if e["split"] == split]
        with (gen.OUT / f"local_{split}.jsonl").open("w", encoding="utf-8") as f:
            for e in rows:
                f.write(json.dumps({"task": e["task"], "messages": e["messages"]}, ensure_ascii=False) + "\n")
        print(split, len(rows), dict(Counter(e["task"] for e in rows)))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pilot", action="store_true")
    p.add_argument("--build", action="store_true")
    a = p.parse_args()
    if not a.build:
        run({t: 3 for t in TARGETS} if a.pilot else TARGETS)
    build()


if __name__ == "__main__":
    main()

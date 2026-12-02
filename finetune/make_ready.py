"""Package all generated examples into fine-tune-ready files (finetune/ready/).

Reads  data/distill_train|test.jsonl (Sonnet-written) and data/code_train|test.jsonl (code-made).
Writes ready/train_all.jsonl, train_code_only.jsonl, test_all.jsonl, test_code_only.jsonl, report.json
Checks every example: correct roles, non-empty text, no duplicates, no test/train overlap,
fits the training length limit (real Qwen tokenizer).

Usage (C:/RAG System/.venv python):  python make_ready.py
"""
import glob
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

from transformers import AutoTokenizer

HERE = Path(__file__).resolve().parent
DATA, OUT = HERE / "data", HERE / "ready"
MAX_TOKENS = 3072
snap = glob.glob(str(Path.home() / ".cache/huggingface/hub/models--Qwen--Qwen2.5-7B-Instruct/snapshots/*"))[0]
tok = AutoTokenizer.from_pretrained(snap)


def ntok(messages):
    text = tok.apply_chat_template(messages, tokenize=False)
    return len(tok(text)["input_ids"])


def load(name, origin):
    rows = []
    for line in (DATA / name).open(encoding="utf-8"):
        r = json.loads(line)
        rows.append({"task": r["task"], "origin": origin, "messages": r["messages"]})
    return rows


def valid(r):
    m = r["messages"]
    return ([x["role"] for x in m] == ["system", "user", "assistant"]
            and all(x["content"].strip() for x in m)
            and "\ufffd" not in m[2]["content"])


def key(r):
    return hashlib.md5(r["messages"][1]["content"].encode()).hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    rng = random.Random(42)
    report = {"dropped": Counter()}
    sets = {}
    for split in ("train", "test"):
        rows = load(f"distill_{split}.jsonl", "sonnet") + load(f"code_{split}.jsonl", "code")
        seen, kept = set(), []
        for r in rows:
            if not valid(r):
                report["dropped"]["invalid"] += 1
                continue
            k = key(r)
            if k in seen:
                report["dropped"]["duplicate"] += 1
                continue
            r["tokens"] = ntok(r["messages"])
            if r["tokens"] > MAX_TOKENS:
                report["dropped"]["too_long"] += 1
                continue
            seen.add(k)
            kept.append(r)
        rng.shuffle(kept)
        sets[split] = kept
    leak = {key(r) for r in sets["train"]} & {key(r) for r in sets["test"]}
    sets["train"] = [r for r in sets["train"] if key(r) not in leak]
    report["train_test_overlap_removed"] = len(leak)

    def write(name, rows):
        with (OUT / name).open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps({"task": r["task"], "messages": r["messages"]}, ensure_ascii=False) + "\n")

    write("train_all.jsonl", sets["train"])
    write("test_all.jsonl", sets["test"])
    write("train_code_only.jsonl", [r for r in sets["train"] if r["origin"] == "code"])
    write("test_code_only.jsonl", [r for r in sets["test"] if r["origin"] == "code"])
    for split, rows in sets.items():
        t = sorted(r["tokens"] for r in rows)
        report[split] = {"examples": len(rows), "by_task": dict(Counter(r["task"] for r in rows)),
                         "by_origin": dict(Counter(r["origin"] for r in rows)),
                         "tokens_mean": sum(t) // len(t), "tokens_p95": t[int(len(t) * .95)], "tokens_max": t[-1],
                         "total_tokens": sum(t)}
    report["dropped"] = dict(report["dropped"])
    (OUT / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

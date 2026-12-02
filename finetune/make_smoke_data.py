"""Build a tiny SMOKE-TEST dataset (pipe test only, not for real training).

Every answer is copied word-for-word from data_v2 provisions, so nothing is invented.
Three task shapes, matching what LexCrew agents need:
  - grounded answer with a [S#] citation
  - relevance yes/no
  - refusal when the asked section is not in the sources
Usage: python make_smoke_data.py [n_train] [n_eval]
"""
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT.parent / "library" / "acts" / "provisions" / "provisions.jsonl"
OUT = ROOT / "data"

SYSTEM = (
    "You are a careful Indian legal assistant. Answer only from the numbered sources "
    "given in the user's message and cite them like [S1]. If the sources do not answer "
    "the question, say so plainly. Never invent section numbers, cases or quotes."
)


def load_sections():
    rows = []
    with SRC.open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d.get("document_type") != "act" or d.get("kind") != "section":
                continue
            if not d.get("section_no") or not d.get("section_heading"):
                continue
            text = (d.get("text") or "").strip()
            if not 200 <= len(text) <= 1500:
                continue
            rows.append(d)
    return rows


def body(d):
    """Section text without its leading '42. Heading.—' label."""
    text = d["text"].strip()
    head = d["section_heading"].strip()
    i = text.find(head)
    if 0 <= i < 20:
        text = text[i + len(head):].lstrip(" .:-—–")
    return text


def first_sentences(text, limit=350):
    parts = re.split(r"(?<=[.;:])\s+(?=[A-Z(\[])", text.replace("\n", " "))
    out = ""
    for p in parts:
        if len(out) + len(p) > limit and out:
            break
        out = (out + " " + p).strip()
    return out


def label(d):
    act = re.sub(r"^the\s+", "", d["act_title"].strip(), flags=re.I)
    return f"Section {d['section_no']} of the {act}"


def sources_block(items):
    return "\n\n".join(
        f"[S{i}] {d['act_title']}, Section {d['section_no']} ({d['section_heading']}):\n{d['text'].strip()}"
        for i, d in enumerate(items, 1)
    )


def msg(user, answer, task):
    return {"task": task, "messages": [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user},
        {"role": "assistant", "content": answer},
    ]}


def grounded(rng, rows):
    target, *others = rng.sample(rows, 3)
    items = [target] + others
    rng.shuffle(items)
    n = items.index(target) + 1
    q = f"What does {label(target)} say about {target['section_heading'].rstrip('.').lower()}?"
    a = (f"{label(target)} ({target['section_heading'].rstrip('.')}) provides: "
         f"\"{first_sentences(body(target))}\" [S{n}]")
    return msg(f"Sources:\n{sources_block(items)}\n\nQuestion: {q}", a, "grounded")


def relevance(rng, rows):
    target, other = rng.sample(rows, 2)
    q = f"What does {label(target)} say?"
    if rng.random() < 0.5:
        piece, ans = target, f"Relevant. [S1] is {label(target)}, the provision asked about."
    else:
        piece = other
        ans = f"Not relevant. [S1] is {label(other)}, not {label(target)}."
    user = (f"Sources:\n{sources_block([piece])}\n\nQuestion: {q}\n\n"
            "Task: is [S1] relevant to the question? Reply 'Relevant' or 'Not relevant' with one reason.")
    return msg(user, ans, "relevance")


def refusal(rng, rows):
    target, *items = rng.sample(rows, 3)
    q = f"What does {label(target)} say?"
    a = (f"The sources given do not contain {label(target)}, so I can't answer from them. "
         f"They contain only {label(items[0])} [S1] and {label(items[1])} [S2].")
    return msg(f"Sources:\n{sources_block(items)}\n\nQuestion: {q}", a, "refusal")


def main():
    n_train = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    n_eval = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    rng = random.Random(42)
    rows = load_sections()
    makers = [grounded, grounded, relevance, refusal]  # 50% grounded, 25% / 25%
    data = [makers[i % len(makers)](rng, rows) for i in range(n_train + n_eval)]
    rng.shuffle(data)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, part in (("smoke_train.jsonl", data[:n_train]), ("smoke_eval.jsonl", data[n_train:])):
        with (OUT / name).open("w", encoding="utf-8") as f:
            for r in part:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"usable sections: {len(rows)}; wrote {n_train} train + {n_eval} eval to {OUT}")


if __name__ == "__main__":
    main()

"""Controlled writer comparison (step 9, priority 4): the SAME verified points, two writers.

    python -B eval_rag/results_ab/writer_packets.py <capture.jsonl> <out_dir>

For every captured question writes <out_dir>/writer_packet.md: the question and exactly the checked points Scribe
received (summary, quote, source; nothing else), with Scribe's rules. A stronger writer answers each in the same
format; its answers are then graded blind against the local Scribe's answers (blind_pairs.py). Also writes
<out_dir>/local_answers.json (the local Scribe's answer text per id) for the pairing.
"""
import json
import sys
from pathlib import Path

RULES = """Write the answer ONLY from the CHECKED POINTS below. Do not add any legal rule, number, Act, section or case
that is not in them. Use plain English for an ordinary person in India. Keep every condition, exception, number and
time limit; keep "may" as may. Leave out a point that does not help answer the question. Do not name Acts, sections,
cases or "the source" in the text (citations are shown separately). Format, exactly:
SHORT ANSWER
<1-2 sentences that answer the question directly>

DETAILS
1. <title>: <1-3 sentences>
... (at most 6)"""


def main(capture, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = {}
    for line in Path(capture).read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            rows[r["id"]] = r                       # the last capture of an id wins
    parts, local = [f"# Writer packet ({len(rows)} questions)\n\n{RULES}\n"], {}
    for qid, r in rows.items():
        points = r["checked"]["points"]
        if not points:
            continue
        listing = "\n".join(f"- [{i}] {p['summary'] or ''} QUOTE: \"{p['quote'][:700]}\" (source: {p['source']})"
                            for i, p in enumerate(points, 1))
        parts.append(f"## {qid}\nQUESTION: {r['understood'] or r['q']}\nCHECKED POINTS:\n{listing}\n")
        w = r["written"]
        local[qid] = "SHORT ANSWER\n" + w.get("short", "") + "\n\nDETAILS\n" + "\n".join(
            f"{i}. {p['title'] + ': ' if p.get('title') else ''}{p['text']}" for i, p in enumerate(w.get("points") or [], 1))
    (out / "writer_packet.md").write_text("\n".join(parts), encoding="utf-8")
    (out / "local_answers.json").write_text(json.dumps(local, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(local)} questions -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])

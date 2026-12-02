"""Law-report judgments (S.C.R. volumes) open with the PUBLISHER's summary ("headnote"):
case name, judges in brackets, a digest of the law, "Held: ...", counsel's names. Only after
a line such as "The Judgment of the Court was delivered by" or "ARIJIT PASAYAT, J." does the
COURT speak. Those headnote pieces are marked court_text = False and kind "headnote", so the
app never quotes the publisher as if it were the Supreme Court.

    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/headnotes.py check     count only, change nothing
    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/headnotes.py fix       mark them in index/judgments.db

When no boundary is found in the first half of a judgment, nothing is changed (counted as "not found").
"""
import json
import re
import sqlite3
import sys
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "library" / "judgments" / "judgments.db"

LAW_REPORT = re.compile(                    # "[1987] 1 S.C.R. 1010" or the judges in brackets "[B.C. RAY AND X, JJ.]"
    r"S\.\s?C\.\s?R\.|SUPREME\s+COURT\s+R\w*PORTS"
    r"|\[[^\[\]()]{3,250}?(,|\bAND\b)[^\[\]()]{0,80}?J\s?J?\s?\.?\s?['’`]?\s?[\])}]")      # OCR may turn ] into )
COURT_BEGINS = re.compile(
    r"(The\s+)?(Judgments?|Order)\s+of\s+the\s+Court\s+(was|were)\s+delivered\s+by"
    r"|The\s+following\s+(Judgments?|Orders?)\s+(of\s+the\s+Court\s+)?(was|were)\s+delivered"
    r"|delivered\s+the\s+following\s+(Judgment|Order)"
    r"|\bJ\s?U\s?D\s?G\s?M\s?E\s?N\s?T\s*[:.]?\s+(?=[A-Z])"
    r"|(?<![A-Za-z])(DR\.\s+)?[A-Z][A-Z.' ]{3,45}?,\s*(C\.\s?)?J\.\s*(?!J?\]?\s*\d{2,4}\b)(?=\d{1,3}\s?\.|[A-Z(\"“])"
    r"|(?<![A-Za-z])[A-Z][A-Z.' ]{2,40}?\s(C\.\s?)?J\s?\.\s?[-—–~:]+\s*(?=[A-Z])")      # 1950s: "KANIA C.J.-This"
# The court's text follows the list of counsel or the jurisdiction line. A boundary without one of
# these just before it is probably a second opinion or a page header, so it is NOT used.
HEADNOTE_TAIL = re.compile(
    r"for\s+the\s+(appellant|respondent|petitioner|state|union|complainant|accused|intervener|applicant|"
    r"caveator|plaintiff|defendant|assessee|revenue|claimant|contemnor|parties)|JURISDICTION|"
    r"Advocates?\s+(for|on\s+record)|Case\s+Law\s+Reference|In\s+[Pp]erson|amicus", re.IGNORECASE)
TAIL_WINDOW = 700


def boundary(chunks, pages):
    """(index of the chunk where the court begins, character offset in its text) or None."""
    if not chunks or not LAW_REPORT.search(chunks[0]["text"][:2000]):
        return None
    last_page = max(3, pages // 2)
    previous = ""
    for i, chunk in enumerate(chunks):
        if chunk["page_start"] > last_page:
            return None
        for m in COURT_BEGINS.finditer(chunk["text"]):
            strong = re.search(r"delivered|J\s?U\s?D\s?G\s?M\s?E\s?N\s?T", m.group(0))
            if not strong and i > 0.45 * len(chunks):          # a judge's name alone, late on: a 2nd opinion
                continue
            window = TAIL_WINDOW if strong else 300
            before = (previous + " " + chunk["text"][:m.start()])[-window:]
            if HEADNOTE_TAIL.search(before):
                return i, m.start()
        previous = chunk["text"][-TAIL_WINDOW:]
    return None


def mark(chunks, pages):
    """Mark the headnote pieces of one judgment. Returns the ids of the pieces it changed."""
    found = boundary(chunks, pages)
    if found is None:
        return None
    at, offset = found
    changed = []
    for chunk in chunks[:at]:
        chunk.update(court_text=False, headnote=True, segments=[{"kind": "headnote", "text": chunk["text"]}])
        changed.append(chunk)
    if offset > 40:                         # the court begins part-way through this piece
        chunk, position, segments = chunks[at], 0, []
        for s in chunk["segments"]:
            start, end = position, position + len(s["text"])
            if end <= offset:
                segments.append({"kind": "headnote", "text": s["text"]})
            elif start < offset:
                cut = offset - start
                if s["text"][:cut].strip():
                    segments.append({"kind": "headnote", "text": s["text"][:cut].strip()})
                segments.append({"kind": s["kind"], "text": s["text"][cut:].strip()})
            else:
                segments.append(s)
            position = end + 1              # the text is the segments joined with one space
        chunk.update(segments=segments, headnote="part")
        changed.append(chunk)
    return changed


def run(apply):
    db = sqlite3.connect(DB)
    pages = {cid: json.loads(d).get("pages") or 0 for cid, d in db.execute("SELECT case_id, data FROM cases")}
    stats = {"judgments": 0, "law_report": 0, "marked": 0, "not_found": 0, "pieces_marked": 0}
    updates, examples = [], []

    def finish(case_id, rows):
        if case_id is None:
            return
        stats["judgments"] += 1
        chunks = [json.loads(d) for _, d in rows]
        if not LAW_REPORT.search(chunks[0]["text"][:2000]):
            return
        stats["law_report"] += 1
        if any(c.get("headnote") for c in chunks):     # already marked by an earlier run
            stats["marked"] += 1
            return
        changed = mark(chunks, pages.get(case_id, 0))
        if changed is None:
            stats["not_found"] += 1
            return
        stats["marked"] += 1
        ids = {id(c) for c in changed}
        for (row_id, _), chunk in zip(rows, chunks, strict=True):
            if id(chunk) in ids:
                updates.append((json.dumps(chunk, ensure_ascii=False), int(chunk["court_text"]), row_id))
                stats["pieces_marked"] += 1
        if len(examples) < 4:
            last = changed[-1]
            court = " ".join(s["text"] for s in last["segments"] if s["kind"] != "headnote")
            examples.append(f"{case_id}: {len(changed)} piece(s) marked; court begins: {court[:110]!r}")

    current, rows = None, []
    for row_id, case_id, data in db.execute("SELECT id, case_id, data FROM chunks ORDER BY id"):
        if case_id != current:
            finish(current, rows)
            current, rows = case_id, []
        rows.append((row_id, data))
    finish(current, rows)

    print(f"{stats['judgments']} judgments; {stats['law_report']} open with a law-report headnote; "
          f"boundary found in {stats['marked']}, not found in {stats['not_found']}; "
          f"{stats['pieces_marked']} pieces {'marked' if apply else 'would be marked'}")
    for e in examples:
        print("  e.g.", e)
    if apply and updates:
        db.executemany("UPDATE chunks SET data = ?, court_text = ? WHERE id = ?", updates)
        db.commit()
        print("saved")
    db.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what not in ("check", "fix"):
        raise SystemExit(__doc__)
    run(apply=what == "fix")

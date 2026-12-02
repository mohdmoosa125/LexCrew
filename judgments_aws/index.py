"""Step 3 for the AWS judgments: make the processed paragraphs searchable.

Same cutting, same models and same meaning + keyword search as step3_judgment_search.py,
but stored on disk so a few million pieces fit on a 24 GB computer:
  index/judgments.db   SQLite: case details, every piece, and a full-text keyword index (FTS5)
  index/vectors.f16    one 768-number meaning vector per piece, row n = piece id n

Safe to stop and start again: finished bundles are not redone.

    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/index.py build
    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/index.py report
    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/index.py check-lock [seconds]

build takes the library's single-writer lock (library_lock.py, index/library.lock) and refuses to start while
LexSentinel or another build holds it. report only reads and takes no lock. check-lock takes the lock, prints
"lock acquired", keeps it for the given seconds (default 0) and lets go, without touching the index.
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[1]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True
os.environ.setdefault("HF_HUB_OFFLINE", "1")


import step3_judgment_search as step3                                       # noqa: E402

sys.path.insert(0, str(HERE))
import headnotes                                                            # noqa: E402
import library_lock                                                         # noqa: E402

PARTS = HERE.parent / "library" / "judgments_processed" / "parts"
INDEX = HERE.parent / "library" / "judgments"
DB = INDEX / "judgments.db"
VECTORS = INDEX / "vectors.f16"
DIM = 768
CASE_FIELDS = ("title", "citation", "neutral_citation", "report_citation", "case_number", "date", "judges",
               "court", "court_level", "source_file", "archive", "archive_member", "cnr", "year")


def connect():
    INDEX.mkdir(exist_ok=True)
    db = sqlite3.connect(DB)
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS cases  (case_id TEXT PRIMARY KEY, court_level TEXT, year INT, data TEXT);
        CREATE TABLE IF NOT EXISTS chunks (id INTEGER PRIMARY KEY, case_id TEXT, court_text INT, data TEXT);
        CREATE TABLE IF NOT EXISTS bundles (name TEXT PRIMARY KEY, chunks INT, finished TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(body, content='', tokenize='porter unicode61 remove_diacritics 2');
    """)
    return db


def unreliable(case):
    return (any(w.startswith(("part ", "no numbered", "paragraphs after")) for w in case.get("warnings", []))
            or (case["pages"] >= 8 and case["numbered_paragraphs"] < case["pages"] * 0.5))


def chunks_of_bundle(name, count):
    cases = {}
    with open(PARTS / f"{name}.cases.jsonl", encoding="utf-8") as lines:
        for line in lines:
            c = json.loads(line)
            cases[c["case_id"]] = c
    with open(PARTS / f"{name}.paras.jsonl", encoding="utf-8") as lines:
        for line in lines:
            record = json.loads(line)
            if len(record["text"].split()) < step3.MIN_WORDS:
                continue
            case = cases[record["case_id"]]
            by_page = record.get("split_by") == "page"
            parts = list(step3.pieces_of(record, count))
            for number, segments in enumerate(parts, 1):
                text = " ".join(s["text"] for s in segments)
                total = max(len(text.split()), 1)
                yield case, {
                    "case_id": case["case_id"], **{k: case.get(k) for k in CASE_FIELDS},
                    "paragraph": record["paragraph"], "part": record["part"], "section": record["section"],
                    "page_start": record["page_start"], "page_end": record["page_end"],
                    "piece": number, "pieces": len(parts), "text": text, "segments": segments,
                    "quoted_share": round(sum(len(s["text"].split()) for s in segments if s["kind"] == "quote") / total, 2),
                    "court_text": record["court_text"],
                    "paragraph_reliable": not by_page and not unreliable(case),
                    "split_by": "page" if by_page else "paragraph",
                    "footnotes": record["footnotes"],
                }
    return cases


def heading_of(chunk):
    return " | ".join(x for x in (chunk["title"], chunk["citation"], chunk["section"]) if x)[:220]


def build():
    model = step3.load_embedder()
    count = lambda text: len(model.tokenizer(text, add_special_tokens=False, verbose=False)["input_ids"])
    db = connect()
    rows = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    with open(VECTORS, "ab") as v:                        # drop vectors of a bundle that did not finish
        v.truncate(rows * DIM * 2)
    finished = {r[0] for r in db.execute("SELECT name FROM bundles")}
    todo = sorted(p.name[:-len(".done.json")] for p in PARTS.glob("*.done.json"))
    todo = [n for n in todo if n not in finished]
    print(f"{len(todo)} processed bundles to index ({len(finished)} already done, {rows} pieces so far)", flush=True)
    started = time.time()
    for number, name in enumerate(todo, 1):
        pending, seen_cases, skip = [], set(), set()
        for case, chunk in chunks_of_bundle(name, count):
            if case["case_id"] in skip:
                continue
            if case["case_id"] not in seen_cases:
                if db.execute("SELECT 1 FROM cases WHERE case_id=?", (case["case_id"],)).fetchone():
                    skip.add(case["case_id"])               # already indexed from another bundle
                    continue
                seen_cases.add(case["case_id"])
                db.execute("INSERT OR REPLACE INTO cases VALUES (?,?,?,?)",
                           (case["case_id"], case["court_level"], case["year"], json.dumps(case, ensure_ascii=False)))
            pending.append(chunk)
        if pending:
            by_case, pages = {}, {}
            for c in pending:
                by_case.setdefault(c["case_id"], []).append(c)
            for case_id, mine in by_case.items():                 # publisher's headnote is not the court
                pages[case_id] = json.loads(db.execute("SELECT data FROM cases WHERE case_id=?",
                                                       (case_id,)).fetchone()[0]).get("pages") or 0
                headnotes.mark(mine, pages[case_id])
            passages = [f"passage: {heading_of(c)}\n{c['text']}" for c in pending]
            vectors = model.encode(passages, batch_size=64, normalize_embeddings=True, convert_to_numpy=True,
                                   show_progress_bar=False).astype("float16")
            ids = range(rows, rows + len(pending))
            db.executemany("INSERT INTO chunks VALUES (?,?,?,?)",
                           [(i, c["case_id"], int(c["court_text"]), json.dumps(c, ensure_ascii=False))
                            for i, c in zip(ids, pending)])
            db.executemany("INSERT INTO words(rowid, body) VALUES (?,?)",
                           [(i, f"{heading_of(c)} {c['text']} {' '.join(c['footnotes'].values())}")
                            for i, c in zip(ids, pending)])
            with open(VECTORS, "ab") as v:
                v.write(vectors.tobytes())
            rows += len(pending)
        db.execute("INSERT INTO bundles VALUES (?,?,?)", (name, len(pending), time.strftime("%Y-%m-%d %H:%M")))
        db.commit()
        print(f"  {number}/{len(todo)} | {rows} pieces | {(time.time() - started) / 60:.0f} min | {name}", flush=True)
    db.execute("INSERT INTO words(words) VALUES ('optimize')")
    db.commit()
    report()


def report():
    db = connect()
    for level, cases, years in db.execute("SELECT court_level, COUNT(*), MIN(year)||'-'||MAX(year) FROM cases GROUP BY 1"):
        print(f"{level}: {cases} judgments ({years})")
    pieces = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    size = VECTORS.stat().st_size if VECTORS.exists() else 0
    print(f"{pieces} searchable pieces; vectors {size / 1e9:.2f} GB; database {DB.stat().st_size / 1e9:.2f} GB")
    assert size == pieces * DIM * 2, "vectors and pieces are out of step: run build again"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what in ("build", "check-lock"):
        try:
            lock = library_lock.LibraryLock(what=f"judgments_aws/index.py {what}").acquire()
        except library_lock.LibraryBusy as busy:
            raise SystemExit(f"Not now: {busy}. Nothing was changed.")
        try:
            if what == "build":
                build()
            else:
                print("lock acquired", flush=True)
                time.sleep(float(sys.argv[2]) if len(sys.argv) > 2 else 0)
        finally:
            lock.release()
    elif what == "report":
        report()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()

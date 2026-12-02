"""Step 2 for the AWS judgments: read every PDF inside the downloaded .tar bundles and split it
into numbered paragraphs with the SAME reader as step2_judgments.py. Case details (title,
judges, date, citation, CNR) come from the parquet files, not from guessing at the PDF.

No AI model is used. Writes only into judgments_aws/processed/. Safe to stop and start again:
a bundle that was finished is not read twice.

    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/process.py sc     Supreme Court
    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/process.py hc     High Courts
    "C:/RAG System/.venv/Scripts/python.exe" judgments_aws/process.py report totals so far

Skipped and why (written to processed/skipped.jsonl so nothing disappears silently):
  - no readable text: a scanned picture with no text layer (would need OCR)
  - High Court short order: under HC_MIN_WORDS words of text, e.g. "adjourned", "list after two weeks"
"""
import json
import os
import re
import sys
import tarfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                       # step2_judgments.py sits beside this file
sys.dont_write_bytecode = True

RAW = HERE.parent / "library" / "judgments_raw"
OUT = HERE.parent / "library" / "judgments_processed"
PARTS = OUT / "parts"
TMP = HERE / "tmp"
HC_MIN_WORDS = 500          # below this a High Court document is treated as a short order
MIN_WORDS = 50              # below this the PDF has no usable text layer
WORKERS = min(12, os.cpu_count() or 2)

COURT_NAMES = None           # filled from fetch.py on first use


def court_name(code):
    global COURT_NAMES
    if COURT_NAMES is None:
        sys.path.insert(0, str(HERE))
        from fetch import COURTS
        COURT_NAMES = COURTS
    return COURT_NAMES.get(code, code)


# ------------------------------------------------------------------ case details from parquet

def clean(value):
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


def as_date(value):
    """'25-09-2024', Timestamp(2024-07-31) -> '2024-09-25' / '2024-07-31'."""
    text = clean(value)
    if not text:
        return None
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", text)
    if m:
        return m[0]
    m = re.match(r"(\d\d)[-/](\d\d)[-/](\d{4})", text)
    return f"{m[3]}-{m[2]}-{m[1]}" if m else text


def judges_of(value):
    text = clean(value)
    if not text:
        return []
    names = re.split(r"\s*(?:,|;|\band\b|&|\n)\s*", text)
    tidy = []
    for name in names:
        name = name.strip(" .")
        while HONORIFIC.match(name):
            name = HONORIFIC.sub("", name, count=1).strip(" .")
        if len(name) > 2 and name.upper() not in (t.upper() for t in tidy):
            tidy.append(name)
    return tidy


HONORIFIC = re.compile(r"^(HON'?BLE|HONOURABLE|THE|CHIEF|ACTING|MR\.?|MRS\.?|MS\.?|DR\.?|SHRI|SMT\.?|KUMARI|JUSTICE)\s+",
                       re.IGNORECASE)


def sc_details(meta_file):
    import pyarrow.parquet as pq
    columns = ["title", "petitioner", "respondent", "judge", "author_judge", "citation", "case_id",
               "cnr", "decision_date", "disposal_nature", "path", "year"]
    table = pq.read_table(meta_file, columns=[c for c in columns if c in pq.read_schema(meta_file).names])
    found = {}
    for row in table.to_pylist():
        if row.get("path"):
            found[row["path"]] = row
    return found


def hc_details(meta_file):
    import pyarrow.parquet as pq
    if not meta_file.exists():
        return {}
    wanted = ["title", "judge", "pdf_link", "cnr", "date_of_registration", "decision_date", "disposal_nature", "court"]
    names = pq.read_schema(meta_file).names
    table = pq.read_table(meta_file, columns=[c for c in wanted if c in names])
    return {Path(row["pdf_link"]).name: row for row in table.to_pylist() if row.get("pdf_link")}


def describe_sc(stem, row, year):
    row = row or {}
    neutral = clean(row.get("case_id"))
    if neutral and not re.search(r"INSC", neutral):
        neutral = None
    petitioner, respondent = clean(row.get("petitioner")), clean(row.get("respondent"))
    title = clean(row.get("title"))
    if title:
        title = re.sub(r"\s+versus\s+", " v. ", title, flags=re.IGNORECASE)
    elif petitioner and respondent:
        title = f"{petitioner} v. {respondent}"
    return {
        "neutral_citation": neutral,
        "report_citation": clean(row.get("citation")),
        "case_number": None,
        "title": title,
        "date": as_date(row.get("decision_date")),
        "judges": judges_of(row.get("judge")),
        "author_judge": clean(row.get("author_judge")),
        "court": "Supreme Court of India",
        "court_level": "Supreme Court",
        "cnr": clean(row.get("cnr")),
        "disposal": clean(row.get("disposal_nature")),
        "year": int(year),
        "details_found": bool(row),
    }


def describe_hc(stem, row, year, court_code):
    row = row or {}
    raw_title = clean(row.get("title")) or ""
    m = re.match(r"^(.*?)\s+of\s+(.*)$", raw_title)        # "MAC.APP./263/2023 of A Vs B"
    case_number, title = (m[1], m[2]) if m else (None, raw_title or None)
    if title:
        title = re.sub(r"\s+(Vs\.?|V/s\.?|versus)\s+", " v. ", title, flags=re.IGNORECASE)
    court = clean(row.get("court")) or f"High Court of {court_name(court_code)}"
    return {
        "neutral_citation": None,
        "report_citation": None,
        "case_number": case_number,
        "title": title,
        "date": as_date(row.get("decision_date")) or (re.search(r"\d{4}-\d\d-\d\d", stem) or [None])[0],
        "judges": judges_of(row.get("judge")),
        "author_judge": None,
        "court": court,
        "court_level": "High Court",
        "cnr": clean(row.get("cnr")) or stem.split("_")[0],
        "disposal": clean(row.get("disposal_nature")),
        "year": int(year),
        "details_found": bool(row),
    }


def citation_of(case):
    """What the app shows next to the title."""
    if case["neutral_citation"]:
        return case["neutral_citation"]
    if case["report_citation"]:
        return case["report_citation"]
    if case["court_level"] == "High Court":
        return f"{case['court']}, {case['case_number'] or 'CNR ' + case['cnr']}"
    return f"Supreme Court of India, CNR {case['cnr']}" if case["cnr"] else None


# ------------------------------------------------------------------ one bundle

def page_records(pymupdf, path, records):
    """Older judgments have no paragraph numbers, so the reader returns one huge block.
    Split those by printed page instead, so a search hit can say which page it is on."""
    template = {k: v for k, v in records[0].items() if k not in ("text", "segments", "page_start", "page_end")}
    pages = []
    with pymupdf.open(path) as doc:
        for number, page in enumerate(doc, 1):
            area = pymupdf.Rect(0, 0, page.rect.width, page.rect.height - 72)      # leave out the footer
            text = " ".join(page.get_text("text", clip=area).split())
            text = re.sub(r"([a-z])- ([a-z])", r"\1\2", text)          # "ques- tions" -> "questions"
            if text:
                pages.append({**template, "paragraph": None, "page_start": number, "page_end": number,
                              "text": text, "segments": [{"kind": "court", "text": text}], "footnotes": {},
                              "split_by": "page"})
    return pages or records


def bundle_id(tar):
    return re.sub(r"[^A-Za-z0-9]+", "_", str(tar.relative_to(RAW)))


def read_bundle(task):
    """Runs in a worker process. Reads one .tar bundle; returns totals."""
    import pymupdf
    import step2_judgments as reader
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.TOOLS.mupdf_display_warnings(False)

    kind, tar, year = task["kind"], Path(task["tar"]).resolve(), task["year"]
    part, parts = task.get("slice", (0, 1))           # several workers can share one big bundle
    name = bundle_id(tar) + (f".s{part}of{parts}" if parts > 1 else "")
    details = sc_details(task["meta"]) if kind == "sc" else hc_details(Path(task["meta"]))
    TMP.mkdir(exist_ok=True)
    scratch = TMP / f"{os.getpid()}.pdf"
    stats = {"bundle": str(tar.relative_to(HERE)), "slice": f"{part + 1}/{parts}", "pdfs": 0, "kept": 0, "skipped": 0, "failed": 0,
             "no_details": 0, "paragraphs": 0, "repeats": 0, "truncated": False}
    seen = set()
    files = {x: open(PARTS / f"{name}.{x}.jsonl.tmp", "w", encoding="utf-8") for x in ("cases", "paras", "skipped")}
    try:
        with tarfile.open(tar, "r|") as bundle:
            while True:
                try:
                    member = bundle.next()
                    if member is None:
                        break
                    if not member.isfile() or not member.name.lower().endswith(".pdf"):
                        continue
                    pdf = Path(member.name).name
                    if pdf in seen:                         # the same PDF added to the bundle twice
                        stats["repeats"] += 1
                        continue
                    seen.add(pdf)
                    if (len(seen) - 1) % parts != part:     # another worker's share
                        continue
                    data = bundle.extractfile(member).read()
                    if len(data) != member.size:
                        raise tarfile.ReadError("short read")
                except (tarfile.ReadError, EOFError, OSError):
                    stats["truncated"] = True              # a part-downloaded bundle ends mid-file
                    break
                stats["pdfs"] += 1
                stem = pdf[:-4]
                scratch.write_bytes(data)
                case, records = reader.safe_process(str(scratch))
                if records and not any(r["paragraph"] is not None for r in records):
                    records = page_records(pymupdf, scratch, records)
                if kind == "sc":
                    row = details.get(re.sub(r"_(EN|ENG)$", "", stem, flags=re.IGNORECASE))
                    info = describe_sc(stem, row, year)
                else:
                    row = details.get(pdf)
                    info = describe_hc(stem, row, year, task["court"])
                stats["no_details"] += not row
                place = {"source_file": pdf, "archive": str(tar.relative_to(HERE)).replace("\\", "/"),
                         "archive_member": member.name}
                words = sum(len(r["text"].split()) for r in records)
                failed = any(str(w).startswith("FAILED") for w in case.get("warnings", []))
                why = None
                if failed:
                    why, stats["failed"] = "could not be read: " + case["warnings"][0], stats["failed"] + 1
                elif words < MIN_WORDS:
                    why = "no readable text (scanned picture; needs OCR)"
                elif kind == "hc" and words < HC_MIN_WORDS:
                    why = f"High Court short order ({words} words)"
                if why:
                    stats["skipped"] += 1
                    files["skipped"].write(json.dumps({**place, "title": info["title"], "court": info["court"],
                                                       "date": info["date"], "words": words, "why": why},
                                                      ensure_ascii=False) + "\n")
                    continue
                case_id = f"{kind}:{stem}"
                case.update(info, **place, case_id=case_id, citation=citation_of(info), words=words)
                files["cases"].write(json.dumps(case, ensure_ascii=False) + "\n")
                for r in records:
                    r["case_id"] = case_id
                    files["paras"].write(json.dumps(r, ensure_ascii=False) + "\n")
                stats["kept"] += 1
                stats["paragraphs"] += len(records)
    finally:
        for f in files.values():
            f.close()
        scratch.unlink(missing_ok=True)
    for x in ("cases", "paras", "skipped"):
        os.replace(PARTS / f"{name}.{x}.jsonl.tmp", PARTS / f"{name}.{x}.jsonl")
    (PARTS / f"{name}.done.json").write_text(json.dumps(stats), encoding="utf-8")   # written last
    return stats


# ------------------------------------------------------------------ which bundles

def tasks(kind):
    manifest = RAW / f"manifest_{kind}-pdf.json"
    if not manifest.exists():
        raise SystemExit(f"{manifest.name} not found: the {kind.upper()} download has not finished yet "
                         f"(python judgments_aws/fetch.py {kind}-pdf)")
    found = []
    for item in json.loads(manifest.read_text(encoding="utf-8")):
        tar = RAW / Path(item["file"]).relative_to("raw")     # manifests say raw/...
        parts = dict(p.split("=", 1) for p in tar.relative_to(RAW).parts if "=" in p)
        year = parts["year"]
        if kind == "sc":
            meta = RAW / "sc" / "meta" / f"year={year}.parquet"
            found.append({"kind": "sc", "tar": str(tar), "year": year, "meta": str(meta), "size": item["bytes"]})
        else:
            meta = RAW / "hc" / "meta" / f"year={year}" / f"court={parts['court']}" / f"bench={parts['bench']}" / "metadata.parquet"
            found.append({"kind": "hc", "tar": str(tar), "year": year, "meta": str(meta), "court": parts["court"],
                          "size": item["bytes"]})
    return found


def run(kind):
    PARTS.mkdir(parents=True, exist_ok=True)
    todo = [t for t in tasks(kind) if not (PARTS / f"{bundle_id(Path(t['tar']))}.done.json").exists()]
    todo.sort(key=lambda t: -t["size"])                   # big bundles first keeps all workers busy
    print(f"{kind}: {len(todo)} bundles to read with {WORKERS} workers", flush=True)
    started, totals = time.time(), {"pdfs": 0, "kept": 0, "skipped": 0, "failed": 0}
    with ProcessPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(read_bundle, t): t for t in todo}
        for number, future in enumerate(as_completed(futures), 1):
            try:
                s = future.result()
            except Exception as error:                  # report, carry on; a rerun retries it
                print(f"  BUNDLE FAILED {futures[future]['tar']}: {error!r}", flush=True)
                continue
            for k in totals:
                totals[k] += s[k]
            minutes = (time.time() - started) / 60
            print(f"  {number}/{len(todo)} bundles | {totals['pdfs']} PDFs, kept {totals['kept']}, "
                  f"skipped {totals['skipped']}, failed {totals['failed']} | {minutes:.0f} min | {s['bundle']}",
                  flush=True)
    report()


def report():
    import collections
    done = [json.loads(p.read_text(encoding="utf-8")) for p in PARTS.glob("*.done.json")]
    why = collections.Counter()
    for p in PARTS.glob("*.skipped.jsonl"):
        with open(p, encoding="utf-8") as lines:
            for line in lines:
                reason = json.loads(line)["why"]
                why[re.sub(r" \(\d+ words\)", "", reason)[:60]] += 1
    for kind in ("sc", "hc"):
        mine = [d for d in done if d["bundle"].replace("\\", "/").startswith(f"raw/{kind}/")]
        if not mine:
            continue
        add = lambda k: sum(d[k] for d in mine)
        print(f"{kind.upper()}: {len(mine)} bundles, {add('pdfs')} PDFs -> kept {add('kept')}, skipped {add('skipped')} "
              f"(failed {add('failed')}), {add('paragraphs')} paragraphs, {add('no_details')} without case details")
    for reason, n in why.most_common(8):
        print(f"   skipped: {n:7}  {reason}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what in ("sc", "hc"):
        run(what)
    elif what == "report":
        report()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()

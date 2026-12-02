"""Add 4 library documents that the big chunk store data/build_full lacks (prepared 2026-12-02).

    python -I -B eval_rag/fill_build_full.py            # dry run (default): writes the staging folder only
    python -I -B eval_rag/fill_build_full.py --apply    # backs up the target, then APPENDS the staged records

The 4 documents (library source_file names):
    The_Indian_Penal_Code,_1860_EN.pdf            (Central Act)
    The_Code_of_Criminal_Procedure,_1973_EN.pdf   (Central Act; build_full holds only State copies/amendments)
    The_Indian_Port_Act_1908_EN.pdf               (Central Act; build_full holds only an Andaman & Nicobar copy)
    No._S.O._31C.A._5372S._1886_EN.pdf            (a HARYANA Wild Life notification of 7 May 1986, not Central)

Source: library/acts/documents/documents.jsonl + chunks/39bd57c1a15c/chunks.jsonl (joined on source_file).
Target: data/build_full/documents/documents.jsonl + chunks/215006d42b58/chunks.jsonl (schema 2.1.0).

Conversion to the target layout:
- Null fields are left out (the target writes only fields that have a value); page_start / page_end are dropped
  (no target chunk has them; the relaxed loader in ab_store_big.py allows that).
- Every document gets one "card" chunk (the target's per-document Overview chunk) and its "provision" chunks.
- provision_path = heading_context in the target style: "<title> › Section 12 — <heading>", "<title> › Preamble";
  a non-Central document carries its place: "<title> (Haryana) › Para 1".
- Document-level fields (status, jurisdiction, ministry, source_url, act_number ...) are copied onto every chunk,
  as in the target. The three Acts are marked "repealed" (IPC and CrPC by the BNS / BNSS from 1 July 2024; the
  Indian Ports Act, 1908 by the Indian Ports Act, 2025). The text is unchanged and still searchable.
- doc_id (12 hex) and chunk_id (16 hex) are new sha1-based ids; the run checks that none exists in the target.
- source_url points to the library PDF ("file:library/acts_pdfs/<name>"): no official URL is recorded here.

--apply never rewrites or deletes a line: it copies both target files to data_derived/backup_build_full_2026-12-02/
(about 2.6 GB; it checks the free disk space first), checks the copies' sizes, then appends. It refuses if any of
the 4 documents or any new id is already in the target (so a second --apply does nothing).
After --apply the store's Chroma / keyword indexes and manifest.json do NOT include the new chunks: the index
check (chunk set hash, chunks.jsonl sha256) will fail until the index is rebuilt or extended.

CAUTION (found 2026-12-02): the library's 9 chunks of The_Indian_Port_Act_1908_EN.pdf are only the PDF's footnotes
("9. Omitted by Act 6 of 1916." ...), not the Act's sections; the parser labelled them as Sections 9/10/19/54/55.
Leave it out with --exclude The_Indian_Port_Act_1908_EN.pdf unless the owner wants them anyway.

CPU only. No model, no GPU, no Ollama. The 2.5 GB chunk file is streamed line by line.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Optional

from legal_rag.shared import models

ROOT = Path(r"c:\agentic AI")
LIB = ROOT / "library" / "acts"
LIB_DOCS = LIB / "documents" / "documents.jsonl"
LIB_CHUNKS = LIB / "chunks" / "39bd57c1a15c" / "chunks.jsonl"
TARGET = ROOT / "data" / "build_full"
TARGET_HASH = "215006d42b58"
TARGET_DOCS = TARGET / "documents" / "documents.jsonl"
TARGET_CHUNKS = TARGET / "chunks" / TARGET_HASH / "chunks.jsonl"
STAGING = ROOT / "data_derived" / "fill_build_full_staging"
BACKUP = ROOT / "data_derived" / "backup_build_full_2026-12-02"
SCHEMA_VERSION = "2.1.0"
SEP = " \u203a "      # the target's path separator
DASH = " \u2014 "

# Facts about each document that the library records do not carry. Act number, date and long title are also
# read from the text and must agree (checked below).
META = {
    "The_Indian_Penal_Code,_1860_EN.pdf": {
        "kind": "act", "status": "repealed", "jurisdiction": "Central", "collection": "Acts",
        "ministry": "Ministry of Home Affairs", "department": "Department of Internal Security",
        "act_number": "45 of 1860", "enacted_date": "1860-10-06", "short_title": "Indian Penal Code, 1860",
    },
    "The_Code_of_Criminal_Procedure,_1973_EN.pdf": {
        "kind": "act", "status": "repealed", "jurisdiction": "Central", "collection": "Acts",
        "ministry": "Ministry of Home Affairs", "department": "Department of Internal Security",
        "act_number": "2 of 1974", "enacted_date": "1974-01-25", "short_title": "Code of Criminal Procedure, 1973",
    },
    "The_Indian_Port_Act_1908_EN.pdf": {
        "kind": "act", "status": "repealed", "jurisdiction": "Central", "collection": "Acts",
        "ministry": "Ministry of Ports, Shipping and Waterways",
        "act_number": "15 of 1908", "enacted_date": "1908-12-18", "short_title": "Indian Ports Act, 1908",
    },
    "No._S.O._31C.A._5372S._1886_EN.pdf": {
        "kind": "notification", "status": "in_force", "jurisdiction": "Haryana", "collection": "Notification",
        "ministry": "NO MINISTRY", "department": "WILD LIFE PRESERVATION DEPARTMENT",
        "parent_act": "The Wild Life (Protection) Act, 1972", "parent_act_year": 1972, "parent_act_number": "53",
        "parent_sections": "18", "notification_no": "S.O. 31/C.A. 53/72/S. 18/86", "issued_date": "1986-05-07",
    },
}
EXPECTED_CHUNKS = {"The_Indian_Penal_Code,_1860_EN.pdf": 662, "The_Code_of_Criminal_Procedure,_1973_EN.pdf": 1172,
                   "The_Indian_Port_Act_1908_EN.pdf": 9, "No._S.O._31C.A._5372S._1886_EN.pdf": 10}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
STRUCT = ("part", "chapter_no", "chapter_title", "section_no", "section_heading", "subsection", "clause",
          "sub_clause", "schedule")
DOC_TO_CHUNK_ACT = ("status", "jurisdiction", "department", "source_url", "collection", "act_number",
                    "short_title", "enacted_date", "extraction")
DOC_TO_CHUNK_NOTE = ("status", "jurisdiction", "department", "source_url", "collection", "parent_act",
                     "parent_act_year", "parent_act_number", "parent_sections", "notification_no", "issued_date",
                     "extraction")
CARD_CAP = 1600


class RelaxedChunk(models.Chunk):
    """The same relaxation as eval_rag/ab_store_big.py (that file cannot be imported: it reads sys.argv on import)."""
    document_type: str
    page_start: Optional[int] = None
    page_end: Optional[int] = None


def sha1(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def read_library():
    docs, chunks = {}, {name: [] for name in META}
    with open(LIB_DOCS, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                if record["source_file"] in META:
                    docs[record["source_file"]] = record
    with open(LIB_CHUNKS, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                if record["source_file"] in META:
                    chunks[record["source_file"]].append(record)
    for name in META:
        if name not in docs:
            raise SystemExit(f"library has no document {name}")
        if len(chunks[name]) != EXPECTED_CHUNKS[name]:
            raise SystemExit(f"{name}: {len(chunks[name])} chunks in the library, expected {EXPECTED_CHUNKS[name]}")
    return docs, chunks


def text_facts(chunks):
    """Act number, date and long title as printed in the text, to cross-check META."""
    whole = "\n".join(c["text"] for c in chunks[:40])
    found = {}
    m = re.search(r"ACT\s+NO\.?\s*(\d+)\s+OF\s+(\d{4})", whole, re.I)
    if m:
        found["act_number"] = f"{int(m.group(1))} of {m.group(2)}"
    m = re.search(r"\[(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+),?\s+(\d{4})\.?\]", whole)
    if m and m.group(2).lower() in MONTHS:
        found["enacted_date"] = f"{m.group(3)}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"(An Act to [^.]{10,400}\.)", whole)
    if m:
        found["long_title"] = re.sub(r"\s+", " ", m.group(1)).strip()
    return found


def quality(texts):
    words = re.findall(r"\S+", " ".join(texts))
    wordlike = sum(1 for w in words if re.fullmatch(r"[\W\d_]*[A-Za-z][A-Za-z'\-]*[\W\d_]*", w))
    return {"words": len(words), "wordlike": round(wordlike / len(words), 3) if words else 0.0}


def place(title, jurisdiction):
    return title if jurisdiction == "Central" else f"{title} ({jurisdiction})"


def provision_label(chunk):
    if chunk.get("section_no"):
        label = f"Section {chunk['section_no']}"
        return label + (DASH + chunk["section_heading"] if chunk.get("section_heading") else "")
    parts = (chunk.get("heading_context") or "").split(SEP)[1:]
    parts = [p for p in parts if not re.match(r"(Chapter|Ch\.|Part)\s", p)]
    if not parts:
        parts = (chunk.get("provision_path") or "").split(SEP)[1:]
    return SEP.join(parts) if parts else "Text"


def convert(name, lib_doc, lib_chunks, warnings):
    meta = dict(META[name])
    kind = meta.pop("kind")
    title = lib_doc["act_title"]
    facts = text_facts(lib_chunks) if kind == "act" else {}
    for key in ("act_number", "enacted_date"):
        if key in facts and facts[key] != meta.get(key):
            warnings.append(f"{name}: {key} in text {facts[key]!r} differs from {meta.get(key)!r}")
    doc_id = sha1("fill_build_full:doc:" + name)[:12]
    texts = [c["text"] for c in lib_chunks]
    paths = {c["provision_path"] for c in lib_chunks}
    sections = {c["section_no"] for c in lib_chunks if c.get("section_no")}
    headed = {c["section_no"] for c in lib_chunks if c.get("section_no") and c.get("section_heading")}

    doc = {"title": title, "document_type": kind, "status": meta["status"], "collection": meta["collection"],
           "jurisdiction": meta["jurisdiction"]}
    for key in ("department", "ministry"):
        if meta.get(key):
            doc[key] = meta[key]
    doc["source_url"] = "file:library/acts_pdfs/" + name
    if kind == "act":
        doc["enacted_date"] = meta["enacted_date"]
        doc["act_year"] = int(lib_doc["act_year"])
        doc["act_number"] = meta["act_number"]
        if facts.get("long_title"):
            doc["long_title"] = facts["long_title"]
        doc["short_title"] = meta["short_title"]
    else:
        for key in ("parent_act", "parent_act_year", "parent_act_number", "parent_sections", "notification_no",
                    "issued_date"):
            doc[key] = meta[key]
    doc.update({
        "text_source": "pdf", "extraction": "text", "source_file": name, "doc_id": doc_id,
        "provisions_numbered": len(sections), "provisions_headed": len(headed),
        "content_hash": sha1("\n".join(texts)), "chars": sum(len(t) for t in texts),
        "provisions": len(paths), "chunks": len(lib_chunks) + 1, "footnotes": [], "removed": {}, "ocr_pages": 0,
        "warnings": [], "quality": quality(texts),
    })

    carry = {k: doc[k] for k in (DOC_TO_CHUNK_ACT if kind == "act" else DOC_TO_CHUNK_NOTE) if k in doc}
    head = place(title, doc["jurisdiction"])

    def base(chunk_id):
        record = {"chunk_id": chunk_id, "source_file": name, "document_type": kind, "act_title": title}
        if kind == "act":
            record["act_year"] = doc["act_year"]
        return record

    # the card (the target's Overview chunk)
    lines = [title, f"Type: {kind}", f"Jurisdiction: {doc['jurisdiction']}", f"Status: {doc['status']}"]
    if kind == "act":
        lines += [f"Year: {doc['act_year']}", f"Act number: {doc['act_number']}", f"Enacted: {doc['enacted_date']}"]
        if doc.get("department"):
            lines.append(f"Department: {doc['department']}")
        if doc.get("long_title"):
            lines.append(doc["long_title"])
        contents, seen = [], set()
        for c in lib_chunks:
            if c.get("section_no") and c["section_no"] not in seen:
                seen.add(c["section_no"])
                contents.append(f"{c['section_no']}. {c['section_heading']}" if c.get("section_heading")
                                else f"{c['section_no']}.")
        if contents:
            lines.append("Contents: " + "; ".join(contents))
    else:
        lines += [f"Department: {doc['department']}", f"Parent act: {doc['parent_act']}",
                  f"Notification no.: {doc['notification_no']}", f"Issued: {doc['issued_date']}", lib_chunks[0]["text"]]
    card_text = "\n".join(lines)
    if len(card_text) > CARD_CAP:
        card_text = card_text[:CARD_CAP].rsplit(" ", 1)[0]
    card = base(sha1("fill_build_full:card:" + name)[:16])
    card.update({"provision_path": head + SEP + "Overview", "part_index": 1, "part_count": 1,
                 "heading_context": head + SEP + "Overview", "text": card_text, "chunk_kind": "card",
                 "schema_version": SCHEMA_VERSION, "chunker_hash": TARGET_HASH, "doc_id": doc_id, **carry})
    out = [card]

    for c in lib_chunks:
        record = base(sha1("fill_build_full:chunk:" + c["chunk_id"])[:16])
        for key in STRUCT:
            if c.get(key) is not None:
                record[key] = c[key]
        label = provision_label(c)
        if label == "Preamble" and not record.get("section_heading"):
            record["section_heading"] = "Preamble"
        path = head + SEP + label
        record.update({"provision_path": path, "part_index": int(c["part_index"]),
                       "part_count": int(c["part_count"]), "heading_context": path, "text": c["text"],
                       "chunk_kind": "provision", "schema_version": SCHEMA_VERSION, "chunker_hash": TARGET_HASH,
                       "doc_id": doc_id, **carry})
        out.append(record)
    return doc, out


def validate(chunks):
    ids = set()
    for c in chunks:
        model = RelaxedChunk.model_validate_json(json.dumps(c, ensure_ascii=False))
        if model.chunker_hash != TARGET_HASH:
            raise SystemExit(f"bad chunker_hash in {model.chunk_id}")
        if model.chunk_id in ids:
            raise SystemExit(f"duplicate new chunk id {model.chunk_id}")
        ids.add(model.chunk_id)
    return len(ids)


def scan_target(new_doc_ids, new_sources, new_chunk_ids):
    """Stream both target files: id / source collisions, and the field names and types the target uses."""
    problems, doc_count, chunk_count = [], 0, 0
    doc_fields, chunk_fields = {}, {}
    with open(TARGET_DOCS, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            doc_count += 1
            d = json.loads(line)
            for k, v in d.items():
                doc_fields.setdefault(k, set()).add(type(v).__name__)
            if d.get("doc_id") in new_doc_ids:
                problems.append(f"doc_id {d['doc_id']} already in target")
            if d.get("source_file") in new_sources:
                problems.append(f"source_file {d['source_file']} already in target")
    with open(TARGET_CHUNKS, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            chunk_count += 1
            c = json.loads(line)
            if c.get("document_type") in ("act", "notification"):
                for k, v in c.items():
                    chunk_fields.setdefault(k, set()).add(type(v).__name__)
            if c["chunk_id"] in new_chunk_ids:
                problems.append(f"chunk_id {c['chunk_id']} already in target")
            if c.get("source_file") in new_sources:
                problems.append(f"chunk of {c['source_file']} already in target")
            if chunk_count % 200000 == 0:
                print(f"  ... {chunk_count:,} target chunks read", flush=True)
    return problems, doc_count, chunk_count, doc_fields, chunk_fields


def schema_check(records, fields, what):
    issues = []
    for r in records:
        for k, v in r.items():
            if k not in fields:
                if not (what == "chunk" and k == "sub_clause"):
                    issues.append(f"{what} field {k!r} not used by the target")
            elif type(v).__name__ not in fields[k]:
                issues.append(f"{what} field {k!r} is {type(v).__name__}, target has {sorted(fields[k])}")
    return sorted(set(issues))


def ends_with_newline(path):
    with open(path, "rb") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            return True
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) == b"\n"


def apply(docs_path, chunks_path, docs, chunks):
    need = TARGET_DOCS.stat().st_size + TARGET_CHUNKS.stat().st_size
    free = shutil.disk_usage(BACKUP.parent).free
    if free < need * 1.1 + 500_000_000:
        raise SystemExit(f"not enough free disk space for the backup: need {need/1e9:.2f} GB, free {free/1e9:.2f} GB")
    BACKUP.mkdir(parents=True, exist_ok=False)       # never overwrite an earlier backup
    for src, dst in ((TARGET_DOCS, BACKUP / "documents.jsonl"), (TARGET_CHUNKS, BACKUP / "chunks.jsonl")):
        print(f"backing up {src} -> {dst}", flush=True)
        shutil.copy2(src, dst)
        if dst.stat().st_size != src.stat().st_size:
            raise SystemExit(f"backup of {src} is incomplete; nothing was appended")
    for src, staged, n in ((TARGET_DOCS, docs_path, len(docs)), (TARGET_CHUNKS, chunks_path, len(chunks))):
        lead = b"" if ends_with_newline(src) else b"\n"
        with open(staged, "rb") as handle:
            payload = handle.read()
        with open(src, "ab") as handle:
            handle.write(lead + payload)
        print(f"appended {n} records to {src}")
    print("Done. Note: the store's indexes and manifest.json do not yet include the new chunks.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="back up the target, then append the staged records")
    parser.add_argument("--exclude", action="append", default=[], metavar="SOURCE_FILE",
                        help="leave this library document out (repeatable; use the same list for dry run and --apply)")
    args = parser.parse_args()
    unknown = set(args.exclude) - set(META)
    if unknown:
        raise SystemExit(f"--exclude names unknown documents: {sorted(unknown)}")

    lib_docs, lib_chunks = read_library()
    warnings, new_docs, new_chunks, per_doc = [], [], [], {}
    for name in META:
        if name in args.exclude:
            print(f"excluded: {name}")
            continue
        doc, chunks = convert(name, lib_docs[name], lib_chunks[name], warnings)
        new_docs.append(doc)
        new_chunks.extend(chunks)
        per_doc[name] = (doc["document_type"], doc["jurisdiction"], doc["status"], len(chunks))
        pdf = ROOT / "library" / "acts_pdfs" / name
        if not pdf.exists():
            warnings.append(f"{name}: no PDF at {pdf} (source_url still points there)")

    count = validate(new_chunks)
    print(f"RelaxedChunk validation: {count} staged chunks load, chunker_hash {TARGET_HASH}, ids unique")

    print("streaming the target files (2.5 GB, line by line) ...", flush=True)
    problems, n_docs, n_chunks, doc_fields, chunk_fields = scan_target(
        {d["doc_id"] for d in new_docs}, set(META), {c["chunk_id"] for c in new_chunks})
    print(f"target now: {n_docs:,} documents, {n_chunks:,} chunks")
    issues = schema_check(new_docs, doc_fields, "document") + schema_check(new_chunks, chunk_fields, "chunk")
    for w in warnings:
        print("WARNING:", w)
    for i in issues:
        print("SCHEMA:", i)
    if problems:
        for p in problems[:20]:
            print("COLLISION:", p)
        raise SystemExit("the target already holds some of these records; nothing staged or applied")
    print("no doc_id, chunk_id or source_file collides with the target")

    if not args.apply:
        STAGING.mkdir(parents=True, exist_ok=True)
    docs_path, chunks_path = STAGING / "documents_add.jsonl", STAGING / "chunks_add.jsonl"
    if args.apply:
        if not (docs_path.exists() and chunks_path.exists()):
            raise SystemExit("run the dry run first: the staging files are missing")
        staged_docs = [json.loads(l) for l in docs_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        staged_chunks = [json.loads(l) for l in chunks_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        if staged_docs != new_docs or staged_chunks != new_chunks:
            raise SystemExit("the staging files differ from a fresh conversion: run the dry run again first")
        if issues:
            raise SystemExit("schema issues above: not applying")
        apply(docs_path, chunks_path, new_docs, new_chunks)
        return

    with open(docs_path, "w", encoding="utf-8", newline="\n") as handle:
        for d in new_docs:
            handle.write(json.dumps(d, ensure_ascii=False) + "\n")
    with open(chunks_path, "w", encoding="utf-8", newline="\n") as handle:
        for c in new_chunks:
            handle.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"\nstaged in {STAGING}: {len(new_docs)} documents, {len(new_chunks)} chunks")
    for name, (kind, jur, status, n) in per_doc.items():
        print(f"  {name}: {kind}, {jur}, {status}, {n} chunks (1 card + {n - 1} provisions)")
    samples = [c for c in new_chunks if c["chunk_kind"] == "provision" and c.get("section_no") in ("302", "438")]
    for sample in (samples or new_chunks)[:2]:
        print("\nSAMPLE", sample["chunk_id"], "|", sample["provision_path"].encode("ascii", "replace").decode())
        print(sample["text"][:300].encode("ascii", "replace").decode())
    print("\nNothing under data/ was written. To apply: add --apply.")


if __name__ == "__main__":
    main()

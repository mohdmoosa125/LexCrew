"""Read the library and record what every document cites.

Safe to stop and start again: a document is written in one step, and a document already read with
the same text and the same rules is skipped. Reading the same document twice gives the same rows.
"""
from __future__ import annotations

import json
import multiprocessing
import os
from collections import Counter, defaultdict

from . import EXTRACTOR_VERSION, config, corpus, extract, normalize, store
from .config import log

CASES_PER_BATCH, ACTS_PER_BATCH = 120, 15


def version():
    """The rules in force. A document read under other rules is read again."""
    try:
        return f"{EXTRACTOR_VERSION}/patterns-{config.pattern_library().version}"
    except Exception as error:                               # C:/RAG System missing or its config broken
        log.warning("event=pattern_library_unavailable error=%r", error)
        return f"{EXTRACTOR_VERSION}/no-patterns"


def refresh_inventory(db, readers):
    """Bring the list of library documents up to date. A store that cannot be read is left as it was."""
    listed = {}
    for reader in readers:
        try:
            listed[reader.store] = reader.documents()
        except corpus.Unavailable as error:
            log.warning("event=store_unavailable store=%s error=%s", reader.store, error)
            store.problem(db, reader.store, "inventory", str(error))
        except Exception as error:
            log.warning("event=store_failed store=%s error=%r", reader.store, error)
            store.problem(db, reader.store, "inventory", repr(error))
    stamp = store.now()
    with db:
        for name, docs in listed.items():
            db.execute("UPDATE lexsentinel_docs SET present=0 WHERE store=?", (name,))
            db.executemany(
                "INSERT INTO lexsentinel_docs(doc_id, store, kind, year, fingerprint, present, first_seen) "
                "VALUES(?,?,?,?,?,1,?) ON CONFLICT(doc_id) DO UPDATE SET store=excluded.store, kind=excluded.kind, "
                "year=excluded.year, fingerprint=excluded.fingerprint, present=1",      # ids and reading state only: no titles, no text
                [(d.doc_id, d.store, d.kind, d.year, d.fingerprint, stamp) for d in docs])
        for reader in readers:
            for where, stage, message in reader.problems:
                store.problem(db, where, stage, message)
        _duplicates(db, listed)
    return listed


def _duplicates(db, listed):
    """Documents the library holds more than once, and different Acts whose files are identical."""
    groups = defaultdict(list)
    for d in listed.get("acts", []):
        if d.extra.get("sha256"):
            groups[("identical file", d.extra["sha256"])].append(d.doc_id)
        groups[("same title and year", f"{normalize.act_name(d.title)}|{d.year}")].append(d.doc_id)
    first = {}
    for d in listed.get("judgments", []):
        if d.extra.get("neutral"):
            groups[("same neutral citation", d.extra["neutral"])].append(d.doc_id)
            first.setdefault(d.extra["neutral"], d.doc_id)
    if "judgments" in listed and "judgments_2026" in listed:
        db.execute("UPDATE lexsentinel_docs SET duplicate_of=NULL WHERE store='judgments_2026'")
        for d in listed["judgments_2026"]:
            twin = first.get(d.extra.get("neutral"))
            if twin:                                         # the same judgment is in both stores: read it once
                groups[("same neutral citation", d.extra["neutral"])].append(d.doc_id)
                db.execute("UPDATE lexsentinel_docs SET duplicate_of=? WHERE doc_id=?", (twin, d.doc_id))
    for name in listed:
        db.execute("DELETE FROM lexsentinel_duplicates WHERE doc_id IN (SELECT doc_id FROM lexsentinel_docs WHERE store=?)", (name,))
    db.executemany("INSERT OR IGNORE INTO lexsentinel_duplicates(group_key, doc_id, reason) VALUES(?,?,?)",
                   [(key, doc_id, reason) for (reason, key), ids in groups.items() if len(ids) > 1 for doc_id in ids])


# ------------------------------------------------------------------ the work, done in worker processes

def _read_doc(doc_id, fingerprint, pieces, lib):
    findings = extract.Findings()
    try:
        for where, text, notes in pieces:
            findings.add(where, text, notes, lib)
    except Exception as error:                               # one damaged document must not stop the rest
        return {"doc_id": doc_id, "problem": f"could not be read: {error!r}"}
    return {"doc_id": doc_id, "fingerprint": fingerprint, "pieces": findings.pieces, "stats": dict(findings.stats),
            "rows": findings.rows(), "treated": findings.treatment_rows(), "problem": None}


def _read_batch(batch):
    kind, paths, need_patterns, items = batch
    config.use_law_project(paths)
    lib = None
    if need_patterns:
        try:
            lib = config.pattern_library()
        except Exception as error:
            return [{"doc_id": item[0], "problem": f"pattern library unavailable: {error!r}"} for item in items]
    if kind != "judgments":
        return [_read_doc(doc_id, fingerprint, pieces, lib) for doc_id, fingerprint, pieces in items]
    reader, out = corpus.Judgments(paths), []
    for doc_id, fingerprint, lo, hi in items:
        try:
            pieces = [(where, text, notes) for case_id, where, text, notes in reader.pieces(lo, hi) if case_id == doc_id]
        except Exception as error:
            out.append({"doc_id": doc_id, "problem": f"could not be read: {error!r}"})
            continue
        out.append(_read_doc(doc_id, fingerprint, pieces, lib))
    return out


def _batches(paths, readers, listed, todo, need_patterns):
    by_store = defaultdict(list)
    for doc in (d for docs in listed.values() for d in docs):
        if doc.doc_id in todo:
            by_store[doc.store].append(doc)
    for reader in readers:
        docs = by_store.get(reader.store, [])
        if not docs:
            continue
        if reader.store == "judgments":
            docs.sort(key=lambda d: d.extra["lo"])
            for i in range(0, len(docs), CASES_PER_BATCH):
                yield ("judgments", paths, need_patterns,
                       [(d.doc_id, d.fingerprint, d.extra["lo"], d.extra["hi"]) for d in docs[i:i + CASES_PER_BATCH]])
            continue
        try:
            pieces = reader.pieces()
        except corpus.Unavailable as error:
            yield ("failed", paths, False, [(d.doc_id, str(error)) for d in docs])
            continue
        for i in range(0, len(docs), ACTS_PER_BATCH):
            yield ("inline", paths, need_patterns,
                   [(d.doc_id, d.fingerprint, pieces.get(d.doc_id, [])) for d in docs[i:i + ACTS_PER_BATCH]])


def scan(paths, only=None, limit=None, workers=None, force=False):
    with store.run_lock(paths, "scan"):
        return _scan(paths, only, limit, workers, force)


def _scan(paths, only=None, limit=None, workers=None, force=False):
    """Read every document that is new, changed, or was read under older rules. Returns counts."""
    db = store.open_db(paths)
    config.use_law_project(paths)
    ver = version()
    need_patterns = not ver.endswith("no-patterns")
    run = store.start_run(db, "scan", ver)
    counts = Counter()
    try:
        readers = [r for r in corpus.stores(paths) if not only or r.store in only]
        listed = refresh_inventory(db, readers)
        rows = db.execute("SELECT doc_id, store, fingerprint, scanned_fp, scanned_version FROM lexsentinel_docs "
                          "WHERE present=1 AND duplicate_of IS NULL ORDER BY doc_id").fetchall()
        waiting = [r["doc_id"] for r in rows if r["store"] in listed
                   and (force or r["scanned_fp"] != r["fingerprint"] or r["scanned_version"] != ver)]
        if limit and len(waiting) > limit:                   # a trial run: an even spread across the library
            waiting = waiting[::len(waiting) // limit][:limit]
        counts.update(documents=sum(len(d) for d in listed.values()), to_read=len(waiting))
        log.info("event=scan_start documents=%d to_read=%d rules=%s", counts["documents"], len(waiting), ver)
        batches = list(_batches(paths, readers, listed, set(waiting), need_patterns))
        workers = workers or min(8, max(1, (os.cpu_count() or 2) - 2))
        pool = multiprocessing.Pool(workers) if workers > 1 and len(batches) > 1 else None
        try:
            results = pool.imap_unordered(_read_batch, [b for b in batches if b[0] != "failed"]) if pool else \
                (_read_batch(b) for b in batches if b[0] != "failed")
            for batch in (b for b in batches if b[0] == "failed"):
                with db:
                    for doc_id, message in batch[3]:
                        store.problem(db, doc_id, "read", message)
                        counts["failed"] += 1
            for done in results:
                with db:                                     # one batch is written whole or not at all
                    for r in done:
                        if r["problem"]:
                            store.problem(db, r["doc_id"], "read", r["problem"])
                            counts["failed"] += 1
                            continue
                        store.save_findings(db, r["doc_id"], r["fingerprint"], ver, r["pieces"], r["stats"], r["rows"],
                                            extract.RELATION, r.get("treated", ()))
                        counts["read"] += 1
                        counts["pieces"] += r["pieces"]
                        counts["references"] += sum(row[2] for row in r["rows"])
                if counts["read"] and counts["read"] % (CASES_PER_BATCH * 25) < len(done):
                    log.info("event=scan_progress read=%d of=%d", counts["read"], len(waiting))
        finally:
            if pool:
                pool.terminate()
                pool.join()
    except BaseException as error:
        store.finish_run(db, run, f"stopped: {error!r}"[:200], dict(counts))
        db.close()
        raise
    store.finish_run(db, run, "finished", dict(counts))
    log.info("event=scan_done %s", json.dumps(dict(counts)))
    db.close()
    return dict(counts)

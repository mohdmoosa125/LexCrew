"""The evidence pack for one collection item: everything a person needs before signing it off, in one place.

    python -m lexsentinel queue evidence <item>

It only reads. It shows:
  gap           what the library is missing and how many judgments cite it (with examples)
  source        the address and whether it is on the official list
  file          where the retrieved file is, its sha256, size and pages
  provenance    if the file sits in an archive that keeps an index (C:/Data/INDEX.csv: source address and sha256 per
                file), that record and whether the fingerprint still matches it; if the archive is a git repository,
                the commit that holds these exact bytes (so the original can always be recovered)
  legal status  what the Time Machine knows from the library's own text: assent, commencement, repeal and savings
  verification  the Verifier's latest checks and the people who signed each step (from the history)
  ingestion     what would be done after approval (target file name, the library's own commands); nothing is run
"""
from __future__ import annotations

import csv
import subprocess
from datetime import date
from pathlib import Path

from . import collection, config, ingest, report, verify
from .collection import NotAllowed

ARCHIVE_INDEX = "INDEX.csv"


_INDEXES = {}                                                # index path -> (modified time, {file: row}); read once


def _index_rows(index):
    stamp = index.stat().st_mtime
    have = _INDEXES.get(index)
    if have is None or have[0] != stamp:
        rows = {}
        with open(index, encoding="utf-8-sig", newline="") as handle:
            for r in csv.DictReader(handle):
                rows[(r.get("file") or "").replace("\\", "/").lower()] = {
                    k: r.get(k) for k in ("title", "act_year", "act_status", "source", "pdf_url", "sha256", "pages")}
        _INDEXES[index] = have = (stamp, rows)
    return have[1]


def archive_record(path, git=True):
    """The archive index row for a file (if any parent folder keeps INDEX.csv), and its git record."""
    path = Path(path).resolve()
    for root in path.parents:
        index = root / ARCHIVE_INDEX
        if not index.is_file():
            continue
        rel = path.relative_to(root)
        return {"archive": str(root), "index": str(index), "row": _index_rows(index).get(rel.as_posix().lower()),
                "git": _git(root, rel) if git else None}
    return None


def _git(root, rel):
    """The commit and blob id git holds for these bytes (read-only git commands); None if not a repository."""
    if not (root / ".git").exists():
        return None
    try:
        staged = subprocess.run(["git", "-C", str(root), "ls-files", "-s", "--", rel.as_posix()],
                                capture_output=True, text=True, timeout=30).stdout.split()
        last = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%H %cI", "--", rel.as_posix()],
                              capture_output=True, text=True, timeout=30).stdout.split()
        remote = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"],
                                capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not staged:
        return {"tracked": False}
    return {"tracked": True, "blob": staged[1], "commit": last[0] if last else None, "committed": last[1] if len(last) > 1 else None,
            "remote": remote or None}


def legal_status(db, title, paths):
    """The Time Machine's view of an Act today: assent, commencement, repeal (from the library's text)."""
    from . import timemachine
    try:
        today = timemachine.law_at(title, None, date.today().isoformat(), paths)
    except Exception as error:                                # an unreadable library: say so, decide nothing
        return {"unknown": repr(error)[:200]}
    acts = timemachine.Acts(paths)
    key = acts.key(title)
    events = [dict(zip(("event", "date", "as_printed", "other", "source"), r)) for r in db.execute(
        "SELECT event, on_date, as_printed, other_title, source FROM lexsentinel_law_events WHERE act_key=? ORDER BY on_date", (key,))]
    return {"act_key": key, "events": events, "today": {"applies": today.get("applies"), "notes": today.get("notes")}}


def evidence(db, item_id, paths=None, lookup=None):
    paths = paths or config.Paths()
    item = db.execute("SELECT c.*, g.title, g.kind, g.citing_docs, g.mentions, g.status AS gap_status FROM lexsentinel_collection c "
                      "JOIN lexsentinel_gaps g USING(gap_id) WHERE c.item_id=?", (item_id,)).fetchone()
    if item is None:
        raise NotAllowed("no such item")
    gap = report.gap_detail(db, item["gap_id"], lookup) or {}
    pack = {"item": item_id, "stage": item["stage"],
            "gap": {"id": item["gap_id"], "title": item["title"], "kind": item["kind"], "status": item["gap_status"],
                    "cited_by_documents": item["citing_docs"], "mentions": item["mentions"],
                    "examples": [{"document": r["doc_id"], "title": r.get("title"), "year": r.get("year")} for r in gap.get("cited_by", [])[:5]]},
            "source": {"url": item["url"], "site": item["domain"], "class": item["source_class"]}}
    if item["file_path"]:
        file = config.relocated(item["file_path"])
        now = collection.sha256(file) if file.is_file() else None
        pages = None
        try:
            import pymupdf
            with pymupdf.open(file) as doc:
                pages = doc.page_count
        except Exception:
            pass
        pack["file"] = {"path": str(file), "sha256_recorded": item["sha256"], "sha256_now": now,
                        "unchanged": now == item["sha256"], "bytes": file.stat().st_size if file.is_file() else None, "pages": pages}
        record = archive_record(file)
        if record:
            row = record["row"] or {}
            record["matches_index"] = bool(row) and row.get("sha256") == item["sha256"]
            record["same_address"] = bool(row) and (row.get("pdf_url") or "") == (item["url"] or "")
        pack["provenance"] = record or "no archive index found for this file"
    if item["kind"] != "case":
        pack["legal_status"] = legal_status(db, item["title"], paths)
    pack["verification"] = {"verifier": verify.latest(db, item_id),
                            "signed": [dict(zip(("at", "actor", "field", "old", "new", "note"), r)) for r in db.execute(
                                "SELECT at, actor, field, old, new, note FROM lexsentinel_history WHERE entity='collection' "
                                "AND entity_id=? ORDER BY id", (str(item_id),))]}
    try:
        pack["ingestion_if_approved"] = ingest.plan(db, item_id, paths, preview=True)
    except NotAllowed as rule:
        pack["ingestion_if_approved"] = f"cannot be planned yet: {rule}"
    pack["next_step"] = _next(item)
    return pack


def _next(item):
    return {"source_found": "retrieve the file: queue advance <item> retrieved --file <pdf> --by <name>",
            "retrieved": "run the Verifier (verify <item>), then a PERSON signs: queue advance <item> verified --by <name> --note <what was checked>",
            "verified": "queue advance <item> staged --file <the verified file> --by <name>",
            "staged": "queue request-approval <item> --by <name>: a lawyer decides on the /lawyer page",
            "approved": "stop the app, then queue ingest <item> --run",
            "ingested": "done", "rejected": "nothing: rejected"}.get(item["stage"], "")


__all__ = ["evidence", "archive_record", "legal_status"]

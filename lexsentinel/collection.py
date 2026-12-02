"""The reviewed road from a gap to the library. LexSentinel never puts a document into the library.

    Discovered -> Source Found -> Retrieved -> Verified -> Staged -> Approved -> Ingested

It reuses what the chatbot already has:
  * approval is the chatbot's own lawyer review queue (review_queue.py, the /lawyer page). LexSentinel
    files a ticket there and waits; it has no approval screen or approval record of its own;
  * ingestion is the library's own commands (see ingest.py). "Ingested" is set only when the library
    itself is seen to hold the document.

Rules enforced here (each is tested):
  * one stage at a time: nothing can jump ahead;
  * only a source on the official list (source_policy.json) can go past "Source Found";
    anything else stays as a hint for where to look;
  * "Verified" needs a named person, and "Approved" needs an approved ticket in the review queue.
    A language model can do neither;
  * every step is written to the history, which cannot be changed.

Nothing in the Roots MVP downloads anything. This module is the interface the next phases use.
"""
import hashlib
import sys
from pathlib import Path
from urllib.parse import urlparse

from . import config, store

STAGES = ["discovered", "source_found", "retrieved", "verified", "staged", "approved", "ingested"]
MACHINE = ("ai:", "llm:", "model:", "agent:", "bot:")


class NotAllowed(Exception):
    """The step breaks a rule. Nothing was changed."""


def review_queue():
    """The chatbot's own review queue module (tickets in review_queue/, decided on the /lawyer page)."""
    if str(config.ROOT) not in sys.path:
        sys.path.insert(0, str(config.ROOT))
    import review_queue as module
    return module


def classify(url):
    """(site, official | discovery_only | unknown) for a web address."""
    if any(ch in url for ch in (chr(92), "@", " ")) or any(ord(ch) < 32 for ch in url):
        raise NotAllowed("that address contains characters that can disguise where it leads (a backslash, @, spaces)")
    if urlparse(url).scheme not in ("http", "https", ""):     # javascript:, data:, file:, ftp: ...
        raise NotAllowed("only http and https addresses are accepted")
    parts = urlparse(url if "//" in url else f"//{url}")
    if parts.scheme not in ("http", "https", ""):
        raise NotAllowed("only http and https addresses are accepted")
    site = (parts.hostname or "").lower().removeprefix("www.")
    if not site:
        raise NotAllowed("that is not a web address")
    policy = config.policy()

    def within(names):
        return any(site == n or site.endswith("." + n) for n in names)

    if within(policy["official"]) or any(site.endswith(s) for s in policy["official_suffixes"]):
        return site, "official"
    return site, "discovery_only" if within(policy["discovery_only"]) else "unknown"


def _person(actor, step):
    actor = (actor or "").strip()
    if not actor:
        raise NotAllowed(f"'{step}' needs the name of the person doing it")
    if actor.lower().startswith(MACHINE):
        raise NotAllowed(f"'{step}' must be done by a person; a language model cannot certify a legal document")
    return actor


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _item(db, item_id):
    item = db.execute("SELECT * FROM lexsentinel_collection WHERE item_id=?", (item_id,)).fetchone()
    if item is None:
        raise NotAllowed("no such item")
    return item


def _move(db, item, stage, actor, note, **facts):
    stamp = store.now()
    sets = "".join(f", {name}=?" for name in facts)
    db.execute(f"UPDATE lexsentinel_collection SET stage=?, updated_at=?{sets} WHERE item_id=?",
               (stage, stamp, *facts.values(), item["item_id"]))
    store.record(db, "collection", item["item_id"], "stage", item["stage"], stage, actor=actor, note=note)
    furthest = max((STAGES.index(r[0]) for r in db.execute(
        "SELECT stage FROM lexsentinel_collection WHERE gap_id=? AND stage!='rejected'", (item["gap_id"],))), default=0)
    db.execute("UPDATE lexsentinel_gaps SET stage=?, updated_at=? WHERE gap_id=?", (STAGES[furthest], stamp, item["gap_id"]))


def add_source(db, gap, url, actor):
    """Discovered -> Source Found: note where a missing document may be obtained."""
    row = db.execute("SELECT gap_id, status, state FROM lexsentinel_gaps WHERE gap_id=?", (gap,)).fetchone()
    if row is None:
        raise NotAllowed("no such gap")
    if row["status"] != "potentially_missing" or row["state"] != "open":
        raise NotAllowed(f"only an open 'potentially missing' gap can be collected (this one is {row['status']}, {row['state']})")
    site, kind = classify(url)
    actor = (actor or "").strip() or "unknown"
    stamp = store.now()
    with db:
        item_id = db.execute("INSERT INTO lexsentinel_collection(gap_id, stage, url, domain, source_class, found_at, created_at, "
                             "updated_at) VALUES(?,?,?,?,?,?,?,?)", (gap, "discovered", url, site, kind, stamp, stamp, stamp)).lastrowid
        _move(db, _item(db, item_id), "source_found", actor, f"{kind} source: {site}")
    return item_id


def request_approval(db, item_id, actor, queue=None):
    """File a ticket in the chatbot's lawyer review queue for a staged document. Returns the ticket number."""
    item = _item(db, item_id)
    if item["stage"] != "staged":
        raise NotAllowed("only a staged item can be sent for approval")
    if item["ticket_id"]:
        raise NotAllowed(f"already sent for approval as ticket {item['ticket_id']}")
    gap = db.execute("SELECT title, kind, citing_docs FROM lexsentinel_gaps WHERE gap_id=?", (item["gap_id"],)).fetchone()
    ticket = (queue or review_queue()).new(
        f"LexSentinel: add this to the law library?  {gap['title']}",
        f"A {gap['kind']} cited by {gap['citing_docs']} documents in the library, which the library does not hold.",
        {"reasons": ["Nothing enters the law library without a lawyer's approval (LexSentinel)"],
         "warnings": [f"Source: {item['url']}", f"File fingerprint (sha256): {item['sha256']}",
                      f"Checked by {item['verified_by']}: {item['verification']}"],
         "answer": "Approve to allow this document to be added through the library's normal ingestion. "
                   "Reject to leave it out.",
         "lexsentinel": {"item_id": item_id, "gap_id": item["gap_id"], "sha256": item["sha256"]}})
    with db:
        db.execute("UPDATE lexsentinel_collection SET ticket_id=?, updated_at=? WHERE item_id=?", (ticket["id"], store.now(), item_id))
        store.record(db, "collection", item_id, "ticket", None, ticket["id"], actor=(actor or "").strip() or "unknown",
                     note="sent to the lawyer review queue")
    return ticket["id"]


def _approve(db, item, queue):
    """Staged -> Approved, only on an approved ticket in the review queue for this very file."""
    if not item["ticket_id"]:
        raise NotAllowed("send it to the lawyer review queue first (queue request-approval)")
    ticket = (queue or review_queue()).load(item["ticket_id"])
    if ticket is None or ticket["status"] == "waiting":
        raise NotAllowed(f"ticket {item['ticket_id']} is still waiting for a lawyer")
    if (ticket.get("lexsentinel") or {}).get("sha256") != item["sha256"]:
        raise NotAllowed("that ticket was for a different file")
    by = f"lawyer review ticket {ticket['id']}"
    if ticket["status"] != "approved":
        with db:
            db.execute("UPDATE lexsentinel_collection SET stage='rejected', rejected_reason=?, updated_at=? WHERE item_id=?",
                       (ticket.get("note") or "not approved", store.now(), item["item_id"]))
            store.record(db, "collection", item["item_id"], "stage", item["stage"], "rejected", actor=by, note=ticket.get("note"))
        raise NotAllowed("the reviewing lawyer did not approve it; the item is now rejected")
    with db:
        _move(db, item, "approved", by, ticket.get("note"), approved_by=by, approved_at=ticket.get("decided") or store.now())


def advance(db, item_id, to, actor, file=None, note=None, queue=None, paths=None):
    """Move one item to the next stage, if the rules allow it."""
    item = _item(db, item_id)
    if item["stage"] == "rejected":
        raise NotAllowed("this item was rejected")
    if to not in STAGES or STAGES.index(to) != STAGES.index(item["stage"]) + 1:
        following = STAGES[STAGES.index(item["stage"]) + 1] if item["stage"] != "ingested" else "nothing"
        raise NotAllowed(f"an item at '{item['stage']}' can only move to '{following}'")
    if item["source_class"] != "official":
        raise NotAllowed(f"{item['domain']} is not an official source: it can only be a hint for where to look")
    if to == "approved":
        return _approve(db, item, queue)
    after = None
    if to == "ingested":                                     # post-ingestion verification, recorded whatever the result
        from . import ingest
        after = ingest.verify_after(db, item_id, paths)
    stamp = store.now()
    with db:
        if to == "retrieved":
            if not file or not Path(file).is_file():
                raise NotAllowed("'retrieved' needs the downloaded file")
            _move(db, item, to, (actor or "").strip() or "unknown", note,
                  file_path=str(file), sha256=sha256(file), retrieved_at=stamp)
        elif to == "verified":
            actor = _person(actor, to)
            if not note:
                raise NotAllowed("'verified' needs a note saying what was checked")
            if not config.relocated(item["file_path"]).is_file() or sha256(config.relocated(item["file_path"])) != item["sha256"]:
                raise NotAllowed("the file has changed or gone since it was retrieved")
            from . import verify
            checked = verify.latest(db, item["item_id"])
            if checked is None:
                raise NotAllowed("run the Verifier first (python -m lexsentinel verify <item>)")
            if checked["outcome"] == "fail":
                raise NotAllowed(f"the Verifier failed this file: {', '.join(k for k, v in checked['checks'].items() if not v['ok'])}")
            _move(db, item, to, actor, note, verified_by=actor, verification=note, verified_at=stamp)
        elif to == "staged":
            if not file or not Path(file).exists():
                raise NotAllowed("'staged' needs the folder or file prepared for ingestion")
            _move(db, item, to, (actor or "").strip() or "unknown", note, staged_path=str(file))
        else:                                                # ingested: only what the library itself shows
            held = db.execute("SELECT a.library_doc FROM lexsentinel_gaps g JOIN lexsentinel_authorities a USING(authority_id) "
                              "WHERE g.gap_id=? AND a.status='available'", (item["gap_id"],)).fetchone()
            if held is None:
                held = db.execute("SELECT closed_reason FROM lexsentinel_gaps WHERE gap_id=? AND state='closed' "
                                  "AND closed_reason LIKE 'now in the library%'", (item["gap_id"],)).fetchone()
            if held is None:
                raise NotAllowed("the library does not hold this document yet: run the library's own ingestion "
                                 "(queue ingest), then 'lexsentinel resolve'. LexSentinel never ingests by itself")
            if not after["ok"]:
                raise NotAllowed(f"post-ingestion check failed: {after}. The file is not (yet) searchable in the library")
            _move(db, item, to, (actor or "").strip() or "lexsentinel", note, ingested_at=stamp, ingested_doc=held[0])


def reject(db, item_id, actor, reason):
    item = _item(db, item_id)
    actor = _person(actor, "reject")
    if item["stage"] in ("approved", "ingested", "rejected"):
        raise NotAllowed(f"an item at '{item['stage']}' can no longer be rejected")
    if not reason:
        raise NotAllowed("a rejection needs a reason")
    with db:
        db.execute("UPDATE lexsentinel_collection SET stage='rejected', rejected_reason=?, updated_at=? WHERE item_id=?",
                   (reason, store.now(), item_id))
        store.record(db, "collection", item_id, "stage", item["stage"], "rejected", actor=actor, note=reason)


def dismiss(db, gap, actor, reason):
    """A person says a gap is not real (for example a misread name). It stays dismissed on later runs."""
    actor = _person(actor, "dismiss")
    row = db.execute("SELECT state FROM lexsentinel_gaps WHERE gap_id=?", (gap,)).fetchone()
    if row is None:
        raise NotAllowed("no such gap")
    if not reason:
        raise NotAllowed("dismissing a gap needs a reason")
    with db:
        db.execute("UPDATE lexsentinel_gaps SET state='dismissed', closed_reason=?, updated_at=? WHERE gap_id=?",
                   (reason, store.now(), gap))
        store.record(db, "gap", gap, "state", row["state"], "dismissed", actor=actor, note=reason)


def items(db, stage=None):
    sql = ("SELECT c.*, g.title, g.kind FROM lexsentinel_collection c JOIN lexsentinel_gaps g USING(gap_id) "
           + ("WHERE c.stage=? " if stage else "") + "ORDER BY c.updated_at DESC")
    return [dict(r) for r in db.execute(sql, (stage,) if stage else ())]

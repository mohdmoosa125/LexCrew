"""The Verifier: checks on a retrieved document before a person may sign it off as verified.

Deterministic only. It reads the file (never sends it anywhere) and records, for each check, what was found:

  source        the address is on the official list (source_policy.json)
  fingerprint   the file's sha256 equals the one recorded when it was retrieved
  readable      a real PDF with a text layer
  identity      the title / year / Act number found in the text match the gap it is meant to fill
  jurisdiction  "BE it enacted by Parliament" (central) or a State legislature, as printed
  dates         the assent date as printed ("[25th December, 2023.]"); commencement as printed. Never guessed:
                "on such date as the Central Government may, by notification" is recorded as exactly that
  duplicate     the library already holds a file with the same sha256

Outcome: "pass" (every blocking check passed), "fail" (a blocking check failed) or "needs a person" (identity unclear).
Blocking: source, fingerprint, readable, duplicate. A person still verifies (collection.advance 'verified'),
and that step now requires a Verifier record that is not "fail". The model is never asked to certify anything.

    python -m lexsentinel verify <item>
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import collection, config, normalize, store

ACT_NUMBER = re.compile(r"ACT\s+N[Oo]\.?\s*(\d{1,4})\s+OF\s+((?:18|19|20)\d\d)")
ASSENT = re.compile(r"\[\s*(\d{1,2})(?:st|nd|rd|th)?\s+([A-Z][a-z]+),?\s+((?:18|19|20)\d\d)\s*\.?\s*\]")
CENTRAL = re.compile(r"BE\s+it\s+enacted\s+by\s+Parliament", re.I)
STATE = re.compile(r"BE\s+it\s+enacted\s+by\s+the\s+Legislature\s+of\s+the\s+State\s+of\s+([A-Z][A-Za-z ]+?)\s+in\b", re.I)
OLD_FORMULA = re.compile(r"It\s+is\s+hereby\s+enacted\s+as\s+follows", re.I)     # Acts of the Indian Legislature before 1950
WHOLE_OF_INDIA = re.compile(r"extends?\s+to\s+the\s+whole\s+of\s+India", re.I)
COMMENCE = re.compile(r"(?:shall\s+come|comes?)\s+into\s+force\s+([^.;]{3,200})", re.I)
BLOCKING = ("source", "fingerprint", "readable", "duplicate")
PAGES = 15


def _text(path):
    import pymupdf
    doc = pymupdf.open(path)
    try:
        return doc.page_count, "\n".join(doc[i].get_text() for i in range(min(PAGES, doc.page_count)))
    finally:
        doc.close()


def library_hashes(paths):
    hashes = {}
    file = Path(paths.acts_dir) / "documents" / "documents.jsonl"
    if file.is_file():
        for line in file.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            if d.get("sha256"):
                hashes[d["sha256"]] = d["source_file"]
    return hashes


def check(db, item_id, paths=None):
    """Run every check on one collection item; store and return the record."""
    paths = paths or config.Paths()
    item = db.execute("SELECT c.*, g.kind AS gap_kind, g.title AS gap_title, g.authority_id FROM lexsentinel_collection c "
                      "JOIN lexsentinel_gaps g USING(gap_id) WHERE c.item_id=?", (item_id,)).fetchone()
    if item is None:
        raise collection.NotAllowed("no such item")
    checks = {}

    def note(name, ok, found):
        checks[name] = {"ok": ok, "found": found}

    try:
        site, kind = collection.classify(item["url"] or "")
        note("source", kind == "official", f"{site}: {kind}")
    except collection.NotAllowed as refused:
        note("source", False, str(refused))
    path = config.relocated(item["file_path"]) if item["file_path"] else Path("")
    if not path.is_file():
        note("fingerprint", False, "the retrieved file is not there")
    else:
        now_hash = collection.sha256(path)
        note("fingerprint", now_hash == item["sha256"], f"sha256 {now_hash}")
        held = library_hashes(paths).get(now_hash)
        note("duplicate", held is None, f"the library already holds this exact file: {held}" if held else "not in the library")
        try:
            pages, text = _text(path)
            note("readable", pages > 0 and len(text.strip()) > 500, f"{pages} pages, {len(text)} characters of text in the first {PAGES}")
        except Exception as error:                            # not a PDF, damaged, encrypted
            pages, text = 0, ""
            note("readable", False, f"not a readable PDF: {error!r}"[:200])
        flat = " ".join(text.split())
        number = ACT_NUMBER.search(flat)
        assent = ASSENT.search(flat)
        central, state = CENTRAL.search(flat), STATE.search(flat)
        old_central = not (central or state) and OLD_FORMULA.search(flat) and WHOLE_OF_INDIA.search(flat)
        commence = COMMENCE.search(flat)
        note("jurisdiction", bool(central or state or old_central),
             "central (enacted by Parliament)" if central else f"State of {state.group(1).strip()}" if state else
             "central: enacted before 1950 ('It is hereby enacted as follows') and extends to the whole of India" if old_central
             else "not stated in the text read")
        note("dates", bool(assent), {"assent": " ".join(assent.groups()) if assent else None,
                                      "commencement_as_printed": " ".join(commence.group(1).split()) if commence else None})
        lib = config.pattern_library() if item["gap_kind"] != "case" else None
        if item["gap_kind"] == "case":
            sides = normalize.title_sides(item["gap_title"].split(",")[0])
            head = flat[:3000].upper()
            found = sides and all(any(w in head for w in side[0][:2]) for side in sides)
            note("identity", bool(found), "both parties' names appear on the first pages" if found else "party names not found on the first pages")
        else:
            want_year = normalize.year_of(item["gap_title"] or "")
            want = normalize.hint_words(lib, normalize.YEAR_END.sub("", item["gap_title"] or ""))
            have = normalize.hint_words(lib, flat[:4000])
            same_year = bool(number) and want_year is not None and int(number.group(2)) == want_year
            words_found = bool(want) and want <= have
            note("identity", same_year and words_found,
                 {"act_number": f"{number.group(1)} of {number.group(2)}" if number else None,
                  "title_words_found": words_found, "year_matches": same_year})
    failed = [name for name in BLOCKING if name in checks and not checks[name]["ok"]]
    outcome = "fail" if failed or "readable" not in checks else ("pass" if checks.get("identity", {}).get("ok") else "needs a person")
    record = {"item": item_id, "outcome": outcome, "failed": failed, "checks": checks, "at": store.now()}
    with db:
        db.execute("INSERT INTO lexsentinel_verifications(item_id, at, outcome, checks) VALUES(?,?,?,?)",
                   (item_id, record["at"], outcome, json.dumps(checks, ensure_ascii=False)))
        store.record(db, "collection", item_id, "verifier", None, outcome, actor="verifier",
                     note=", ".join(failed) or "all blocking checks passed")
    return record


def latest(db, item_id):
    row = db.execute("SELECT outcome, checks, at FROM lexsentinel_verifications WHERE item_id=? ORDER BY id DESC LIMIT 1",
                     (item_id,)).fetchone()
    return None if row is None else {"outcome": row[0], "checks": json.loads(row[1]), "at": row[2]}

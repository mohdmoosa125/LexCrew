"""The Time Machine's dated texts of an Act: which words a section had on a given date, from official copies only.

A version is an official copy of an Act that prints the date its text is current to ("As on 31st October, 2023").
LexSentinel keeps a pointer to it, never the text:

  lexsentinel_act_versions   Act, the printed "as on" date, the file, its sha256, the source address and class, how its
                             provenance was checked; kept exactly as registered (no update, no delete, no replace)

Rules:
  * A version's date is the one PRINTED on it. No printed date: not registered (a date is never guessed).
  * Only an official address (source_policy.json) or the library's own copy can be registered. A copy from elsewhere
    is refused. A copy that is not the library's own is registered on automatic checks only and is shown as
    "not yet confirmed by a person" until a person confirms it (timeline version-confirm; a model cannot).
  * The text is read from the original file when asked, after its sha256 is checked. If the file has changed, an
    identical copy recorded at registration, or git's copy of the bytes, is used; otherwise the version is reported
    as unavailable, never replaced by another text.
  * A section's text is "exact on a date" only when no amendment of it took effect between that date and the
    version's date. Amendments come from the footnotes the official copies print ("Ins. by Act 10 of 2025, s. 6
    (w.e.f. 9-4-2025)"). If no held version is exact, the answer says so and names the amendments in between:
    LexSentinel never assembles a text no source printed.

Reading: the library's own copy is read from the library's own parse (data_v2/provisions). Another copy is read with
the library's own extractor (footnotes and page furniture removed); sections are then found by their numbers, which
also handles the older layout with the heading in the margin ("Definitions." beside "2."). The library's parser does
not read that layout, and it is not changed here.

    python -m lexsentinel timeline version-add <pdf> --act "<Act>" [--url <official address>] --by <name>
    python -m lexsentinel timeline versions "<Act>"
    python -m lexsentinel law-text "<Act>" <section> <YYYY-MM-DD>
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from . import collection, config, normalize, store
from .collection import NotAllowed

AS_ON = re.compile(r"As\s+on\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?([A-Z][a-z]+),?\s+((?:19|20)\d\d)", re.I)
ACT_NUMBER = re.compile(r"(?:ACT\s+N[Oo]\.?|\(\s*No\.)\s*(\d{1,4})\s+(?:OF|of)\s+((?:18|19|20)\d\d)")
KINDS = r"(?:Ins\.|Subs\.|Omitted|Added|Rep\.|Renumbered|Re-numbered|Cl\.|Clause|The\s+words|Proviso)"
FOOTNOTE = re.compile(rf"(?:^|\s)(?P<n>\d{{1,2}})\.\s+(?P<kind>{KINDS})\s*(?P<body>.{{0,400}}?)(?=\s\d{{1,2}}\.\s+{KINDS}|\sIndiaCode|$)")
WEF = re.compile(r"w\.\s*e\.\s*f\.\s*(\d{1,2})[-./](\d{1,2})[-./]((?:19|20)\d\d)")
AMENDING = re.compile(r"Act\s+(\d{1,3})\s+of\s+((?:18|19|20)\d\d)")
SECTION_HEAD = re.compile(r"^\s*\[?(\d{1,3}[A-Z]{0,3})\.(?:\s|$|—)")
SCHEDULE = re.compile(r"^\s*THE\s+(?:[A-Z]+\s+)?SCHEDULE\b")
ENACTED = re.compile(r"BE\s+it\s+enacted|hereby\s+enacted", re.I)


# --------------------------------------------------------------------------- reading an official copy
def _raw_pages(path):
    import pymupdf
    with pymupdf.open(path) as doc:
        return [" ".join(doc[i].get_text().split()) for i in range(doc.page_count)]


def english(text):
    letters = "".join((text or "").split())
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) >= 0.9


def printed_as_on(pages):
    for text in pages[:4]:
        found = AS_ON.search(text)
        if found:
            from .timemachine import _date
            on = _date(*found.groups())
            if on:
                return on, " ".join(found.group(0).split())
    return None, None


def amendment_notes(raw_pages, pages=None):
    """Amendment footnotes, page by page: what changed, by which Act, from when ("w.e.f." date or None)."""
    out, last_act = [], None
    for number, text in enumerate(raw_pages, 1):
        if pages is not None and number not in pages:
            continue
        for m in FOOTNOTE.finditer(text):
            body = m.group("body")
            act = AMENDING.search(body)
            if act:
                last_act = f"Act {act.group(1)} of {act.group(2)}"
            elif "ibid" not in body:
                continue
            wef = WEF.search(body)
            out.append({"page": number, "note": f"{m.group('n')}. {m.group('kind')} {body}".strip()[:300],
                        "kind": m.group("kind").rstrip("."), "by": f"Act {act.group(1)} of {act.group(2)}" if act else last_act,
                        "from": f"{wef.group(3)}-{int(wef.group(2)):02d}-{int(wef.group(1)):02d}" if wef else None})
    return out


def _library_documents(paths):
    file = Path(paths.acts_dir) / "documents" / "documents.jsonl"
    return {d["sha256"]: d for d in (json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()) if d.get("sha256")} \
        if file.is_file() else {}


def _extracted_pages(path):
    """The library's own extractor (footnotes and page furniture removed), English pages only: [(page, text)]."""
    config.use_law_project(config.Paths())
    from legal_rag.ingest import extract
    from legal_rag.ingest.layout import Layout
    from legal_rag.shared.config import load_hierarchy_schema, load_settings
    settings = load_settings(config.LAW_PROJECT)
    records = extract.extract_document(Path(path), Layout(load_hierarchy_schema(settings.config_dir)))
    return [(r.page, r.text) for r in records if english(r.text)]


def _number(label):
    m = re.match(r"(\d+)([A-Z]*)", label.upper())
    return (int(m.group(1)), m.group(2)) if m else (0, "")


def _heading_start(lines, i):
    """Where the margin heading of the section numbered at line i begins: up to five short lines just before the number
    ("Short title, extent / and / commencement.", "Constitution of / sub-committees"), after the end of the previous
    section or a chapter title. Without such lines, the section has no margin heading."""
    k = i
    while k - 1 >= 0 and i - (k - 1) <= 5:
        prev = lines[k - 1][1].strip()
        if not prev or len(prev) > 45 or prev.isupper() or prev.startswith("(") or prev[-1] in ";:—,]":
            break
        if prev.endswith(".") and k != i:                     # the end of the previous section
            break
        k -= 1
    if k == i:
        return i
    before = lines[k - 1][1].strip() if k > 0 else "."
    return k if before.endswith((".", ":", "—")) or before.isupper() else i


def find_section(pages, section):
    """Section `section` in an Act's English pages: heading, text and pages, or None if the text has no such section."""
    lines = [(p, line.rstrip()) for p, text in pages for line in text.splitlines() if line.strip()]
    body = next((i for i, (_, line) in enumerate(lines) if ENACTED.search(line)), 0)
    end = next((i for i in range(body, len(lines)) if SCHEDULE.match(lines[i][1])), len(lines))
    want = _number(section)
    start = next((i for i in range(body, end) if (m := SECTION_HEAD.match(lines[i][1])) and m.group(1).upper() == section.upper()), None)
    if start is None:
        return None
    stop = end
    for j in range(start + 1, end):
        m = SECTION_HEAD.match(lines[j][1])
        if m and want < _number(m.group(1)) and _number(m.group(1))[0] <= want[0] + 3:
            stop = _heading_start(lines, j)
            break
    while stop - 1 > start and (lines[stop - 1][1].strip().isupper() or re.match(r"\s*(?:CHAPTER|PART)\b", lines[stop - 1][1])):
        stop -= 1                                             # a chapter title printed before the next section
    head = _heading_start(lines, start)
    text = " ".join(line.strip() for _, line in lines[start:stop])
    text = re.sub(r"\s+(?=\((?:[a-z]{1,4}|\d{1,2}[A-Z]?|[ivxl]+)\)\s)", "\n", text)
    return {"heading": " ".join(line.strip() for _, line in lines[head:start]) or None, "text": text,
            "pages": sorted({p for p, _ in lines[head:stop]}), "reader": "LexSentinel version reader on the library's extractor"}


def _library_section(paths, source_file, section):
    rows = []
    with open(Path(paths.acts_dir) / "provisions" / "provisions.jsonl", encoding="utf-8") as handle:
        for line in handle:
            if source_file in line:
                r = json.loads(line)
                if r["source_file"] == source_file and (r.get("section_no") or "").upper() == section.upper():
                    rows.append(r)
    if not rows:
        return None
    return {"heading": rows[0].get("section_heading"), "text": "\n".join(r["text"] for r in rows),
            "pages": list(range(min(r["page_start"] for r in rows), max(r["page_end"] for r in rows) + 1)),
            "reader": "the library's own parse (data_v2/provisions)"}


# --------------------------------------------------------------------------- registering a version
def register(paths, pdf, act, by, url=None, note=None):
    with store.run_lock(paths, "register an Act version"):
        db = store.open_db(paths)
        try:
            return _register(db, paths, Path(pdf), act, by, url, note)
        finally:
            db.close()


def _register(db, paths, pdf, act, by, url, note):
    from . import candidate, timemachine
    if not pdf.is_file():
        raise NotAllowed(f"no file at {pdf}")
    digest = collection.sha256(pdf)
    library = _library_documents(paths).get(digest)
    raw = _raw_pages(pdf)
    if library:
        actor, source_class, site = (by or "lexsentinel").strip(), "library", None
        provenance = {"library_doc": library["source_file"], "obtained": (config.policy().get("library") or {}).get("acts_obtained"),
                      "footer": "IndiaCode" if any("IndiaCode" in t for t in raw[:3]) else None,
                      "same_bytes_elsewhere": [str(p) for p in (config.LAW_PROJECT / "Central laws" / library["source_file"],)
                                               if p.is_file() and p.resolve() != pdf.resolve() and collection.sha256(p) == digest]}
    else:
        if not url:
            raise NotAllowed("a copy that is not the library's own needs the official address it came from (--url)")
        site, source_class = collection.classify(url)
        if source_class != "official":
            raise NotAllowed(f"{site} is not on the official list: a version must come from an official source")
        actor = (by or "lexsentinel").strip()               # checks only: a person confirms it separately (confirm)
        record = candidate.archive_record(pdf)
        if record and record.get("row") and record["row"].get("sha256") and record["row"]["sha256"] != digest:
            raise NotAllowed("the archive's index records a different sha256 for this file: it is not the file that was downloaded")
        provenance = record or {"archive": None}
    as_on = (library or {}).get("classification_evidence", {}).get("as_on")
    on, printed = printed_as_on(raw)
    as_on = as_on or on
    if not as_on:
        raise NotAllowed("no 'As on <date>' is printed on this copy; LexSentinel does not guess a version's date")
    acts = timemachine.Acts(paths)
    key = acts.key(act)
    number = ACT_NUMBER.search(" ".join(raw[:25]))
    want_year = normalize.year_of(act)
    lib = config.pattern_library()
    want = normalize.hint_words(lib, normalize.YEAR_END.sub("", act))
    have = normalize.hint_words(lib, " ".join(t for t in raw[:25] if english(t)))
    if not (want and want <= have) or not number or int(number.group(2)) != want_year:
        raise NotAllowed(f"this file does not identify itself as {act}: title words found {bool(want and want <= have)}, "
                         f"Act number {number.group(0) if number else None}")
    stamp = store.now()
    with db:
        version = db.execute(
            "INSERT INTO lexsentinel_act_versions(act_key, act_title, act_number, text_as_on, as_printed, file_path, sha256, pages, "
            "source_url, source_site, source_class, provenance, library_doc, registered_by, registered_at, note) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (key, act, f"{number.group(1)} of {number.group(2)}", as_on, printed or f"as on {as_on} (library's reading)",
             str(pdf.resolve()), digest, len(raw), url, site, source_class, json.dumps(provenance, ensure_ascii=False),
             library["source_file"] if library else None, actor, stamp, note)).lastrowid
        store.record(db, "act_version", version, "registered", None, as_on, actor=actor,
                     note=f"{pdf.name} sha256 {digest[:16]}… {source_class}")
        added = 0
        for n in amendment_notes(raw):                       # amendment dates the copy prints, for the timeline
            added += db.execute("INSERT OR IGNORE INTO lexsentinel_law_events(act_key, act_title, event, on_date, as_printed, "
                                "other_key, other_title, source, evidence, recorded_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                (key, act, "amended", n["from"], n["note"], None, n["by"],
                                 f"version {version} p.{n['page']} {n['note'][:6]}", json.dumps({"kind": n["kind"]}), stamp)).rowcount
    return {"version": version, "act_key": key, "text_as_on": as_on, "as_printed": printed, "sha256": digest,
            "source_class": source_class, "registered_by": actor, "amendment_events_added": added}


def confirm(paths, version_id, by, note=None):
    """A person confirms a registered version (that it is the official text it claims to be). History only: the
    version itself never changes."""
    actor = collection._person(by, "confirm an Act version")
    db = store.open_db(paths)
    try:
        if db.execute("SELECT 1 FROM lexsentinel_act_versions WHERE version_id=?", (version_id,)).fetchone() is None:
            raise NotAllowed("no such version")
        with db:
            store.record(db, "act_version", version_id, "confirmed", None, actor, actor=actor, note=note)
    finally:
        db.close()
    return {"version": version_id, "confirmed_by": actor}


def confirmed_by(db, version_id):
    row = db.execute("SELECT actor FROM lexsentinel_history WHERE entity='act_version' AND entity_id=? AND field='confirmed' "
                     "ORDER BY id DESC LIMIT 1", (str(version_id),)).fetchone()
    return row[0] if row else None


def versions(db, key):
    rows = [dict(r) for r in db.execute("SELECT * FROM lexsentinel_act_versions WHERE act_key=? ORDER BY text_as_on", (key,))]
    for r in rows:
        r["confirmed_by"] = r["registered_by"] if r["source_class"] == "library" else confirmed_by(db, r["version_id"])
    return rows


# --------------------------------------------------------------------------- reading a section on a date
def _file_for(version):
    """A path holding exactly the registered bytes, and how it was found; (None, why) if they are gone."""
    path = config.relocated(version["file_path"])     # recorded before the move into library/
    if path.is_file() and collection.sha256(path) == version["sha256"]:
        return path, "the registered file (sha256 checked)"
    provenance = json.loads(version["provenance"] or "{}")
    for other in provenance.get("same_bytes_elsewhere") or []:
        if Path(other).is_file() and collection.sha256(other) == version["sha256"]:
            return Path(other), f"an identical copy recorded at registration: {other}"
    git = provenance.get("git") or {}
    if git.get("blob") and provenance.get("archive"):
        try:
            data = subprocess.run(["git", "-C", str(config.relocated(provenance["archive"])), "cat-file", "blob", git["blob"]],
                                  capture_output=True, timeout=120).stdout
        except (OSError, subprocess.SubprocessError):
            data = b""
        if data and hashlib.sha256(data).hexdigest() == version["sha256"]:
            out = Path(tempfile.gettempdir()) / f"lexsentinel-version-{version['sha256'][:16]}.pdf"
            out.write_bytes(data)
            return out, f"git's copy of the registered bytes (blob {git['blob']})"
    return None, "the registered bytes are no longer available: this version cannot be shown"


def _read(version, path, section, paths):
    if version["library_doc"] and _library_documents(paths).get(version["sha256"], {}).get("source_file") == version["library_doc"]:
        found = _library_section(paths, version["library_doc"], section)
    else:
        found = find_section(_extracted_pages(path), section)
    return found


def _conflicts(events, when, as_on):
    """Amendments of the section that took effect between the date asked and the version's date."""
    lo, hi = sorted((when, as_on))
    out = []
    for e in events:
        if e["from"]:
            if lo < e["from"] <= hi:
                out.append(e)
        elif e["by"] and f"{e['by'][-4:]}-01-01" <= hi and e["printed_by"] > lo:
            out.append(e)                                     # date not printed: between its Act's year and the copy printing it
    return out


def text_at(act, section, on, paths=None):
    from . import timemachine
    paths = paths or config.Paths()
    when = datetime.strptime(on, "%Y-%m-%d").date().isoformat()
    key = timemachine.Acts(paths).key(act)
    db = store.open_db(paths)
    try:
        held = versions(db, key)
        assent = db.execute("SELECT MIN(on_date) FROM lexsentinel_law_events WHERE act_key=? AND event='assented'", (key,)).fetchone()[0]
    finally:
        db.close()
    answer = {"question": {"act": act, "section": section, "date": when}, "versions_held": len(held)}
    if not held:
        return {**answer, "answer": "no dated version of this Act is registered (timeline version-add)"}
    if assent and when < assent:
        return {**answer, "answer": f"the Act was not yet passed on {when} (assent {assent})"}
    readings, events = [], {}
    for v in held:
        path, how = _file_for(v)
        reading = {"version": v["version_id"], "text_as_on": v["text_as_on"], "as_printed": v["as_printed"],
                   "source": v["source_url"] or f"library copy {v['library_doc']}", "source_class": v["source_class"],
                   "sha256": v["sha256"], "read_from": how, "available": path is not None,
                   "confirmed_by_person": v["confirmed_by"] if v["source_class"] != "library" else "the library's own copy"}
        if path is not None:
            found = _read(v, path, section, paths)
            reading["section"] = found
            if found:
                for e in amendment_notes(_raw_pages(path), set(found["pages"])):
                    seen = events.setdefault((e["by"], e["from"], e["kind"], e["note"][:40]), {**e, "printed_by": v["text_as_on"]})
                    seen["printed_by"] = min(seen["printed_by"], v["text_as_on"])
        readings.append(reading)
    events = sorted(events.values(), key=lambda e: e["from"] or "9999")
    exact = []
    for r in readings:
        if r["available"]:
            r["amendments_in_between"] = _conflicts(events, when, r["text_as_on"])
            if not r["amendments_in_between"]:
                exact.append(r)
    chosen = min(exact, key=lambda r: abs((datetime.fromisoformat(r["text_as_on"]) - datetime.fromisoformat(when)).days), default=None)
    notes = []
    if chosen is None:
        notes.append(f"no registered version gives section {section} exactly as it stood on {when}: amendments took effect in "
                     "between (see amendments); LexSentinel does not assemble a text that no source printed")
    else:
        newest = max(r["text_as_on"] for r in readings)
        if when > newest:
            notes.append(f"exact as far as the registered copies show; changes after {newest} (the newest copy) are not known")
        elif when != chosen["text_as_on"]:
            notes.append(f"no amendment printed in the registered copies took effect on this section's pages between "
                         f"{min(when, chosen['text_as_on'])} and {max(when, chosen['text_as_on'])}")
        if not chosen["confirmed_by_person"]:
            notes.append("this copy passed the automatic checks but has not yet been confirmed by a person "
                         "(timeline version-confirm)")
        if not chosen.get("section"):
            inserted = [e for e in events if e["kind"] == "Ins" and e["from"] and e["from"] > when]
            notes.append(f"section {section} is not in the text as on {chosen['text_as_on']}"
                         + (f"; it was inserted by {inserted[0]['by']} with effect from {inserted[0]['from']}" if inserted else ""))
    return {**answer, "exact_on_date": chosen is not None, "applies": chosen, "notes": notes,
            "amendments": events, "other_versions": [{k: r.get(k) for k in ("version", "text_as_on", "source", "available",
                                                                            "amendments_in_between")}
                                                     for r in readings if r is not chosen]}

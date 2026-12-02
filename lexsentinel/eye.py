"""The Eye: notice new and changed law at official sources. Discovery only.

It reads what an adapter observed, compares each document with the library, and records the result in
lexsentinel_source_items (with every change in lexsentinel_history). It never downloads into the library,
never changes a library document and never rebuilds an index. A person reviews each finding.

Classes:
  new                       the source has it; the library holds no document with that title and year
  potential_amendment       the library holds it, but the source changed it after the library's copy was taken,
                            or its file / date / size differs from what was seen before
  unchanged                 the library holds it and nothing suggests a change
  possible_duplicate        the source shows two entries that look like the same Act
  uncertain_identity        title or year could not be read, so it cannot be compared
  source_retrieval_failure  a page or the source could not be read (recorded per page)

    python -m lexsentinel eye scan --source indiacode --snapshots <folder>    read pages a person saved
    python -m lexsentinel eye report                                          what was found
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from . import config, normalize, store
from .config import log
from .sources import ADAPTERS
from .sources.base import LiveTransport, NotPermitted, RetrievalFailed, SnapshotTransport, http_get

CLASSES = ("new", "potential_amendment", "unchanged", "possible_duplicate", "uncertain_identity", "source_retrieval_failure")
CHANGE_FIELDS = ("updated", "file_name", "file_size", "sha256", "published", "act_number")


def parse_date(text: str | None) -> date | None:
    for shape in ("%d-%m-%Y", "%b %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime((text or "").strip(), shape).date()
        except ValueError:
            continue
    return None


class Library:
    """The Acts the library holds, by significant title words and year (read from data_v2, read-only)."""

    def __init__(self, paths):
        self.paths, self.by_cnr, self._texts = paths, None, {}
        config.use_law_project(paths)
        self.lib = config.pattern_library()
        self.acts, self.names = {}, defaultdict(list)
        recorded = (config.policy().get("library") or {}).get("acts_obtained")   # a checked fact, with its source
        manifest = json.loads((Path(paths.acts_dir) / "manifest.json").read_text(encoding="utf-8"))
        self.copy_date = parse_date(recorded) or parse_date(manifest.get("corpus_snapshot"))   # when the copies were taken
        self.by_year = defaultdict(list)
        for line in (Path(paths.acts_dir) / "documents" / "documents.jsonl").read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            words = normalize.title_words(self.lib, d.get("act_title") or "")
            entry = {"doc": f"act:{d['source_file']}", "title": d.get("act_title"), "year": d.get("act_year"), "sha256": d.get("sha256"),
                     "file": d["source_file"], "as_on": (d.get("classification_evidence") or {}).get("as_on")}
            self.acts[(words, d.get("act_year"))] = entry
            self.names[words].append(entry)
            self.by_year[d.get("act_year")].append((words, entry))

    def near(self, words, year):
        """Library Acts of the same year whose titles share most significant words (another spelling of the title)."""
        out = []
        for other, entry in self.by_year.get(year, []):
            alike = sum(1 for w in words if any(normalize.same_word(w.upper(), o.upper()) for o in other))
            shared = alike / max(len(words), len(other), 1)        # "vehicle" is "vehicles"
            if shared >= 0.6:
                out.append(entry)
        return out

    def judgment(self, obs):
        """A judgment the source shows, against the library's judgments (read-only): by CNR, then neutral citation + names."""
        self._load_cases()
        if not obs.get("title") or not obs.get("enacted"):
            return "uncertain_identity", None, ["the title or decision date could not be read"]
        cnr = (obs.get("evidence") or {}).get("cnr")
        if cnr and cnr in self.by_cnr:
            return "unchanged", self.by_cnr[cnr], ["the library holds a judgment with this CNR"]
        neutral = obs.get("act_number")
        held = self.by_neutral.get(neutral or "", [])
        sides = normalize.title_sides(obs["title"])
        same = [case_id for case_id, title in held if sides and normalize.title_sides(title) and
                normalize.agree(sides, normalize.title_sides(title), loose=True)]
        if same:
            return "unchanged", same[0], [f"the library holds {neutral} with the same parties"]
        if held:
            return "possible_duplicate", None, [f"the library gives {neutral} to a different judgment: {held[0][1]} "
                                                "(see NEUTRAL_CITATION_CONFLICTS.md)"]
        return "new", None, ["no library judgment has this CNR or neutral citation"]

    def _load_cases(self):
        if getattr(self, "by_cnr", None) is not None:
            return
        import sqlite3
        self.by_cnr, self.by_neutral = {}, defaultdict(list)
        db = sqlite3.connect(f"{Path(self.paths.judgments_db).resolve().as_uri()}?mode=ro", uri=True)
        try:
            for case_id, cnr, neutral, title in db.execute(
                    "SELECT case_id, json_extract(data,'$.cnr'), json_extract(data,'$.neutral_citation'), "
                    "json_extract(data,'$.title') FROM cases"):
                if cnr:
                    self.by_cnr[cnr] = case_id
                if neutral:
                    self.by_neutral[neutral].append((case_id, title))
        finally:
            db.close()

    def words(self, title):
        return normalize.title_words(self.lib, normalize.YEAR_END.sub("", title or ""))

    def lists_amendment(self, entry, number, title=None):
        """How the library's copy shows this amending Act, or None. India Code copies name it in the list of amending
        Acts ("(10 of 2025)") or in footnotes ("Ins. by Act 10 of 2025"); the list also prints its title. The whole
        original PDF is read: the library's stored text has no footnotes."""
        text = self._texts.get(entry["file"])
        if text is None:
            import pymupdf
            try:
                with pymupdf.open(Path(self.paths.corpus_dir) / entry["file"]) as doc:
                    text = " ".join(" ".join(page.get_text() for page in doc).split())
            except Exception:
                text = ""
            self._texts[entry["file"]] = text
        if number:
            n, year = number.split(" of ")
            if f"({number})" in text or f"Act {n} of {year}" in text:
                return "by its number"
        name = " ".join((title or "").split()).removeprefix("The ").lower()
        return "by its title" if len(name) > 12 and name in text.lower() else None


def classify(obs, library, previous, twins):
    """(class, library document or None, reasons)."""
    if obs.get("kind") == "judgment":
        return library.judgment(obs)
    if not obs.get("title") or not obs.get("year"):
        return "uncertain_identity", None, ["the title or year could not be read"]
    words = library.words(obs["title"])
    held = library.acts.get((words, obs["year"]))
    amends = (obs.get("evidence") or {}).get("amends")
    if amends and not held:                                  # an amending Act: is the library's copy of the Act it amends current?
        target = library.acts.get((library.words(amends["title"]), amends["year"]))
        if target:
            when = parse_date(obs.get("published")) or parse_date(obs.get("enacted"))
            as_on = parse_date(target.get("as_on"))
            listed = library.lists_amendment(target, obs.get("act_number"), obs.get("title"))
            if listed or (as_on and when and as_on >= when):
                return "unchanged", target["doc"], [
                    f"amends {target['title']}; the library's copy is as on {as_on or 'an unprinted date'}"
                    + (f" and names this amending Act {listed}" if listed else ", after this Gazette")
                    + ": the change should already be in it"]
            if not obs.get("act_number"):                    # nothing to look for: not checked is not "out of date"
                return "uncertain_identity", target["doc"], [
                    f"amends {target['title']} (Gazette of {when or 'unknown date'}); the amending Act's number is not readable "
                    "in this Gazette copy and the library's copy does not name it by title: it could not be checked; "
                    "a person should look"]
            return "potential_amendment", target["doc"], [
                f"amends {target['title']} (Gazette of {when or 'unknown date'}); the library's copy is as on "
                f"{as_on or 'an unprinted date'} (obtained {library.copy_date}) and nowhere names Act {obs.get('act_number')}: "
                "the library may be out of date"]
    if twins:
        return "possible_duplicate", held and held["doc"], [f"the source also lists {', '.join(twins)} with the same title and year"]
    if not held:
        near = library.near(words, obs["year"])
        if near:
            return "uncertain_identity", near[0]["doc"], [f"the title is close to a library Act of the same year: {near[0]['title']} "
                                                          "(another spelling of the same Act?); a person should confirm"]
        older = [f"{e['title']}" for e in library.names.get(words, [])]
        why = ["no library document has this title and year"]
        if older:
            why.append(f"the library holds an Act of the same name from another year: {'; '.join(older[:3])}")
        return "new", None, why
    reasons = []
    if obs.get("sha256") and held.get("sha256"):
        if obs["sha256"] == held["sha256"]:
            return "unchanged", held["doc"], ["the official file is byte-identical to the library's copy"]
        if (obs.get("evidence") or {}).get("as_passed"):     # the Gazette prints an Act as passed; the library holds the
            return "unchanged", held["doc"], ["held: the Gazette copy is the Act as passed, the library's copy is a "
                                              "later consolidated text (a different edition, not a sign of change)"]
        reasons.append("the official file differs from the library's copy")
    updated = parse_date(obs.get("updated"))
    if updated and library.copy_date and updated > library.copy_date:
        reasons.append(f"the source updated it on {updated} (after the library's copy of {library.copy_date})")
    if previous:
        changed = [f for f in CHANGE_FIELDS if obs.get(f) and previous.get(f) and obs[f] != previous[f]]
        if changed:
            reasons.append("changed since last seen: " + ", ".join(f"{f} {previous[f]} -> {obs[f]}" for f in changed))
    if reasons:
        return "potential_amendment", held["doc"], reasons
    return "unchanged", held["doc"], ["held, and no sign of change"]


def _transport(adapter, snapshots, live_fetch):
    if snapshots:
        return SnapshotTransport(Path(snapshots))
    return LiveTransport(adapter.name, live_fetch or http_get)   # raises NotPermitted unless the policy allows it


def scan(paths, source="indiacode", snapshots=None, live_fetch=None, incremental=False):
    with store.run_lock(paths, f"eye {source}"):
        return _scan(paths, source, snapshots, live_fetch, incremental)


def _scan(paths, source="indiacode", snapshots=None, live_fetch=None, incremental=False):
    """Observe one source and record what is new or changed. Returns counts. Discovery only."""
    db = store.open_db(paths)
    last = db.execute("SELECT done_pages FROM lexsentinel_source_scans WHERE source=? AND outcome='finished' AND mode='live' "
                      "ORDER BY scan_id DESC LIMIT 1", (source,)).fetchone()
    adapter = ADAPTERS[source](previous_state=last[0] if last and not snapshots else None)
    stamp = store.now()
    scan_id = db.execute("INSERT INTO lexsentinel_source_scans(source, mode, started) VALUES(?,?,?)",
                         (source, "snapshots" if snapshots else "live", stamp)).lastrowid
    db.commit()
    counts = Counter()
    try:
        try:
            transport = _transport(adapter, snapshots, live_fetch)
            pages = None
            if incremental and snapshots:                    # skip pages already read unchanged in a finished scan
                last = db.execute("SELECT done_pages FROM lexsentinel_source_scans WHERE source=? AND outcome='finished' "
                                  "AND done_pages IS NOT NULL ORDER BY scan_id DESC LIMIT 1", (source,)).fetchone()
                done = json.loads(last[0]) if last else {}
                all_pages = transport.pages()
                pages = {n: hashlib.sha1(t.encode("utf-8")).hexdigest() for n, t in all_pages}
                fresh = [(n, t) for n, t in all_pages if done.get(n) != pages[n]]
                counts["pages_skipped_unchanged"] = len(all_pages) - len(fresh)
                transport.pages = lambda fresh=fresh: fresh
            elif snapshots:
                pages = {n: hashlib.sha1(t.encode("utf-8")).hexdigest() for n, t in transport.pages()}
            observations, problems = adapter.observe(transport)
        except (NotPermitted, RetrievalFailed) as refused:
            with db:
                _failure(db, source, f"source:{source}", str(refused), stamp)
                db.execute("UPDATE lexsentinel_source_scans SET finished=?, outcome=?, counts=? WHERE scan_id=?",
                           (store.now(), f"refused: {refused}"[:300], json.dumps({"source_retrieval_failure": 1}), scan_id))
            log.warning("event=eye_refused source=%s why=%s", source, refused)
            return {"outcome": "refused", "why": str(refused)}
        library = Library(paths)
        seen_title = defaultdict(list)
        for o in observations:
            if o.title and o.year and o.kind == "act":
                seen_title[(library.words(o.title), o.year)].append(o.item_id)
        with db:
            for page_problem in problems:
                _failure(db, source, "page:" + page_problem.split(":", 1)[0], page_problem, stamp)
                counts["source_retrieval_failure"] += 1
            for o in observations:
                obs = o.as_dict()
                row = db.execute("SELECT * FROM lexsentinel_source_items WHERE source=? AND item_id=?", (source, o.item_id)).fetchone()
                previous = dict(row) if row else None
                twins = [i for i in seen_title.get((library.words(o.title), o.year), []) if i != o.item_id] \
                    if o.title and o.year and o.kind == "act" else []
                kind, doc, why = classify(obs, library, previous, twins)
                counts[kind] += 1
                evidence = json.dumps({"why": why, **o.evidence}, ensure_ascii=False)
                if previous is None:
                    db.execute("INSERT INTO lexsentinel_source_items(source, item_id, kind, title, act_number, year, enacted, published, "
                               "updated, url, file_name, file_size, sha256, first_seen, last_seen, last_changed, classification, "
                               "library_doc, evidence) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                               (source, o.item_id, o.kind, o.title, o.act_number, o.year, o.enacted, o.published, o.updated,
                                o.url, o.file_name, o.file_size, o.sha256, stamp, stamp, stamp, kind, doc, evidence))
                    store.record(db, "source_item", f"{source}:{o.item_id}", "classification", None, kind, actor=f"eye:{source}",
                                 note="; ".join(why)[:300])
                    continue
                changed = {f: obs[f] for f in CHANGE_FIELDS + ("title", "url", "enacted", "year") if obs.get(f) and obs[f] != previous.get(f)}
                sets = {**{f: obs[f] for f in changed}, "last_seen": stamp, "classification": kind, "library_doc": doc,
                        "evidence": evidence}
                if changed:
                    sets["last_changed"] = stamp
                if kind != previous["classification"]:       # a new finding needs a fresh look; a person's earlier view stays in history
                    sets["review"] = "pending"
                    store.record(db, "source_item", f"{source}:{o.item_id}", "classification", previous["classification"], kind,
                                 actor=f"eye:{source}", note="; ".join(why)[:300])
                for f in changed:
                    if f in CHANGE_FIELDS and previous.get(f):
                        store.record(db, "source_item", f"{source}:{o.item_id}", f, previous[f], obs[f], actor=f"eye:{source}")
                db.execute(f"UPDATE lexsentinel_source_items SET {', '.join(f'{k}=?' for k in sets)} "   # column names are fixed above
                           "WHERE source=? AND item_id=?", (*sets.values(), source, o.item_id))
            counts["observed"] = len(observations)
            done = dict(pages or {}) if snapshots else (json.loads(adapter.file_state() or "{}"))
            if incremental:                                   # carry forward pages skipped this time
                last = db.execute("SELECT done_pages FROM lexsentinel_source_scans WHERE source=? AND outcome='finished' "
                                  "AND done_pages IS NOT NULL ORDER BY scan_id DESC LIMIT 1", (source,)).fetchone()
                done = {**(json.loads(last[0]) if last else {}), **done}
            db.execute("UPDATE lexsentinel_source_scans SET finished=?, outcome='finished', counts=?, done_pages=? WHERE scan_id=?",
                       (store.now(), json.dumps(dict(counts)), json.dumps(done), scan_id))
        log.info("event=eye_scan_done source=%s %s", source, json.dumps(dict(counts)))
        return {"outcome": "finished", **dict(counts)}
    except BaseException as error:
        db.rollback()
        db.execute("UPDATE lexsentinel_source_scans SET finished=?, outcome=? WHERE scan_id=?",
                   (store.now(), f"stopped: {error!r}"[:300], scan_id))
        db.commit()
        raise
    finally:
        db.close()


def due(paths, source):
    """Has the configured interval passed since the last finished scan of this source?"""
    every = float(((config.policy().get("sources") or {}).get(source) or {}).get("scan_every_days", 7))
    db = store.open_db(paths)
    try:
        last = db.execute("SELECT MAX(finished) FROM lexsentinel_source_scans WHERE source=? AND outcome='finished'",
                          (source,)).fetchone()[0]
    finally:
        db.close()
    return last is None or (datetime.now() - datetime.fromisoformat(last)).total_seconds() >= every * 86400


def _failure(db, source, item_id, message, stamp):
    db.execute("INSERT INTO lexsentinel_source_items(source, item_id, kind, first_seen, last_seen, last_changed, classification, evidence) "
               "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(source, item_id) DO UPDATE SET last_seen=excluded.last_seen, "
               "classification=excluded.classification, evidence=excluded.evidence",
               (source, item_id, "failure", stamp, stamp, stamp, "source_retrieval_failure", json.dumps({"why": [message]})))


def report(db, source=None, top=50):
    where, args = ("WHERE source=?", (source,)) if source else ("", ())
    rows = [dict(r) for r in db.execute(f"SELECT * FROM lexsentinel_source_items {where} ORDER BY "
                                        "CASE classification WHEN 'new' THEN 0 WHEN 'potential_amendment' THEN 1 "
                                        "WHEN 'possible_duplicate' THEN 2 WHEN 'uncertain_identity' THEN 3 "
                                        "WHEN 'source_retrieval_failure' THEN 4 ELSE 5 END, title", args)]
    counts = Counter(r["classification"] for r in rows)
    scans = [dict(r) for r in db.execute(f"SELECT scan_id, source, mode, started, finished, outcome, counts FROM lexsentinel_source_scans "
                                         f"{where} ORDER BY scan_id DESC LIMIT 5", args)]
    return {"counts": dict(counts), "items": rows[:top], "scans": scans}

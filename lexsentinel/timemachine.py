"""The Time Machine: which law applied on a given date.

A timeline of events per Act, each with the evidence it came from. Nothing is guessed; a date the source does not
give stays empty:
  assented     the date printed under the Act's number ("ACT NO. 45 OF 2023 [25th December, 2023.]")   library text
  commenced    the commencement clause as printed; a date only if it names one ("on the 1st day of April, 1974");
               "on such date as the Central Government may, by notification" is kept as wording, date unknown    library text
  commenced    dates in legal_facts.json "commencements" (each with its source)                                  recorded fact
  repealed_by  a repeal section of another Act ("(1) The Indian Penal Code is hereby repealed"), with whether the
               section saves things done under the old law ("Notwithstanding such repeal", "savings")           library text
Section maps (old section -> new section, relation, confidence) come from the IPC/CrPC/IEA/Income-tax mapping
table in C:/Legal RAG (read once, copied into lexsentinel_section_map with its source).

Kinds of date kept apart: assent, commencement, repeal (= the repealing Act's commencement). Publication in the
Gazette and amendment dates are not in the library's text; they come with the Eye's Gazette adapter (not built).

Historical versions are never overwritten: events are only added (a rebuild adds what is new; a changed reading is
a new row, the old one stays). The library itself keeps one copy per Act; an old Act and the Act replacing it are
both kept (IPC and BNS).

    python -m lexsentinel timeline build
    python -m lexsentinel law-at "Indian Penal Code" 302 2020-03-15
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from . import config, normalize, store

MAPPING = Path("C:/Legal RAG/Legal-Rag-ver_4/data/mappings/mapping.csv")   # read only; copied with its source
SHORT = {"ipc": "The Indian Penal Code, 1860", "bns": "The Bharatiya Nyaya Sanhita, 2023",
         "crpc": "The Code of Criminal Procedure, 1973", "bnss": "The Bharatiya Nagarik Suraksha Sanhita, 2023",
         "iea": "The Indian Evidence Act, 1872", "bsa": "The Bharatiya Sakshya Adhiniyam, 2023",
         "income-tax-act": "The Income-tax Act, 1961", "income-tax-act-2025": "The Income-tax Act, 2025"}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
ACT_NO = re.compile(r"ACT\s+N[Oo]\.?\s*(\d{1,4})\s+OF\s+((?:18|19|20)\d\d)")
ASSENT = re.compile(r"\[\s*(\d{1,2})(?:st|nd|rd|th)?\s+([A-Z][a-z]+),?\s+((?:18|19|20)\d\d)\s*\.?\s*\]")
COMMENCE = re.compile(r"(?:shall\s+come|comes?|came)\s+into\s+force\s+([^.;]{3,220})", re.I)
DATE_WORDS = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+day\s+of\s+([A-Z][a-z]+),?\s+((?:18|19|20)\d\d)")
# "The Code of Criminal Procedure, 1973 (2 of 1974) is hereby repealed": a name that ends in an Act word, or any name
# followed by its year or Act number
REPEALED = re.compile(r"(?:^|[\s(—–-])(?:the\s+)?(?:(?P<title>[A-Z][\w’'(),.\- ]{3,160}?(?:Act|Code|Ordinance|Regulation|Sanhita|Adhiniyam))"
                      r"(?:,?\s*(?P<year>(?:18|19|20)\d\d))?|(?P<title2>[A-Z][\w’'(),.\- ]{3,160}?),\s*(?P<year2>(?:18|19|20)\d\d))"
                      r"\s*(?:\((?P<no>\d{1,4}\s+of\s+(?:18|19|20)\d\d)\))?,?\s*(?:(?:is|are)\s+hereby\s+repealed|shall\s+stand\s+repealed)", re.I)
# "(1) The following enactments shall stand repealed on and from ..., namely:— (a) the Trade Unions Act, 1926 (16 of 1926);
#  ... and (c) the Industrial Disputes Act, 1947 (14 of 1947)."  (Industrial Relations Code, 2020, s.104)
REPEAL_LIST = re.compile(r"following\s+(?:enactments|Acts|laws|Codes)\b[^:]{0,250}?(?:are|is|shall\s+stand|stand)\s+(?:hereby\s+)?"
                         r"repealed[^:]{0,250}?:(?P<items>.{10,2500}?)(?=\(\d{1,2}[A-Z]?\)\s|$)", re.I)
REPEAL_ITEM = re.compile(r"\(\s*[a-z]{1,4}\s*\)\s*(?:the\s+)?(?P<title>[A-Z][\w’'(),.\- ]{3,160}?(?:Act|Code|Ordinance|Regulation|Sanhita|Adhiniyam))"
                         r",?\s*(?P<year>(?:18|19|20)\d\d)?\s*(?:\((?P<no>\d{1,4}\s+of\s+(?:18|19|20)\d\d)\))?")
SAVINGS = re.compile(r"notwithstanding\s+such\s+repeal|\bsavings?\b", re.I)
# India Code prints the commencement notification as a footnote to s.1: "on such date1 as the Central Government may ..."
#   "1. 21st day of November, 2025—vide Notification No. S.O. 5320(E), dated 21st November, 2025, see Gazette of India,
#    Extraordinary, Part II, sec. 3(ii)."      "1. 28th July, 2006 (ss. 2, 3, 4, 5, 6, 8, 10, 75, 77, 79), vide notification ..."
FOOTNOTE_MARK = re.compile(r"on\s+such\s+date\s?(\d{1,2})\s*,?\s+as\s+the", re.I)
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?([A-Z][a-z]+),?\s+((?:18|19|20)\d\d)"
FOOTNOTE_PAGES = 40                                         # long Acts print many pages of contents before s.1


def _date(day, month, year):
    try:
        return date(int(year), MONTHS[month.lower()], int(day)).isoformat()
    except (KeyError, ValueError):
        return None


def commencement_footnote(pdf, pages=FOOTNOTE_PAGES):
    """The commencement notification printed as a footnote to s.1 of an India Code copy, or None.

    Read from the original PDF (the library keeps text without footnotes). Returns the date, the notification and the
    footnote as printed; "partial" when the footnote names only some sections (other parts may have later dates)."""
    import pymupdf
    try:
        doc = pymupdf.open(pdf)
    except Exception:                                        # missing or damaged file: nothing is claimed
        return None
    try:
        for i in range(min(pages, doc.page_count)):
            flat = " ".join(doc[i].get_text().split())
            mark = FOOTNOTE_MARK.search(flat)
            if not mark:
                continue
            n = int(mark.group(1))
            start = re.compile(rf"(?:^|\s){n}\.\s*(?=\d{{1,2}}(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?[A-Z][a-z]+)").search(flat, mark.end())
            if not start:
                return None
            following = re.compile(rf"\s{n + 1}\.\s*(?=\d{{1,2}}(?:st|nd|rd|th)?\s|[A-Z][a-z]+\.?\s+by\s)").search(flat, start.end())
            block = flat[start.end(): following.start() if following else len(flat)]
            block = block.split(" IndiaCode")[0]
            entries = []
            for e in ENTRY.finditer(block):                  # one footnote may give several dates for different parts
                gazette = re.search(r"see\s+(Gazette\s+of\s+India.{0,60}?(?:\((?:i|ii|iii|iv)\)|$))", e.group("rest"))
                scope = " ".join(e.group("scope").strip(" —–-,").split())
                entries.append({"date": _date(*e.group(1, 2, 3)), "provisions": scope or None,
                                "notification": " ".join(e.group("ref").split()), "dated": _date(*e.group(6, 7, 8)),
                                "gazette": gazette.group(1).strip() if gazette else None})
            if not entries:
                return None
            partial = len(entries) > 1 or bool(re.search(r"\bss?\.\s*\d|\bsections?\b|\bprovisions?\b|\bChapter",
                                                          entries[0]["provisions"] or "", re.I))
            return {"entries": entries, "date": entries[0]["date"], "partial": partial,
                    "as_printed": f"{n}. {block}"[:600], "page": i + 1}
        return None
    finally:
        doc.close()


ENTRY = re.compile(rf"{_DAY}(?P<scope>.{{0,700}}?)\bvide\s+(?:the\s+)?(?:[Nn]otifn?\.?(?:ication)?\s+)?(?:[Nn]o\.?\s*)?"
                   rf"(?P<ref>[^,;]{{2,60}}?),?\s*dated\s+(?:the\s+)?{_DAY}(?P<rest>[^;]{{0,120}}?)(?=;|\.\s+\d{{1,2}}(?:st|nd|rd|th)?\s|$|\.\s*\*)")


class Acts:
    """Act identities: significant title words + year, the same way as the rest of LexSentinel."""

    def __init__(self, paths):
        config.use_law_project(paths)
        self.lib = config.pattern_library()
        self.paths = paths
        self.titles = {}
        listing = Path(paths.acts_dir) / "documents" / "documents.jsonl"
        for line in listing.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            if d.get("document_type") == "act" and d.get("act_title"):
                self.titles[d["source_file"]] = (self.key(d["act_title"], d.get("act_year")), d["act_title"])

    def key(self, title, year=None):
        year = year or normalize.year_of(title or "")
        return normalize.act_id(normalize.title_words(self.lib, normalize.YEAR_END.sub("", title or "")), year)

    def find(self, query):
        """Act keys a question names ("IPC", "Indian Penal Code", "the Code of Criminal Procedure, 1973")."""
        refs = self.lib.extract(query)
        titles = [t for r in refs for t in r.act_titles] or [r.act_hint for r in refs if r.act_hint]
        keys = [self.key(t) for t in titles] or [self.key(query)]
        held = {k: t for k, t in self.titles.values()}
        out = []
        for k in keys:
            if k.endswith("|"):                               # no year: every held Act with those words
                out += [h for h in held if h.rsplit("|", 1)[0] == k.rsplit("|", 1)[0]]
            else:
                out.append(k)
        return list(dict.fromkeys(out)), held


def build(paths=None):
    """Read the library's own text and record the events it shows; load the section maps. Adds, never overwrites."""
    paths = paths or config.Paths()
    with store.run_lock(paths, "timeline build"):
        return _build(paths)


def _build(paths):
    acts = Acts(paths)
    events, stamp = [], store.now()
    pages = defaultdict(list)
    page_file = Path(paths.acts_dir) / "pages" / "pages.jsonl"
    with (open(page_file, encoding="utf-8") if page_file.is_file() else open(__file__, encoding="utf-8")) as handle:
        for line in (handle if page_file.is_file() else ()):
            d = json.loads(line)
            if d["source_file"] in acts.titles and d.get("page", 99) <= 15:
                pages[d["source_file"]].append(d.get("text") or "")
    for source_file, texts in pages.items():
        key, title = acts.titles[source_file]
        flat = " ".join(" ".join(texts).split())
        number, assent = ACT_NO.search(flat), ASSENT.search(flat)
        if number and assent and int(number.group(2)) - 1 <= int(assent.group(3)) <= int(number.group(2)) + 1:
            events.append((key, title, "assented", _date(*assent.groups()), assent.group(0), None, None,
                           f"library:{source_file}", json.dumps({"act_number": f"{number.group(1)} of {number.group(2)}"})))
    chunk_file = _chunk_file(paths)
    by_notification = set()                                  # Acts whose s.1 leaves the date to a notification
    with open(chunk_file, encoding="utf-8") as handle:
        for line in handle:
            if "into force" not in line and "repealed" not in line:
                continue
            c = json.loads(line)
            if c["source_file"] not in acts.titles:
                continue
            key, title = acts.titles[c["source_file"]]
            text = " ".join(c["text"].split())
            where = f"library:{c['source_file']} s.{c.get('section_no')}"
            if c.get("section_no") == "1":
                m = COMMENCE.search(text)
                if m:
                    on = DATE_WORDS.search(m.group(1))
                    events.append((key, title, "commenced", _date(*on.groups()) if on else None, m.group(1)[:220],
                                   None, None, where, None))
                    if not on and re.search(r"such\s+date", m.group(1), re.I):
                        by_notification.add(c["source_file"])
            found = [(m["title"] or m["title2"], m["year"] or m["year2"], m["no"], m.group(0)) for m in REPEALED.finditer(text)]
            for listed in REPEAL_LIST.finditer(text):
                found += [(i["title"], i["year"], i["no"], f"{listed.group(0)[:120]} ... {i.group(0)}")
                          for i in REPEAL_ITEM.finditer(listed["items"])]
            for raw_title, given, number, printed in found:
                old_title = normalize.clean_hint(raw_title)
                old_year = int(given) if given else (int(number.split()[-1]) if number else None)
                if not old_year or old_title.lower() in ("this act", "the act", "said act"):
                    continue
                old_key = acts.key(old_title, old_year)
                if old_key == key:
                    continue
                saved = bool(SAVINGS.search(text))
                events.append((old_key, f"{old_title}, {old_year}", "repealed_by", None, " ".join(printed.split())[:220],
                               key, title, where, json.dumps({"savings_clause": saved})))
    for source_file in sorted(by_notification):              # the notification's date, from the footnote the library drops
        note = commencement_footnote(Path(paths.corpus_dir) / source_file)
        key, title = acts.titles[source_file]
        for entry in (note or {}).get("entries", []):
            if entry["date"]:
                events.append((key, title, "commenced", entry["date"], note["as_printed"], None, None,
                               f"library:{source_file} s.1 footnote (p.{note['page']})",
                               json.dumps({**entry, "partial": note["partial"]}, ensure_ascii=False)))
    for fact in json.loads((Path(__file__).with_name("legal_facts.json")).read_text(encoding="utf-8")).get("commencements", []):
        events.append((acts.key(fact["act"]), fact["act"], "commenced", fact["date"], fact.get("as_printed"), None, None,
                       f"fact: {fact['source']}", None))
    db = store.open_db(paths)
    counts = defaultdict(int)
    try:
        with db:
            for e in events:
                cur = db.execute("INSERT OR IGNORE INTO lexsentinel_law_events(act_key, act_title, event, on_date, as_printed, "
                                 "other_key, other_title, source, evidence, recorded_at) VALUES(?,?,?,?,?,?,?,?,?,?)", (*e, stamp))
                counts[e[2]] += cur.rowcount
            if MAPPING.is_file():
                rows = []
                with open(MAPPING, encoding="utf-8") as handle:
                    for r in csv.DictReader(handle):
                        old, new = SHORT.get(r["from_act"]), SHORT.get(r["to_act"])
                        if old and new and r["from_section"] and r["to_section"] and r["relation"] not in ("none", "official-none"):
                            rows.append((acts.key(old), r["from_section"].upper(), acts.key(new), r["to_section"].upper(),
                                         r["relation"], float(r["confidence_score"] or 0), f"{MAPPING} ({r['pair']})"))
                counts["section_map"] = sum(db.execute("INSERT OR IGNORE INTO lexsentinel_section_map VALUES(?,?,?,?,?,?,?)", r).rowcount
                                            for r in rows)
            store.record(db, "timeline", "build", "added", None, json.dumps(dict(counts)))
    finally:
        db.close()
    return dict(counts)


def _chunk_file(paths):
    """The chunk set the search index was built from (else the chatbot's active one)."""
    meta = Path(paths.acts_dir) / "indexes" / "full" / "index_meta.json"
    chunker = json.loads(meta.read_text(encoding="utf-8"))["chunker_hash"] if meta.is_file() else None
    if chunker is None:
        from .corpus import Acts as Reader
        chunker = Reader(paths).chunker_hash()
    return Path(paths.acts_dir) / "chunks" / chunker / "chunks.jsonl"


def _first(db, key, event):
    rows = db.execute("SELECT on_date, as_printed, source, other_key, other_title, evidence FROM lexsentinel_law_events "
                      "WHERE act_key=? AND event=? ORDER BY on_date IS NULL, on_date", (key, event)).fetchall()
    return [dict(zip(("date", "as_printed", "source", "other_key", "other_title", "evidence"), r)) for r in rows]


def law_at(query, section, on, paths=None):
    """Which Act (and section) applied on a date, how sure, and whether the library holds it."""
    paths = paths or config.Paths()
    when = datetime.strptime(on, "%Y-%m-%d").date().isoformat()
    acts = Acts(paths)
    keys, held = acts.find(query)
    db = store.open_db(paths)
    if not keys:                                             # an Act the library does not hold: look in the timeline
        words = acts.key(query).rsplit("|", 1)[0]
        keys = [r[0] for r in db.execute("SELECT DISTINCT act_key FROM lexsentinel_law_events WHERE act_key LIKE ? "
                                         "ORDER BY act_key DESC", (words + "|%",))]
    if not keys:
        db.close()
        return {"answer": "the question names no Act LexSentinel can identify"}
    try:
        key = keys[0]
        chain, notes = [key], []
        while True:                                          # follow repeal links forward in time
            repeals = _first(db, chain[-1], "repealed_by")
            if not repeals:
                break
            successor = repeals[0]["other_key"]
            starts = [e for e in _first(db, successor, "commenced") if e["date"]]
            if not starts:
                notes.append(f"{repeals[0]['other_title']} repeals it, but its commencement date is not known")
                break
            if when < starts[0]["date"]:
                notes.append(f"replaced by {repeals[0]['other_title']} only from {starts[0]['date']} ({starts[0]['source']})")
                break
            saved = json.loads(repeals[0]["evidence"] or "{}").get("savings_clause")
            notes.append(f"repealed by {repeals[0]['other_title']} from {starts[0]['date']} ({repeals[0]['source']})"
                         + ("; that section has a savings clause: matters begun under the old law may still be governed by it"
                            if saved else ""))
            chain.append(successor)
            if len(chain) > 5:
                break
        applies = chain[-1]
        started = [e for e in _first(db, applies, "commenced") if e["date"]]
        assented = _first(db, applies, "assented")
        named = {k: t for k, t in db.execute("SELECT act_key, act_title FROM lexsentinel_law_events WHERE act_key IN "
                                             f"({','.join('?' * len(chain))}) AND act_title IS NOT NULL", chain)}
        held = {**named, **held}
        parts = [e for e in started if json.loads(e["evidence"] or "{}").get("partial")]
        if parts:
            notes.append("brought into force in parts: " + "; ".join(
                f"{e['date']} ({(json.loads(e['evidence']).get('provisions') or 'some provisions')[:80]})" for e in parts[:4]))
        if started and when < started[0]["date"]:
            notes.append(f"not yet in force on {when}: commenced {started[0]['date']}")
        elif not started:
            notes.append("commencement date not recorded" + (f"; assented {assented[0]['date']}" if assented else ""))
        mapped = None
        if section and applies != key:
            row = db.execute("SELECT new_section, relation, confidence, source FROM lexsentinel_section_map WHERE old_key=? "
                             "AND old_section=? AND new_key=? ORDER BY confidence DESC LIMIT 1",
                             (key, str(section).upper(), applies)).fetchone()
            mapped = dict(zip(("section", "relation", "confidence", "source"), row)) if row else None
        return {"question": {"law": query, "section": section, "date": when},
                "applies": {"act": held.get(applies, applies), "held_by_library": applies in held,
                            "section": (mapped or {}).get("section") if applies != key else section},
                "section_map": mapped, "chain": [held.get(k, k) for k in chain], "notes": notes,
                "evidence": {"commenced": started[:1], "assented": assented[:1]}}
    finally:
        db.close()

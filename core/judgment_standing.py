"""Is a Supreme Court judgment still good law? What the library knows about each judgment's standing.

The chatbot uses this so that it never presents the rule of an overruled or changed judgment as current law:
a judgment marked "hide" is never relied on; one marked "caution" is used with a warning for the person.

Four sources, the strongest first:
 1. A person's decision (LexSentinel's `lexsentinel_precedent_status`, set by `python -m lexsentinel immune review`):
    overruled / reversed -> hide; partly_overruled / doubted -> caution; not_overruled -> cleared, nothing is said.
 2. `library/judgments/overruled.json`, the chatbot's own list of overruled judgments -> hide.
 3. LexSentinel's alerts (`lexsentinel_treatments`): later judgments that say "overruled", "not good law" or
    "modified" -> caution only, and only when the words are checked here, sentence by sentence (see `_verified`).
 4. The checked list of leading cases (`leading_judgments.jsonl`, field status_note) -> caution when a note
    describes a change (overruled, reversed by a statute, kept in abeyance, referred to a larger bench ...).

Reads only. The judgment database is opened read-only; the `lexsentinel` package is never imported. When a file or
table is missing, locked or broken, that source simply says nothing: these functions never raise.

    case_id_of("2017_9_529_543_EN.pdf") -> "sc:2017_9_529_543_EN"
    standing_of("sc:2017_9_529_543_EN") -> None or {"case_id", "title", "year", "action", "source", "said", "by", "note"}
    hidden()                            -> set of case ids never to rely on
"""
import json
import re
import sqlite3
import threading
import time
from pathlib import Path

_HOME = Path(__file__).resolve().parents[1]
DB = _HOME / "library" / "judgments" / "judgments.db"
OVERRULED = _HOME / "library" / "judgments" / "overruled.json"
CURATED = _HOME / "library" / "judgments" / "leading_judgments.jsonl"
PERSON_REFRESH = 60          # seconds: a person's decision takes effect within a minute, without a restart
RETRY_AFTER = 300            # seconds: a source that could not be read (database locked ...) is tried again

_lock = threading.Lock()
_static = None               # {case_id: standing} from sources 2-4, built once (again if a source failed)
_static_complete = False
_static_at = 0.0
_person = None               # {case_id: standing or "cleared"} from source 1
_person_at = 0.0
_load_seconds = None

_CASE_FILE = re.compile(r"((?:S_)?\d{4}_\d+_\d+_\d+_EN)(?:\.pdf)?$", re.I)


def case_id_of(source_file):
    """"2017_9_529_543_EN.pdf" -> "sc:2017_9_529_543_EN" (the id in judgments.db `cases.case_id`), else None."""
    try:
        name = re.split(r"[\\/]", str(source_file or "").strip())[-1]
        m = _CASE_FILE.fullmatch(name)
        if not m:
            return None
        core = m.group(1)
        return "sc:" + ("S_" + core[2:] if core[:2].upper() == "S_" else core)[:-3] + "_EN"
    except Exception:
        return None


def standing_of(case_id):
    """What is known about this judgment's standing, or None when nothing is (or a person cleared it)."""
    try:
        static, person = _data()
        if not case_id:
            return None
        decided = person.get(case_id)
        if decided == "cleared":
            return None
        if decided:
            return dict(decided)
        found = static.get(case_id)
        return dict(found, by=list(found["by"])) if found else None
    except Exception:
        return None


def hidden():
    """Case ids never to rely on: a person said overruled or reversed, or the chatbot's overruled list has them."""
    try:
        static, person = _data()
        out = {c for c, s in static.items() if s["action"] == "hide"}
        for c, s in person.items():
            if s == "cleared" or s["action"] != "hide":
                out.discard(c)
            else:
                out.add(c)
        return out
    except Exception:
        return set()


def load_seconds():
    """How long the first load took (None before it ran)."""
    return _load_seconds


def reset():
    """Forget everything loaded (tests, or after the library is rebuilt)."""
    global _static, _person, _person_at, _load_seconds, _static_complete, _static_at
    with _lock:
        _static, _person, _person_at, _load_seconds = None, None, 0.0, None
        _static_complete, _static_at = False, 0.0


def _data():
    global _static, _person, _person_at, _load_seconds
    global _static_complete, _static_at
    with _lock:
        if _static is None or (not _static_complete and time.monotonic() - _static_at >= RETRY_AFTER):
            started = time.perf_counter()
            _static, _static_complete = _safe(_build_static, ({}, False))
            _static_at = time.monotonic()
            _person, _person_at = _safe(_read_person, _person or {}), time.monotonic()
            _load_seconds = time.perf_counter() - started
        elif time.monotonic() - _person_at >= PERSON_REFRESH:
            _person, _person_at = _safe(_read_person, _person or {}), time.monotonic()
        return _static, _person


def _safe(fn, default):
    try:
        return fn()
    except Exception:
        return default


def _connect():
    if not Path(DB).exists():
        return None
    db = sqlite3.connect(f"{Path(DB).resolve().as_uri()}?mode=ro", uri=True, timeout=2, check_same_thread=False)
    db.execute("PRAGMA query_only = 1")
    return db


def _has(db, table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


# ------------------------------------------------------------------ names

_DROP = re.compile(r"\s*(?:,|&|\band\b)\s*(?:ors|others|anr|another|etc)\b\.?(?:\s*(?:etc)\.?)*", re.I)
_SMALL = {"of", "and", "the", "for", "in", "on", "at", "to", "by", "v", "vs", "&"}


def pretty(title):
    """ "RAJESH SHARMA AND OTHERS v. STATE OF U.P. AND ANOTHER" -> "Rajesh Sharma v. State of U.P." """
    t = " ".join(str(title or "").split())
    t = _DROP.sub("", t).strip(" ,")
    if not t:
        return ""
    letters = re.sub(r"\bv(?:s)?\.?(?=\s)", "", t)
    if letters.upper() != letters:                       # already mixed case: keep as written
        return t
    words = []
    for i, w in enumerate(t.split(" ")):
        low = w.lower()
        if low in ("v.", "vs.", "v", "vs"):
            words.append("v.")
        elif "." in w.strip(".") or re.fullmatch(r"[A-Z]\.?", w) or re.fullmatch(r"\(?[IVX]+\)?", w):
            words.append(w)                              # U.P., N.C.T., K.S., roman numerals
        elif i and low in _SMALL:
            words.append(low)
        else:
            words.append("-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")))
    return " ".join(words)


def _name(title, year):
    return f"{title} ({year})" if year else title


def _by_text(by):
    return "; ".join(f"{b['title']}, {b['year']}" if b.get("year") else b["title"] for b in by)


# ------------------------------------------------------------------ source 1: a person's decision

PERSON_ACTION = {"overruled": ("hide", "overruled"), "reversed": ("hide", "overruled"),
                 "partly_overruled": ("caution", "partly overruled"), "doubted": ("caution", "doubted")}


def _read_person():
    db = _connect()
    if db is None:
        return {}
    try:
        if not (_has(db, "lexsentinel_precedent_status") and _has(db, "lexsentinel_authorities")):
            return {}
        rows = db.execute("SELECT a.library_doc, p.status, p.decided_by, p.decided_at, p.note, a.year "
                          "FROM lexsentinel_precedent_status p JOIN lexsentinel_authorities a USING(authority_id) "
                          "WHERE a.library_doc LIKE 'sc:%'").fetchall()
        titles = _titles(db, {r[0] for r in rows})
        out = {}
        for case_id, status, by, at, note, year in rows:
            status = (status or "").strip().lower()
            if status == "not_overruled":
                out[case_id] = "cleared"
                continue
            if status not in PERSON_ACTION:
                continue
            action, said = PERSON_ACTION[status]
            title, cyear = titles.get(case_id, (case_id, year))
            text = f"{_name(title, cyear)}: a person reviewing the library marked it {said}"
            text += f" on {str(at)[:10]}" if at else ""
            text += f" ({' '.join(str(note).split())[:200]})." if note else "."
            out[case_id] = {"case_id": case_id, "title": title, "year": cyear, "action": action, "source": "person",
                            "said": said, "by": [], "note": text}
        return out
    finally:
        db.close()


def _titles(db, case_ids):
    """case_id -> (pretty title, year) for the given ids."""
    out = {}
    ids = [c for c in case_ids if c]
    for start in range(0, len(ids), 500):
        part = ids[start:start + 500]
        for case_id, year, data in db.execute(
                f"SELECT case_id, year, data FROM cases WHERE case_id IN ({','.join('?' * len(part))})", part):
            try:
                c = json.loads(data)
            except Exception:
                c = {}
            y = year or (c.get("date") or "")[:4] or None
            out[case_id] = (pretty(c.get("title")) or case_id, int(y) if str(y or "").isdigit() else None)
    known = _safe(_read_curated, {})                     # the checked list's own short names read better
    for case_id in ids:
        if known.get(case_id, {}).get("case_name") and case_id in out:
            out[case_id] = (known[case_id]["case_name"], out[case_id][1])
    return out


# ------------------------------------------------------------------ sources 2-4

def _build_static():
    """Sources 2-4. Returns (standings, complete): complete is False when a source could not be read (a locked
    database, say), so that the build is tried again after RETRY_AFTER seconds."""
    out, failed = {}, []

    def read(fn):
        try:
            return fn()
        except Exception:
            failed.append(fn)
            return {}

    curated = read(_read_curated)
    treatments = read(lambda: _read_treatments(curated))
    overruled = read(lambda: _read_overruled(curated))
    for source in (overruled, treatments):           # strongest first
        for case_id, s in source.items():
            out.setdefault(case_id, s)
    for case_id, row in curated.items():
        if case_id not in out and row.get("change"):
            out[case_id] = row["change"]
    return out, not failed


def _read_overruled(curated=None):
    if not Path(OVERRULED).exists():
        return {}
    data = json.loads(Path(OVERRULED).read_text(encoding="utf-8"))
    if isinstance(data, list):
        data = {c: {} for c in data}
    out = {}
    for case_id, info in data.items():
        info = info if isinstance(info, dict) else {}
        title = ((curated or {}).get(case_id) or {}).get("case_name") or pretty(info.get("title")) or case_id
        year = (info.get("date") or "")[:4]
        year = int(year) if year.isdigit() else None
        by = []
        for ev in info.get("evidence") or []:
            m = re.match(r"\s*(.+?) \((\d{4})-\d\d-\d\d\)", str(ev))
            if m and len(by) < 3:
                b = {"title": pretty(m.group(1)), "year": int(m.group(2))}
                if b not in by:
                    by.append(b)
        note = f"{_name(title, year)}: a later Supreme Court judgment overruled it"
        note += f" ({_by_text(by)})." if by else "."
        out[case_id] = {"case_id": case_id, "title": title, "year": year, "action": "hide",
                        "source": "overruled list", "said": "overruled", "by": by, "note": note}
    return out


# --- source 3: LexSentinel's alerts, each checked against the sentence that says it

TREATMENTS = ("overruled", "partly_overruled", "not_good_law", "modified")
SAID = {"overruled": "overruled", "partly_overruled": "partly overruled", "not_good_law": "not good law",
        "modified": "modified"}
STRENGTH = {"overruled": 4, "partly_overruled": 3, "modified": 2, "not_good_law": 1}
NEED_COURT = 2      # distinct later judgments whose own words were checked ... or 1 of them plus a checked headnote


def strong_enough(court, headnote):
    """Enough checked evidence for a caution: 2+ later judgments in the court's own words, or court's words plus a
    law-report headnote (of a different later judgment: LexSentinel keeps one place per judgment)."""
    return len(court) >= NEED_COURT or bool(court and headnote)

_VERB = re.compile(r"(?:partly\s+|impliedly\s+|expressly\s+)?over[-\s]?rul(?:ed|ing|es)\b|over-?\s?ruled"
                   r"|\bmodif(?:ied|ication|ications)\b"
                   r"|\b(?:is|was|are|were)\s+(?:no\s+longer|not)\s+(?:a\s+)?(?:good|correct|valid)\s+law"
                   r"|\b(?:does|did)\s+not\s+lay\s+down\s+(?:the\s+)?(?:correct|good)\s+law"
                   r"|\bper\s+incuriam\b", re.I)
_BAD_LAW = re.compile(r"good|correct|valid|incuriam|lay\s+down", re.I)
_RELATIVE = re.compile(r"\b(?:which|whereby|wherein|whereunder|in\s+which|by\s+which|where|who|this\s+court|"
                       r"the\s+court|bench|held|holding|that)\b", re.I)
_OTHER_CASE = re.compile(r"\bv\.|\bvs\.?(?=\s)|\bversus\b|\bcase\s+of\b|\bin\s+re\b", re.I)
_PASSIVE_END = re.compile(r"(?:\b(?:was|were|is|are|been|be|being|stands?|stood)|[-–—:])"
                          r"\s*(?:[a-z]+ly\s+|also\s+|thus\s+|since\s+|later\s+|subsequently\s+|now\s+){0,2}$", re.I)
_BOUNDARY = re.compile(r"(?:[a-z]{3,}|\))\.\s+(?:\d+(?:\.\d+)?\.?\s+)?[A-Z]")
WINDOW = 180


def _mentions(text, form_key, raw):
    """Where the cited judgment is named in this passage: (start, end) spans, by its citation numbers or raw words."""
    spans = []
    parts = (form_key or "").split("|")
    if len(parts) >= 6 and parts[2].isdigit():
        year, page = parts[2], parts[-2]
        if page.isdigit():
            pat = re.compile(rf"(?<!\d){year}(?!\d)[^;\n]{{0,30}}?(?<![\d-]){page}(?!\d)")
            spans += [m.span() for m in pat.finditer(text)]
    raw = " ".join(str(raw or "").split())
    if len(raw) >= 12:
        i = text.find(raw)
        while i >= 0:
            spans.append((i, i + len(raw)))
            i = text.find(raw, i + 1)
    return spans


_MAYBE = re.compile(r"(?:\b(?:to|can|could|should|may|might|would|will|must|shall|cannot)\s+(?:not\s+)?"
                    r"(?:be|have\s+been)\s+(?:\w+\s+)?|\bsought\s+)$", re.I)       # "fit to be overruled", "can be ..."
_INCURIAM_END = re.compile(r"\b(?:is|was|were|are|been|being|be|held|given|rendered|decided)\s+(?:to\s+be\s+|as\s+)?$",
                           re.I)
_ARGUED = re.compile(r"\b(?:contend\w*|submi\w*|argu\w*|urged|it\s+is\s+stated|it\s+was\s+stated|learned\s+counsel"
                     r"|learned\s+senior|plea|relied\s+(?:up)?on)\b", re.I)
_BLOCK_BETWEEN = re.compile(r"\bwhether\b|\bcase\b|\bif\b|\bargu|\bsubmi|\bcontend|\bplea\b", re.I)


def _patient(text, start, end):
    """The words (e.g. "overruled") when the sentence around this mention says that THIS judgment was overruled /
    modified / not good law, and not that it overruled another judgment or only might be overruled; else None."""
    if _ARGUED.search(text[max(0, start - 150):start]):
        return None                                              # a party's argument, not the court's finding
    for verb in _VERB.finditer(text, max(0, start - WINDOW), min(len(text), end + WINDOW)):
        v0, v1 = verb.span()
        word = verb.group(0)
        if _MAYBE.search(text[max(0, v0 - 40):v0]):
            continue                                             # "fit to be overruled", "can be overruled"
        if v0 >= end:                                            # "<target> ... was overruled"
            between = text[end:v0]
            if (len(between) > WINDOW or _BOUNDARY.search(text[max(end - 3, 0):v0 + 1])
                    or _OTHER_CASE.search(between) or _BLOCK_BETWEEN.search(between)):
                continue
            if re.search(r"\b(?:whereby|wherein|whereunder|in\s+which|by\s+which|where)\b", between, re.I):
                continue
            if re.search(r"incuriam", word, re.I):
                if len(between) <= 40 and _INCURIAM_END.search(between) and not _RELATIVE.search(between):
                    return word                                  # "<target> ... was per incuriam"
                continue
            if re.match(r"\s+by\b", text[v1:v1 + 6]) and not re.search(r"\b(?:this\s+court|held|holding|that)\b",
                                                                       between, re.I):
                return word                                      # "<target> was overruled by <later case>"
            if _RELATIVE.search(between):
                continue                                         # "<target>, which overruled ..."
            if _BAD_LAW.search(word) or _PASSIVE_END.search(between):
                return word                                      # "<target> is not good law" / "<target> - overruled"
        elif v1 <= start:                                        # "... overruled <target>"
            between = text[v1:start]
            if (len(between) > 120 or _BOUNDARY.search(text[max(v1 - 3, 0):start + 1])
                    or _OTHER_CASE.search(between) or re.search(r"\bwhether\b|\bif\b", between, re.I)):
                continue
            if re.match(r"\s*by\b", between, re.I) or (re.match(r"\s*in\b", between, re.I)
                                                        and not re.match(r"modification", word, re.I)):
                continue                                         # "... overruled by <target>": it did the overruling
            if _BAD_LAW.search(word):
                continue
            if re.search(r"\b(?:was|were|been|is|are)\s+(?:\w+\s+)?$", text[max(0, v0 - 25):v0], re.I):
                continue                                         # "X was overruled in <target>"
            return word
    return None


def _verified(db, location, form_key, raw):
    """Read the passage LexSentinel recorded and check that it says this. Returns "court", "headnote" or None."""
    loc = location or ""
    m = re.match(r"piece (\d+)", loc)
    if not m:
        return None
    row = db.execute("SELECT data FROM chunks WHERE id=?", (int(m.group(1)),)).fetchone()
    if not row:
        return None
    text = json.loads(row[0]).get("text") or ""
    word = next((w for w in (_patient(text, s, e) for s, e in _mentions(text, form_key, raw)) if w), None)
    if not word:
        return None
    headnote = "headnote" in loc or re.search(r"\bpara\s+None,\s+page\s+1\b", loc)
    return ("headnote" if headnote else "court"), _said_by_word(word)


_GENERIC_PARTY = {"STATE", "UNION", "COMMISSIONER", "COLLECTOR", "GOVERNMENT", "MUNICIPAL", "CORPORATION", "BOARD",
                  "SECRETARY", "DIRECTOR", "OFFICER", "AUTHORITY", "COMPANY", "BANK", "INDIA", "CIT", "ASSISTANT",
                  "DEPUTY", "CHIEF", "DISTRICT", "REGISTRAR", "PEOPLE", "SOCIETY", "M/S", "SHRI", "SMT"}


def _name_mentions(text, form_key):
    """Spans where the first party of the cited judgment is named (e.g. "Rajesh Sharma (supra)"), when that name is
    distinctive enough: never a bare "State" or "Union of India"."""
    names = (form_key or "").split("|")[-1].split("~")[0].split()
    if not names or names[0].upper() in _GENERIC_PARTY or (len(names) < 2 and len(names[0]) < 6):
        return []
    pat = re.compile(r"\b" + r"(?:\s+(?:of|the|and|&))?\s+".join(re.escape(n) for n in names) + r"\b", re.I)
    return [m.span() for m in pat.finditer(text)]


def _confirmed_in_same_judgment(db, location, doc, form_key, raw):
    """The judgment that said it says it again in another passage of its own (its court's words beside its headnote,
    or the reverse): that one judgment then counts as strong evidence. Pieces of a judgment are stored in one run."""
    m = re.match(r"piece (\d+)", location or "")
    if not m:
        return False
    piece = int(m.group(1))
    parts = (form_key or "").split("|")
    hint = parts[-2] if len(parts) >= 6 and parts[-2].isdigit() else None
    first = (parts[-1].split("~")[0].split() or [""])[0].lower() if parts else ""
    for i, case_id, data in db.execute("SELECT id, case_id, data FROM chunks WHERE id BETWEEN ? AND ? ORDER BY id",
                                       (piece - 150, piece + 1500)):
        if case_id != doc:
            if i > piece:
                break                                            # past the end of this judgment
            continue
        if i == piece or not ((hint and hint in data) or (first and first in data.lower())):
            continue
        text = json.loads(data).get("text") or ""
        spans = _mentions(text, form_key, raw) + _name_mentions(text, form_key)
        if any(_patient(text, s, e) for s, e in spans):
            return True
    return False


def _said_by_word(word):
    w = word.lower()
    if "partly" in w:
        return "partly_overruled"
    if "rul" in w:
        return "overruled"
    if "modif" in w:
        return "modified"
    return "not_good_law"


def _read_treatments(curated):
    db = _connect()
    if db is None:
        return {}
    try:
        for t in ("lexsentinel_treatments", "lexsentinel_forms", "lexsentinel_authorities", "cases", "chunks"):
            if not _has(db, t):
                return {}
        docs = _has(db, "lexsentinel_docs")
        rows = db.execute(
            "SELECT t.doc_id, t.form_key, t.treatment, t.location, f.raw, a.library_doc, a.year"
            + (", d.year" if docs else ", NULL") +
            " FROM lexsentinel_treatments t JOIN lexsentinel_forms f USING(form_key)"
            " JOIN lexsentinel_authorities a ON a.authority_id = f.authority_id"
            + (" LEFT JOIN lexsentinel_docs d ON d.doc_id = t.doc_id" if docs else "") +
            f" WHERE t.treatment IN ({','.join('?' * len(TREATMENTS))}) AND a.library_doc LIKE 'sc:%'",
            TREATMENTS).fetchall()
        rows = [r for r in rows if not str(r[3] or "").startswith("by name") and r[0] != r[5]]
        years = _titles(db, {r[5] for r in rows} | {r[0] for r in rows})
        found = {}
        for doc, form_key, treatment, location, raw, target, a_year, d_year in rows:
            if target in curated and not curated[target].get("change"):
                continue                                          # the checked list knows this case: no change noted
            t_year = years.get(target, (None, a_year))[1] or a_year
            s_year = d_year or years.get(doc, (None, None))[1]
            if not t_year or not s_year or int(s_year) <= int(t_year):
                continue                                          # only a LATER judgment can overrule it
            checked = _verified(db, location, form_key, raw)
            if not checked:
                continue
            kind, said = checked
            f = found.setdefault(target, {"court": set(), "headnote": set(), "said": said, "rows": []})
            f[kind].add(doc)
            f["rows"].append((doc, location, form_key, raw))
            if STRENGTH[said] > STRENGTH[f["said"]]:
                f["said"] = said
        out = {}
        for target, f in found.items():
            if not strong_enough(f["court"], f["headnote"]):
                if len(f["court"] | f["headnote"]) != 1 or not any(
                        doc.startswith("sc:") and _confirmed_in_same_judgment(db, location, doc, form_key, raw)
                        for doc, location, form_key, raw in f["rows"]):
                    continue                                      # one judgment, said once: not enough
            title, year = years.get(target, (target, None))
            sayers = sorted(f["court"] | f["headnote"], key=lambda d: (years.get(d, (d, 9999))[1] or 9999, d))
            by = [{"title": years.get(d, (d, None))[0], "year": years.get(d, (d, None))[1]} for d in sayers[:3]]
            said = SAID[f["said"]]
            what = {"overruled": "it was overruled", "partly overruled": "it was partly overruled",
                    "modified": "it was modified", "not good law": "it is not good law"}[said]
            note = (f"{_name(title, year)}: later Supreme Court judgments say {what} ({_by_text(by)})."
                    if len(sayers) > 1 else
                    f"{_name(title, year)}: a later Supreme Court judgment says {what} ({_by_text(by)}).")
            out[target] = {"case_id": target, "title": title, "year": year, "action": "caution",
                           "source": "later judgments", "said": said, "by": by, "note": note}
        return out
    finally:
        db.close()


# --- source 4: the checked list's status notes

_SKIP_PART = re.compile(      # the whole part says nothing against the judgment (or is about what IT did)
    r"^\s*(?:new codes from|overruled\.json:|status 20\d\d unverified|not found in judgments\.db|in-library alternatives"
    r"|the db holds only|larger-bench decision not found|not overruled|followed (?:in|by)|further explained"
    r"|review petitions? dismissed|overruled the\b|also referred|referred the\b)|remains good law", re.I)
_DATA_SENTENCE = re.compile(  # a sentence about the library's data, not about the law
    r"times_cited|share[sd]? (?:this|the) (?:party )?name|name shared|over-counts|is inflated|^the db (?:has|holds)"
    r"|^no such opinion was found|^new codes from", re.I)
_SENTENCE = re.compile(r"(?<=[a-z)\d']{2})\.\s+(?=[A-Z(])")
_RENUMBER = re.compile(r"(?:->|\bare now\b|\bis now\b|\breplaces (?:ipc|crpc|evidence act)\b)", re.I)
_CHANGE = [   # (pattern, said): the first that matches names what happened
    (re.compile(r"partly overruled|was overruled|\bits\b[^.;|]{0,60}overruled", re.I), "partly overruled"),
    (re.compile(r"overruled", re.I), "overruled"),
    (re.compile(r"superseded on procedure|simplified|diluted|read narrowly|curtailed|clarified|modified by"
                r"|directions? (?:was |were )?(?:modified|withdrawn)", re.I), "modified"),
    (re.compile(r"rejected by", re.I), "not good law"),
    (re.compile(r"reversed|undone|overridden|superseded|abeyance|eroded|partly changed|changed by statute"
                r"|replaced by", re.I), "changed"),
    (re.compile(r"doubted|referred[^;|]{0,80}bench|correctness referred|review petition[^;|]{0,80}admitted"
                r"|reportedly recalled|reported to have disapproved", re.I), "doubted"),
]
# words about OTHER judgments or a denial ("Not overruled.", "... and overruled Garware") are not read as a change
_NOT_ABOUT_IT = re.compile(r"\b(?:not|and) overruled\b[^.;|]*", re.I)
_RANK = {"overruled": 6, "partly overruled": 5, "not good law": 4, "modified": 3, "changed": 2, "doubted": 1}


def _said_in(sentence):
    p = _NOT_ABOUT_IT.sub("", sentence)
    for pattern, said in _CHANGE:
        if pattern.search(p):
            if said == "changed" and _RENUMBER.search(p) and not re.search(
                    r"reversed|undone|overridden|superseded|abeyance|eroded|changed by", p, re.I):
                return None
            return said
    return None


def part_change(part):
    """One status-note part -> (what it says happened to the judgment, the sentences that say it), or (None, "")."""
    p = " ".join(str(part or "").split())
    if not p or _SKIP_PART.search(p):
        return None, ""
    found = [(s, _said_in(s)) for s in _SENTENCE.split(p) if s.strip() and not _DATA_SENTENCE.search(s.strip())]
    found = [(s, said) for s, said in found if said]
    if not found:
        return None, ""
    return max((said for _, said in found), key=_RANK.get), ". ".join(s.rstrip(". ") for s, _ in found)


def classify_part(part):
    """One status-note part -> what it says happened to the judgment, or None (no change described)."""
    return part_change(part)[0]


def plain_note(text):
    """The list's shorthand in plain words: "s." -> "section", "UoI" -> "Union of India", no internal ids."""
    t = " ".join(str(text or "").split())
    t = re.sub(r",?\s*\bsc:[A-Za-z0-9_]+", "", t)
    t = re.sub(r"\s*\(DB headnote:[^)]*\)", "", t)
    t = re.sub(r"\bUoI\b", "Union of India", t)
    t = re.sub(r"\bss\.\s*(?=\d)", "sections ", t)
    t = re.sub(r"\bs\.\s*(?=\d)", "section ", t)
    t = re.sub(r"\bArt\.\s*(?=\d)", "Article ", t)
    return t.strip(" ;")


def _by_from_note(text):
    by = []
    for m in re.finditer(r"\bby (?:the )?([A-Z][^;,()|]{2,80}?) \((\d{4})\)", text):
        title = m.group(1).strip()
        if re.search(r"\b(?:Act|Amendment|Code|statute)\b", title):
            continue
        b = {"title": title, "year": int(m.group(2))}
        if b not in by and len(by) < 3:
            by.append(b)
    return by


def _read_curated():
    """case_id -> {"case_name", "year", "change": standing or None} for every row of the checked list with a case id."""
    if not Path(CURATED).exists():
        return {}
    out = {}
    for line in Path(CURATED).read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except Exception:
            continue
        case_id = r.get("case_id")
        if not case_id:
            continue
        parts = [p for p in str(r.get("status_note") or "").split(" | ") if p.strip()]
        changes = [part_change(p) for p in parts]
        changes = [(said, p) for said, p in changes if said]
        entry = out.setdefault(case_id, {"case_name": r.get("case_name"), "year": r.get("year"), "change": None})
        if not changes or entry["change"]:
            continue
        said = max((s for s, _ in changes), key=_RANK.get)
        text = "; ".join(plain_note(p).rstrip(". ") for _, p in changes)
        title = r.get("case_name") or case_id
        year = r.get("year") if isinstance(r.get("year"), int) else None
        entry["change"] = {"case_id": case_id, "title": title, "year": year, "action": "caution",
                           "source": "checked list", "said": said, "by": _by_from_note(text),
                           "note": f"{_name(title, year)}: {text}."}
    return out

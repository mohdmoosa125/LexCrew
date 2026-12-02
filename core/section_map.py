"""Old criminal-law section numbers and what they are now.

On 1 July 2024 the Indian Penal Code, 1860 became the Bharatiya Nyaya Sanhita, 2023 (BNS), the Code of Criminal
Procedure, 1973 became the Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS) and the Indian Evidence Act, 1872 became
the Bharatiya Sakshya Adhiniyam, 2023 (BSA). People still name the old numbers ("420 IPC", "438 CrPC").

The data is LexSentinel's comparison table (`lexsentinel_section_map` in the judgment database), read here
directly and read-only, as coverage_pages.py does: the chatbot never imports the `lexsentinel` package. The table
was computed from a mapping file, it is NOT an official concordance: it is called "the IPC–BNS comparison table"
(CrPC–BNSS, Evidence Act–BSA likewise). No row, no answer: nothing is ever guessed.

Never raises: a missing or broken table means nothing is mapped.

    now_is("IPC", "420")            -> {"old_short": "IPC", "new_section": "318", "relation": "close", "note": ...}
    old_sections_in("u/s 420 IPC")  -> [("IPC", "420")]
    mapped_in(text)                 -> now_is() for each old section found that the table holds
"""
import re
import sqlite3
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "library" / "judgments" / "judgments.db"
RETRY_AFTER = 300            # seconds: a table that could not be read is tried again after this

# short name -> (table key of the old code, of the new code, old title, new title, new short, table name)
CODES = {
    "IPC": ("act|code penal|1860", "act|bharatiya nyaya sanhita|2023", "The Indian Penal Code, 1860",
            "The Bharatiya Nyaya Sanhita, 2023", "BNS", "IPC–BNS comparison table"),
    "CrPC": ("act|code criminal procedure|1973", "act|bharatiya nagarik sanhita suraksha|2023",
             "The Code of Criminal Procedure, 1973", "The Bharatiya Nagarik Suraksha Sanhita, 2023", "BNSS",
             "CrPC–BNSS comparison table"),
    "IEA": ("act|evidence|1872", "act|bharatiya sakshya|2023", "The Indian Evidence Act, 1872",
            "The Bharatiya Sakshya Adhiniyam, 2023", "BSA", "Evidence Act–BSA comparison table"),
}
RELATIONS = ("near-identical", "close", "weak")
STRONG = ("near-identical", "close")         # what may be pinned in a search or said without a checked source

_lock = threading.Lock()
_cache = {"rows": None, "at": 0.0}


def _load():
    """{(short, section): row dict}, read once. {} when the table is missing or unreadable."""
    with _lock:
        rows, at = _cache["rows"], _cache["at"]
        if rows is not None and (rows or time.monotonic() - at < RETRY_AFTER):
            return rows
        rows = {}
        try:
            if Path(DB).is_file():
                db = sqlite3.connect(f"{Path(DB).resolve().as_uri()}?mode=ro", uri=True, timeout=5)
                try:
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='lexsentinel_section_map'").fetchone():
                        by_key = {v[0]: (k, v[1]) for k, v in CODES.items()}
                        for old_key, old, new_key, new, relation, confidence in db.execute(
                                "SELECT old_key, old_section, new_key, new_section, relation, confidence "
                                "FROM lexsentinel_section_map"):
                            short, wanted_new = by_key.get(old_key, (None, None))
                            if short is None or new_key != wanted_new or relation not in RELATIONS:
                                continue            # the Income-tax rows and anything odd are left out
                            old, new = _number(old), _number(new)
                            if not old or not new:
                                continue
                            key = (short, old)
                            try:
                                confidence = round(float(confidence), 4)
                            except (TypeError, ValueError):
                                confidence = None
                            row = {"new_section": new, "relation": relation, "confidence": confidence}
                            best = rows.get(key)    # one row per old section is expected; keep the surest
                            if best is None or (confidence or 0) > (best["confidence"] or 0):
                                rows[key] = row
                finally:
                    db.close()
        except Exception:                           # missing, locked or broken: nothing is mapped
            rows = {}
        _cache["rows"], _cache["at"] = rows, time.monotonic()
        return rows


def reset():
    """Forget what was read (tests; or after the table is rebuilt)."""
    with _lock:
        _cache["rows"], _cache["at"] = None, 0.0


def _number(section):
    """'420' / 'Section 498-A' / 's. 154(1)' / '65b' -> '420' / '498A' / '154' / '65B'; '' if none."""
    found = re.match(r"\s*(?:(?:sections?|secs?|s|u/s|dhara|धारा)\.?\s*)?(\d{1,3})-?([A-Za-z]{0,2})(?![A-Za-z0-9])",
                     str(section or ""), re.IGNORECASE)
    if not found or found[2].casefold() in ("st", "nd", "rd", "th"):
        return ""
    return found[1].lstrip("0") + found[2].upper() if found[1].lstrip("0") else ""


def _code_of(act_title):
    """'IPC' / 'CrPC' / 'IEA' for a loosely written name of an old code; None for anything else."""
    t = " ".join(str(act_title or "").casefold().split())
    if not t or re.search(r"bharatiya|sanhita|adhiniyam|\bbnss?\b|\bbsa\b|1898|ranbir", t):
        return None
    if re.search(r"\bcr\.?\s?p\.?\s?c\b|criminal procedure|सीआरपीसी|दंड प्रक्रिया", t):
        return "CrPC"
    if re.search(r"(?<![\w.])i\.?\s?p\.?\s?c\b|penal code|आईपीसी|दंड संहिता", t):
        return "IPC"
    if re.search(r"(?<![\w.])i\.?\s?e\.?\s?a\b|evidence act|साक्ष्य अधिनियम", t):
        return "IEA"
    return None


def note_of(m):
    """The sentence and its source in words: '... is now Section 318 of ... (IPC–BNS comparison table: close match).'"""
    return f"{sentence_of(m)[:-1]} ({CODES[m['old_short']][5]}: {m['relation']} match)."


def sentence_of(m):
    """'Section 420 of the Indian Penal Code, 1860 is now Section 318 of the Bharatiya Nyaya Sanhita, 2023.'"""
    return (f"Section {m['old_section']} of the {m['old_act'][4:]} is now "
            f"Section {m['new_section']} of the {m['new_act'][4:]}.")


def now_is(act_title, section):
    """What an old section is now, from the comparison table; None if the code is not an old one or there is no row."""
    try:
        short = act_title if act_title in CODES else _code_of(act_title)
        number = _number(section)
        if not short or not number:
            return None
        row = _load().get((short, number))
        if row is None:
            return None
        _, _, old_act, new_act, new_short, _ = CODES[short]
        m = {"old_act": old_act, "old_short": short, "old_section": number, "new_act": new_act,
             "new_short": new_short, "new_section": row["new_section"], "relation": row["relation"],
             "confidence": row["confidence"]}
        m["note"] = note_of(m)
        return m
    except Exception:
        return None


# ------------------------------------------------------------------ finding old section numbers in a text

_IPC = r"(?:(?<![\w.])I\.?\s?P\.?\s?C\b\.?|(?<!ranbir )(?:indian\s+)?penal\s+code(?:,?\s*(?:of\s+)?1860)?|आईपीसी|भारतीय\s+दंड\s+संहिता)"
_CRPC = (r"(?:(?<![\w.])Cr\.?\s?P\.?\s?C\b\.?(?:,?\s*1973)?|(?:the\s+)?code\s+of\s+criminal\s+procedure(?!,?\s*(?:of\s+)?18\d\d)"
         r"(?:,?\s*(?:of\s+)?1973)?|criminal\s+procedure\s+code(?:,?\s*1973)?|सीआरपीसी|दंड\s+प्रक्रिया\s+संहिता)")
_IEA = r"(?:(?<![\w.])IEA\b|(?:indian\s+)?evidence\s+act(?:,?\s*(?:of\s+)?1872)?|साक्ष्य\s+अधिनियम)"
_CODE = rf"(?:(?P<ipc>{_IPC})|(?P<crpc>{_CRPC})|(?P<iea>{_IEA}))"
_SEC = r"\d{1,3}(?:-?[A-Za-z]{1,2})?(?![\w-])"
_PREFIX = r"(?:sections?|secs?\.?|ss?\.|u/s\.?|under\s+section|dhara|धारा(?:ओं)?)"
_JOIN = r"\s*(?:/|,|&|\band\b|\bor\b|r/w|\bread\s+with\b|\bwith\b|और|व)\s*"
_LIST = rf"(?P<nums>{_SEC}(?:{_JOIN}(?:{_PREFIX}\s*)?{_SEC})*)"
_OF = r"\s*(?:,\s*|\bof\s+(?:the\s+)?|\bunder\s+(?:the\s+)?|\bin\s+(?:the\s+)?|\bका\s+|\bकी\s+)?"
# a number that belongs to a new code, another Act or a length of time is not an old section: "103 BNS", "2 years"
_NOT_OLD_AFTER = (r"(?!\s*(?:of\s+(?:the\s+)?)?(?:BNSS?\b|BSA\b|Bharatiya|Sanhita|Adhiniyam|[\w-]*\s*Act\b|"
                  r"years?\b|yrs?\b|months?\b|weeks?\b|days?\b|hours?\b|lakh|crore|rupees|rs\b|%))")
# ... nor is a list that starts right after a new code's name or "Article": "BNS 318 and 420 IPC", "Article 21 and ..."
_NOT_OLD_BEFORE = re.compile(r"(?:\bBNSS?|\bBSA|\b(?:Sanhita|Adhiniyam)(?:,?\s*2023)?|\bArticles?|\bArt\.)\s*,?\s*"
                             r"(?:(?:sections?|secs?\.?|ss?\.)\s*)?$", re.IGNORECASE)

# "section 420 IPC", "u/s 420 of the IPC", "sections 302 and 201 IPC", "302 r/w 34 IPC", "धारा 420 आईपीसी"
_NUMBERS_FIRST = re.compile(rf"(?<![\w/.-])(?:{_PREFIX}\s*)?{_LIST}{_OF}{_CODE}", re.IGNORECASE)
# "IPC 420", "Cr.P.C. 438", "IPC section 420", "IPC की धारा 420", "Code of Criminal Procedure, 1973, section 438";
# after a comma only with "section" / "s." / "u/s" in front ("420 IPC, 2 years ago" names no IPC section 2)
_CODE_FIRST = re.compile(rf"{_CODE}(?:\s*,\s*{_PREFIX}\s*|\s*(?:(?:की\s+|ki\s+)?{_PREFIX}\s*)?)"
                         rf"{_LIST}{_NOT_OLD_AFTER}", re.IGNORECASE)
# distinctive numbers that need no code name
_ALONE = re.compile(r"(?<![\w/.-])(498\s*-?\s*A|304\s*-?\s*B|65\s*-?\s*B)(?![\w-])", re.IGNORECASE)
_ALONE_CODE = {"498A": "IPC", "304B": "IPC", "65B": "IEA"}
# ... unless another law is named right after it ("section 65B of the Income-tax Act", "65B BSA")
_OTHER_LAW = re.compile(r"\s*(?:of|under)\s+(?:the\s+)?[A-Z]|\s*(?:BNSS?|BSA|Sanhita|Adhiniyam)\b")


def _which(found):
    return "IPC" if found["ipc"] else "CrPC" if found["crpc"] else "IEA"


def old_sections_in(text):
    """[("IPC", "420"), ("CrPC", "438"), ...]: old section numbers the text names, unique, in order. Never raises."""
    try:
        text = str(text or "")
        found = []
        for pattern in (_NUMBERS_FIRST, _CODE_FIRST):
            for m in pattern.finditer(text):
                code = _which(m)
                members = re.findall(_SEC, m["nums"])
                if _NOT_OLD_BEFORE.search(text[max(0, m.start("nums") - 60):m.start("nums")]):
                    members = members[1:]       # "BNS 318 and 420 IPC": 318 is the new code's, 420 the old one's
                for raw in members:
                    number = _number(raw)
                    if number:
                        found.append((m.start("nums"), code, number))
        for m in _ALONE.finditer(text):
            number = _number(re.sub(r"\s", "", m[1]))
            if number and not _OTHER_LAW.match(text, m.end()) \
                    and not _NOT_OLD_BEFORE.search(text[max(0, m.start() - 60):m.start()]):
                found.append((m.start(), _ALONE_CODE[number], number))
        out = []
        for _, code, number in sorted(found, key=lambda f: f[0]):
            if (code, number) not in out:
                out.append((code, number))
        return out
    except Exception:
        return []


def mapped_in(text):
    """now_is() for every old section the text names that the comparison table holds."""
    try:
        return [m for m in (now_is(code, number) for code, number in old_sections_in(text)) if m]
    except Exception:
        return []

"""Turn the many ways one law or judgment is written into one comparable form.

Nothing here decides whether the library holds a document: that is resolve.py. Two rules matter:
a bare party name is never an identity, and two authorities are only treated as one when the text
itself says so (a parallel citation) or their significant words and year are the same.
"""
import re
from difflib import SequenceMatcher

from . import config

PRECEDENCE = ["insc", "scr", "scc", "air", "scale", "jt", "scconline", "crilj", "ilr", "foreign", "us", "other"]
SMALL = {"OF", "THE", "AND", "FOR", "BY", "THROUGH", "IN", "RE", "ALIAS"}
LEAD_IN = {"IN", "SEE", "ALSO", "CF", "VIDE", "PER", "AS", "HELD", "AND", "BUT", "THUS", "WHILE", "WHEREAS", "BOTH",
           "IT", "THIS", "THAT", "THE", "COURT", "CASE", "CASES", "DECISION", "JUDGMENT", "REPORTED", "ON", "OF",
           "RELIANCE", "RELYING", "FOLLOWING", "FOLLOWED", "REFERRING", "NAMELY", "VIZ", "LIKE", "EG", "BY"}
STATE_SHORT = {"U P": "UTTAR PRADESH", "M P": "MADHYA PRADESH", "A P": "ANDHRA PRADESH", "H P": "HIMACHAL PRADESH",
               "T N": "TAMIL NADU", "W B": "WEST BENGAL", "J K": "JAMMU KASHMIR"}
CONNECT = {"of", "and", "the", "for", "to", "in", "on", "from", "with", "at", "by", "or"}
YEAR_END = re.compile(r"[\s,]*\(?((?:1[789]|20)\d\d)\)?\s*$")


# ------------------------------------------------------------------ report citations

def primary(cites):
    """The citation that names a judgment best: neutral citation first, then S.C.R., SCC, AIR ..."""
    return min(cites, key=lambda c: (PRECEDENCE.index(c["reporter"]), c["key"]))


def court_of(cites):
    """sc | foreign | old | hc | unknown, from the law reports a judgment is printed in."""
    courts = {c["court"] for c in cites}
    for court in ("sc", "foreign", "old", "hc"):
        if court in courts:
            return court
    return "unknown"


# ------------------------------------------------------------------ party names

OCR_L = re.compile(r"(?<=[a-z])/(?=[a-z])")              # the scan reads "Kerala" as "Kera/a"


def tokens(name):
    return config.leading().tokens_of(OCR_L.sub("l", name))


def significant(name):
    """The words of a party name that identify it: no initials, no 'of' / 'the'."""
    joined = " ".join(tokens(name))
    for short, full in STATE_SHORT.items():                 # "State of U.P." is the State of Uttar Pradesh
        joined = re.sub(rf"\b(STATE|GOVERNMENT) OF {short}\b", rf"\1 OF {full}", joined)
    return [w for w in joined.split() if len(w) > 1 and w not in SMALL]


def side(name):
    """One party as (its identifying words, its initials): 'B.S.N.L.' -> ([], 'BSNL')."""
    return significant(name), "".join(w for w in tokens(name) if len(w) == 1)


def title_sides(title):
    """A library title 'A v. B' as (side(A), side(B)), or None when it has no two parties."""
    if not title or " v. " not in title:
        return None
    left, right = title.split(" v. ", 1)
    return side(left), side(right)


def junk_names(left, right):
    """True when a 'name v. name' match is scanning noise, such as 'Ltd. C v. Venturetech'."""
    a, b = side(left), side(right)
    return not (a[0] or len(a[1]) >= 3) or not (b[0] or len(b[1]) >= 3) or (bool(a[0]) and all(w in LEAD_IN for w in a[0]))


def name_key(left, right, year):
    """A comparable form of 'name v. name (year)' for citations that give no law report."""
    words = tokens(left)
    while words and words[0] in LEAD_IN:
        words = words[1:]
    return f"ny|{' '.join(words[:4])}|{' '.join(significant(right)[:2])}|{year}"


def skeleton(word):
    """'GURMEET' and 'GURMIT' -> 'GRMT': the same name spelled two ways."""
    out = word[:1]
    for letter in word[1:]:
        if letter not in "AEIOUY" and letter != out[-1]:
            out += letter
    return out


def same_word(a, b, loose=False):
    """Two name words that are the same allowing a scanning or spelling slip ('KHANO' / 'KHAND')."""
    if a == b:
        return True
    if min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a) or SequenceMatcher(None, a, b).ratio() >= 0.84):
        return True
    return loose and min(len(a), len(b)) >= 4 and len(skeleton(a)) >= 3 and skeleton(a) == skeleton(b)


def _missing(wanted, have, loose):
    """How many of the wanted words the other name lacks ('TAMILNADU' is found in 'TAMIL NADU')."""
    joined = {a + b for a, b in zip(have, have[1:])}
    return sum(1 for w in wanted if not (w in joined or any(same_word(w, h, loose) for h in have)))


def _initials_of(one, other):
    """Is one party written as the initials of the other ('B.S.N.L.' for 'Bharat Sanchar Nigam')?"""
    for (words, letters), (full, _) in ((one, other), (other, one)):
        initials = "".join(w[0] for w in full)
        if not words and len(letters) >= 3 and len(initials) >= 3 and (letters.startswith(initials) or initials.startswith(letters)):
            return True
    return False


def _scanned_initials(want, have):
    """'L.T.C.' for 'L.I.C. OF INDIA': initials one letter off from a short first word (a scanning slip).
    Only ever a near match: never enough to say the citation IS that judgment."""
    letters = want[1]
    if want[0] or len(letters) < 3 or not have[0]:
        return False
    word = have[0][0]
    return len(word) == len(letters) and sum(a != b for a, b in zip(word, letters)) == 1


def _side_agrees(want, have, loose, is_second_party):
    if _initials_of(want, have):
        return True
    if loose and _scanned_initials(want, have):
        return True
    wanted = [w for w in want[0] if w not in LEAD_IN] or want[0]
    if is_second_party:
        wanted = wanted[:3]                                  # the end of the second name is often cut off
    if not wanted or not have[0]:
        return False
    miss = _missing(wanted, have[0], loose)
    if loose:
        return miss <= len(wanted) / 2
    if miss <= (1 if len(wanted) >= (3 if is_second_party else 4) else 0):
        return True
    # sentence words caught in front of the first name: "Bench In Bachan Singh"
    return not is_second_party and any(_missing(wanted[start:], have[0], False) == 0 for start in range(1, len(wanted)))


def agree(want, have, loose=False):
    """Does the cited pair of parties name this library judgment? Both parties must agree.
    want, have: (side(first party), side(second party)).
    `loose` also accepts other spellings: enough to say 'looks like', never enough to say 'is'."""
    return _side_agrees(want[0], have[0], loose, False) and _side_agrees(want[1], have[1], loose, True)


DAMAGED = re.compile(r"[A-Za-z][0-9<>{}|~^*=+_]+[A-Za-z]|[<>{}|~^*=+_]")


def damaged(name):
    """Is a name visibly damaged by the scan ('Pu1111ayya', 'Ind1<strial')?"""
    return bool(DAMAGED.search(name))


def variant(left, right):
    """A short key for one spelling of the parties, so that every spelling of a citation is kept and tried."""
    return " ".join(significant(left)[:3]) + "~" + " ".join(significant(right)[:2])


# ------------------------------------------------------------------ Acts, rules, sections

def _margin(word):
    return len(word.strip(".,")) == 1 and word[0] in "ABCDEFGH"


ACT_WORDS = {"act", "acts", "code", "sanhita", "adhiniyam", "ordinance"}
PLACES = {"bombay", "madras", "bengal", "punjab", "bihar", "orissa", "odisha", "assam", "kerala", "mysore", "karnataka",
          "gujarat", "maharashtra", "rajasthan", "delhi", "hyderabad", "andhra", "pradesh", "uttar", "madhya", "tamil",
          "nadu", "west", "east", "haryana", "himachal", "jammu", "kashmir", "travancore", "cochin", "saurashtra", "pepsu",
          "united", "provinces", "goa", "manipur", "tripura", "nagaland", "meghalaya", "sikkim", "mizoram", "arunachal",
          "telangana", "jharkhand", "chhattisgarh", "uttarakhand", "uttaranchal", "bharat", "vindhya", "ajmer", "coorg",
          "kutch", "bhopal", "pondicherry", "up", "mp", "ap", "tn", "wb", "hp", "jk", "state", "presidency"}
AFTER_ACT = re.compile(r"\b(Act|Code)[-\u2013\u2014]\s*(?=[A-Z(])")


def _bare(word):
    return word.strip("(),.;:'\u2019\"-\u2013\u2014").casefold()


def clean_hint(hint):
    """The name of an Act out of the words caught with it.
    'Subject to the provisions of this Act' -> 'Act' (which names nothing);
    'Arms Act and the Indian Penal Code' -> 'Indian Penal Code' (the first Act is caught separately);
    'the F Insurance Act' -> 'Insurance Act'; 'Land A Acquisition Act' -> 'Land Acquisition Act'
    (A to H are the letters printed in the margin of S.C.R. pages, which the scan glues to the text)."""
    words = AFTER_ACT.sub(r"\1 - ", hint or "").split()
    if words and _bare(words[-1]) in ACT_WORDS:              # two names run together: keep the last one
        for i in range(len(words) - 2, -1, -1):
            if _bare(words[i]) in ACT_WORDS and not re.match(r"\([A-Z]", words[i + 1]):     # not "Code (Amendment) Act"
                words = words[i + 1:]
                break
    start = 0
    for i, word in enumerate(words[:-1]):
        bare = word.strip("(),.;:'")
        if bare and bare[0].islower() and bare.lower() not in CONNECT:
            start = i + 1                                    # a name does not contain ordinary lower-case words
    words = words[start:]
    while len(words) > 1 and (not _bare(words[0]) or _bare(words[0]) in CONNECT or _margin(words[0])
                              or (len(_bare(words[0])) == 1 and words[0][:1].isupper())):     # 'N of the ... Act'
        words = words[1:]
    words = [w for i, w in enumerate(words) if not (0 < i < len(words) - 1 and _margin(w))]
    return " ".join(words).strip(" ,.;:(")


# "Re-organisation" is "Reorganisation", "Co-operative" is "Cooperative"; any other hyphen is a space ("Income-tax")
JOINED = re.compile(r"\b(re|co|non|pre|sub|de|inter|multi)-(?=[a-z]{3})", re.IGNORECASE)


def title_words(lib, text):
    """The significant words of an Act title, the same way for a citation and for a library title.
    A hyphen inside a word is ignored on both sides: 'Re-organisation' is 'Reorganisation'."""
    return frozenset(lib.title_tokens(JOINED.sub(r"\1", text or "")))


def hint_words(lib, text):
    return frozenset(lib.hint_tokens(JOINED.sub(r"\1", text or "")))


def act_name(text):
    """'The Limitation Act, 1963' -> 'limitation act' (the year is kept separately)."""
    name = YEAR_END.sub("", clean_hint(text))
    name = re.sub(r"[^0-9a-z]+", " ", name.casefold().replace("&", " and ")).strip()
    return re.sub(r"^the ", "", name)


def year_of(title):
    found = YEAR_END.search(title or "")
    return int(found.group(1)) if found else None


def section(value):
    """'138-A' and '138 a' are the same section."""
    return re.sub(r"[\s\-.]", "", str(value or "")).upper()


def act_id(words, year):
    """The identity of an Act: its significant words (any order) and its year."""
    return f"act|{' '.join(sorted(words))}|{year or ''}"


def shortened(lib, hint):
    """Is this a short form such as 'N.I. Act' or 'TADA', which cannot be matched by its words?"""
    words = lib.hint_tokens(hint)
    if not words:
        return False
    if all(len(w) <= 2 for w in words):
        return True
    raw = [w for w in re.findall(r"[A-Za-z]+", hint) if w.casefold() in words]
    return len(words) == 1 and bool(raw) and raw[0].isupper() and len(raw[0]) <= 9


def snippet(text, as_written, around=110):
    """The words around a reference, shown to a person as evidence. Read from the library when asked for; never stored."""
    text = " ".join((text or "").split())
    at = text.find(" ".join((as_written or "").split())[:40])
    if at < 0:
        return text[:2 * around]
    return text[max(0, at - around):at + len(as_written) + around]

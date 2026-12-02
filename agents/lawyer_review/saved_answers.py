"""Answers a lawyer has approved, shown again when the same question is asked.

"Same" is strict on purpose. A saved answer is reused only when ALL of these hold:

1. Same state and same side of 1 July 2024.
2. Same question, in one of two ways:
   - the person's own words are the same (ignoring punctuation, capitals, "a/an/the/please"); or
   - only the English reading written by the small model is the same. That reading can drop a fact,
     so the "material facts" of the two original questions must also agree: numbers, Act names,
     negations, and key role/relief words (see `material_facts`). "17 year old" and "19 year old"
     are different questions even if the model wrote the same sentence for both.
3. Same replies to follow-up questions, when a reply said more than a place or a date.
4. Approved no more than MAX_AGE_DAYS ago.
5. The law library is the one the answer was approved against (`library_version`).

Decisions taken here:
- Entries saved by the older code have no `library` field. They are NOT reused ("saved before library
  versions were recorded"): nobody can say which library they were checked against. A lawyer has to
  approve the answer again. Independently of that, such entries have no stored material facts, so they
  could only ever match on the exact original-question key.
- If the current library cannot be identified ("acts:unknown"), nothing is reused.
- A follow-up ("and the punishment?") has no meaning alone, so it can only match through the model's
  reading; its own few words are still compared for material facts.

Every call to `find` adds one line to saved_answers/decisions.jsonl: the time, a fingerprint of the
question (never its text), the entry reused or null, and why. `explain` gives the reason per entry.
"""
import hashlib
import json
import os
import re
from datetime import date, datetime
from pathlib import Path

from jallad_brain import NEW_CODES_FROM, STATES, find_date, looks_unfinished

FOLDER = (Path(os.environ["NYAYA_STATE_DIR"]) / "saved_answers" if os.environ.get("NYAYA_STATE_DIR")
          else Path(__file__).resolve().parents[2] / "library" / "saved_answers")
LIBRARY_META = Path(__file__).resolve().parents[2] / "library" / "acts" / "indexes" / "full" / "index_meta.json"
DECISIONS = "decisions.jsonl"           # inside FOLDER; entries() reads *.json only
MAX_AGE_DAYS = 180
IGNORED = {"a", "an", "the", "please", "pls", "plz", "kindly", "sir", "madam"}
WORD = r"[\w'ऀ-ॿ]+"


def normalise(text):
    words = re.findall(WORD, (text or "").casefold())
    return " ".join(w for w in words if w not in IGNORED)


# ------------------------------------------------------------------ material facts

NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "first": 1, "second": 2, "third": 3, "once": 1, "twice": 2, "thrice": 3, "half": "half", "double": 2,
    "hundred": "hundred", "thousand": "thousand", "hazar": "thousand", "hazaar": "thousand",
    "lakh": "lakh", "lakhs": "lakh", "lac": "lakh", "lacs": "lakh", "crore": "crore", "crores": "crore",
    "million": "million", "billion": "billion",
    "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8, "nau": 9,
    "das": 10, "bees": 20, "sau": "hundred",
}
ACT_NAMES = {                                              # long name -> the short form people also type
    r"indian penal code": "ipc", r"bharatiya nyaya sanhita": "bns",
    r"bharatiya nagarik suraksha sanhita": "bnss", r"bharatiya sakshya adhiniyam": "bsa",
    r"(code of criminal procedure|criminal procedure code|cr\.? ?p\.? ?c\.?)": "crpc",
    r"(code of civil procedure|civil procedure code|c\.p\.c\.?)": "cpc",
    r"i\.p\.c\.?": "ipc", r"(indian )?evidence act": "iea",
    r"narcotic drugs and psychotropic substances act": "ndps",
    r"protection of children from sexual offences act": "pocso",
    r"negotiable instruments act": "ni act", r"constitution of india": "constitution",
}
ACT_SHORT = {"ipc", "bns", "bnss", "bsa", "crpc", "cpc", "iea", "ndps", "pocso", "rti", "rera", "uapa", "pmla",
             "gst", "cgst", "fema", "sarfaesi", "ibc", "posh", "pwdva", "mtp", "pcpndt", "mcoca", "tada", "nsa",
             "afspa", "constitution"}
ACT_ENDS = {"act", "adhiniyam", "sanhita", "code", "ordinance", "regulations"}
ACT_JOINS = {"of", "and", "from", "for", "to", "against", "on", "in"}     # words found inside an Act's name
ACT_STOPS = {"the", "under", "per", "by", "is", "are", "was", "what", "which", "does", "do", "did", "can", "will",
             "would", "should", "a", "an", "this", "that", "such", "any", "new", "old", "with", "as", "about", "if",
             "or", "my", "me", "i", "his", "her", "their", "its", "our", "your", "you", "he", "she", "they", "we",
             "says", "say", "how", "when", "where", "why", "not", "no", "violate", "violates", "apply", "applies"}
KINDS = {"article": "article", "articles": "article", "art": "article", "anuched": "article",
         "rule": "rule", "rules": "rule", "schedule": "schedule"}
NEGATIONS = {"not": "not", "no": "not", "nahi": "not", "nahin": "not", "nahee": "not", "nhi": "not", "na": "not",
             "mat": "not", "cannot": "not", "नहीं": "not", "नही": "not", "मत": "not", "non": "not",
             "never": "never", "kabhi": "never", "without": "without", "bina": "without", "बिना": "without",
             "neither": "not", "nor": "not", "none": "not", "nobody": "not", "nothing": "not",
             "refuse": "refuse", "refuses": "refuse", "refused": "refuse", "refusing": "refuse",
             "deny": "refuse", "denies": "refuse", "denied": "refuse", "except": "except", "unless": "except"}
ROLES = {                                                  # who is who: their order of appearance is compared too
    "husband": "husband", "pati": "husband", "wife": "wife", "patni": "wife", "biwi": "wife",
    "landlord": "landlord", "makanmalik": "landlord", "owner": "owner", "tenant": "tenant", "kirayedar": "tenant",
    "minor": "minor", "nabalig": "minor", "juvenile": "minor", "child": "child", "adult": "adult", "major": "adult",
    "employer": "employer", "employee": "employee", "worker": "employee", "buyer": "buyer", "seller": "seller",
    "accused": "accused", "victim": "victim", "complainant": "complainant", "witness": "witness",
    "plaintiff": "plaintiff", "defendant": "defendant", "petitioner": "petitioner", "respondent": "respondent",
    "father": "father", "mother": "mother", "son": "son", "daughter": "daughter", "brother": "brother",
    "sister": "sister", "parents": "parents", "woman": "woman", "women": "woman", "man": "man", "men": "man",
    "girl": "girl", "boy": "boy", "police": "police", "bank": "bank", "company": "company",
    "government": "government", "borrower": "borrower", "lender": "lender", "guarantor": "guarantor",
    "doctor": "doctor", "patient": "patient", "senior": "senior", "widow": "widow",
}
RELIEFS = {                                                # what is asked for, or about
    "bail": "bail", "zamanat": "bail", "jamanat": "bail", "anticipatory": "anticipatory", "interim": "interim",
    "regular": "regular", "default": "default", "bailable": "bailable", "cognizable": "cognizable",
    "compoundable": "compoundable", "fir": "fir", "arrest": "arrest", "arrested": "arrest", "giraftar": "arrest",
    "divorce": "divorce", "talaq": "divorce", "maintenance": "maintenance", "alimony": "maintenance",
    "custody": "custody", "eviction": "eviction", "evict": "eviction", "appeal": "appeal", "revision": "revision",
    "review": "review", "quash": "quash", "quashing": "quash", "compensation": "compensation",
    "muavza": "compensation", "injunction": "injunction", "stay": "stay", "punishment": "punishment",
    "sentence": "punishment", "saza": "punishment", "fine": "fine", "limitation": "limitation",
    "murder": "murder", "theft": "theft", "chori": "theft", "robbery": "robbery", "dacoity": "dacoity",
    "rape": "rape", "dowry": "dowry", "dahej": "dowry", "cheque": "cheque", "cheating": "cheating",
    "dhokha": "cheating", "defamation": "defamation", "kidnapping": "kidnapping", "abduction": "abduction",
    "attempt": "attempt", "abetment": "abetment", "conspiracy": "conspiracy", "consent": "consent",
    "registered": "registered", "unregistered": "unregistered", "oral": "oral", "written": "written",
    "civil": "civil", "criminal": "criminal", "warrant": "warrant", "summons": "summons", "notice": "notice",
    "married": "married", "unmarried": "unmarried", "pregnant": "pregnant", "death": "death", "dead": "death",
    "died": "death", "suicide": "suicide", "rent": "rent", "kiraya": "rent", "kiraye": "rent", "wages": "wages",
    "salary": "wages", "refund": "refund", "probation": "probation", "parole": "parole", "remand": "remand",
    "acquittal": "acquittal", "acquitted": "acquittal", "conviction": "conviction", "convicted": "conviction",
    "mutual": "mutual", "contested": "contested", "hindu": "hindu", "muslim": "muslim", "christian": "christian",
    "parsi": "parsi", "sikh": "sikh", "temporary": "temporary", "permanent": "permanent",
}
KINDS_OF_FACT = {"num": "a number", "act": "an Act", "ref": "an article, rule or schedule", "neg": "a negation",
                 "word": "a key word", "order": "who did what to whom"}


def material_facts(text):
    """The parts of a question that change the legal answer, as a sorted list of tagged strings.

    num:   every number, as digits or as a word (two -> 2), with a section's letter or sub-section kept
           (498a, 376(2)(n)); this covers ages, amounts, years and section numbers alike
    act:   Act abbreviations (IPC, BNS, NDPS ...) and any "... Act / Code / Sanhita" name
    ref:   "article", "rule", "schedule" (a bare number is otherwise read as a section)
    neg:   not, no, never, without, nahi, n't ...
    word:  key role and relief words (bail, anticipatory, husband, tenant, minor ...)
    order: the order in which the role words appear ("husband>wife" is not "wife>husband")
    """
    low = (text or "").casefold()
    low = re.sub(r"(?<=\d),(?=\d{2,3}(?!\d))", "", low)                 # 1,00,000 -> 100000
    low = re.sub(r"\bcan'?t\b", "can not", low)
    low = re.sub(r"n['’]t\b", " not", low)
    low = re.sub(r"\bmakan ?malik\b", "makanmalik", low)
    for pattern, short in ACT_NAMES.items():
        low = re.sub(rf"(?<![a-z]){pattern}(?![a-z])", f" {short} ", low)
    found = set()
    for number in re.findall(r"\d+(?:\.\d+)?(?:[a-z](?![a-z]))?(?:\([0-9a-z]{1,3}\))*", low):
        whole = re.fullmatch(r"\d+", number)
        found.add(f"num:{int(number) if whole else number}")
    words = re.findall(r"[a-zऀ-ॿ]+", low)
    roles = []
    for i, word in enumerate(words):
        single = word[:-1] if word.endswith("s") and len(word) > 3 else word
        if word in NUMBER_WORDS:
            found.add(f"num:{NUMBER_WORDS[word]}")
        if word in NEGATIONS:
            found.add(f"neg:{NEGATIONS[word]}")
        if word in ACT_SHORT:
            found.add(f"act:{word}")
        if word in KINDS:
            found.add(f"ref:{KINDS[word]}")
        relief = RELIEFS.get(word) or RELIEFS.get(single)
        if relief:
            found.add(f"word:{relief}")
        role = ROLES.get(word) or ROLES.get(single)
        if role:
            found.add(f"word:{role}")
            if role not in roles:
                roles.append(role)
        if word in ACT_ENDS:                                            # the name is the words just before it
            name = []
            for before in reversed(words[max(0, i - 7):i]):
                if before in ACT_STOPS or before in ACT_ENDS:
                    break
                name.insert(0, before)
            while name and name[0] in ACT_JOINS:
                name.pop(0)
            if name:
                found.add(f"act:{' '.join(name)}")
    if len(roles) > 1:
        found.add("order:" + ">".join(roles))
    return sorted(found)


# ------------------------------------------------------------------ what is compared

REPLY_FILLER = {"in", "on", "at", "it", "this", "that", "happened", "happen", "was", "is", "around", "about",
                "roughly", "approximately", "approx", "i", "think", "maybe", "probably", "near", "city", "state",
                "district", "town", "village", "of", "and", "year", "month", "saal", "mahina", "mein", "me", "hua",
                "tha", "thi", "from", "during", "ke", "ki", "ka", "early", "late", "mid", "end", "beginning",
                "sometime", "some", "time", "india", "yes", "ok", "okay"}
PLACE_WORDS = re.compile("|".join(rf"(?<![a-z])(?:{state}|{words})(?![a-z])" for state, words in STATES.items()))


def says_more(reply):
    """True if a reply to "where?" / "when?" holds anything besides a place and a date."""
    low = PLACE_WORDS.sub(" ", (reply or "").casefold())
    for _ in range(5):
        _, words = find_date(low, answering=True)
        if not words:
            break
        low = low.replace(words, " ")
    return any(w not in REPLY_FILLER and w not in IGNORED for w in re.findall(WORD, low))


def signature(case):
    """What has to agree before an old answer may be shown for a new question."""
    facts = [f for f in (case.get("facts") or [""]) if isinstance(f, str)] or [""]
    original, replies = facts[0], facts[1:]
    if replies and looks_unfinished(original):              # as in jallad_brain.understand: the reply completes it
        original, replies = f"{original} {replies[0]}", replies[1:]
    understood = normalise(case.get("understood", ""))
    own_words = ""
    if not case.get("follow_up") and not looks_unfinished(original):    # "and the punishment?" means nothing alone
        own_words = normalise(original)
    when = case.get("date")
    return {"keys": sorted({t for t in (understood, own_words) if t}),
            "place": case.get("place", ""),
            "period": "old codes" if when and date.fromisoformat(when) < NEW_CODES_FROM else "new codes",
            "original": own_words, "understood": understood,
            "material": material_facts(original),
            "replies": sorted(normalise(r) for r in replies if says_more(r))}


def library_version():
    """A short fingerprint of the Acts library the answers are checked against."""
    try:
        sha = json.loads(LIBRARY_META.read_text(encoding="utf-8")).get("chunks_sha256") or ""
    except (OSError, ValueError, AttributeError):
        sha = ""
    return f"acts:{sha[:12]}" if isinstance(sha, str) and sha else "acts:unknown"


def entries():
    found = []
    for path in (FOLDER.glob("*.json") if FOLDER.is_dir() else []):
        if path.suffix != ".json":                                      # never the decision log
            continue
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):                                   # one damaged file must not stop every question
            continue
        if isinstance(entry, dict) and isinstance(entry.get("match"), dict) and entry.get("approved"):
            found.append(entry)
    return sorted(found, key=lambda e: str(e["approved"]), reverse=True)


def _now():
    return datetime.now()


def _age_days(approved):
    try:
        then = datetime.fromisoformat(str(approved))
    except ValueError:
        return None
    return (_now() - then.replace(tzinfo=None)).total_seconds() / 86400


def _judge(entry, wanted, library):
    """(how far the entry got, why it stopped). "" as the reason means it may be reused."""
    match = entry["match"]
    if (entry.get("written") or {}).get("version") != 2:            # written in the old shape
        return 0, "the saved answer is in an old format"
    if match.get("place", "") != wanted["place"]:
        return 1, "different place"
    if match.get("period") != wanted["period"]:
        return 1, "different side of 1 July 2024"
    keys = set(match.get("keys") or [])
    if "material" not in match:                                     # saved by the older code
        if not (wanted["original"] and wanted["original"] in keys):
            return 2, "different question (an old-format entry matches the exact original question only)"
    elif wanted["original"] and wanted["original"] == match.get("original"):
        pass                                                        # the person's own words are the same
    elif keys & set(wanted["keys"]):                                # only the model's reading agrees
        mine, theirs = set(wanted["material"]), set(match["material"])
        if mine != theirs:
            kinds = sorted({KINDS_OF_FACT.get(tag.split(":")[0], "a detail") for tag in mine ^ theirs})
            return 3, "same reading but the original words differ in " + ", ".join(kinds)
    else:
        return 2, "different question"
    if list(match.get("replies") or []) != wanted["replies"]:
        return 4, "different replies to the follow-up questions"
    age = _age_days(entry.get("approved"))
    if age is None:
        return 5, "the approval date cannot be read"
    if age > MAX_AGE_DAYS:
        return 5, f"approved more than {MAX_AGE_DAYS} days ago"
    if "library" not in entry:
        return 6, "saved before library versions were recorded"
    if library == "acts:unknown":
        return 6, "the current law library could not be identified"
    if entry["library"] != library:
        return 6, "the law library has changed since the answer was approved"
    return 7, ""


def _consider(case):
    wanted, library, chosen, rows = signature(case), library_version(), None, []
    for entry in entries():                                             # newest approval wins
        try:
            stage, reason = _judge(entry, wanted, library)
        except Exception:                                               # a malformed entry is skipped, not fatal
            stage, reason = 0, "the saved entry could not be read"
        if not reason and chosen is None:
            chosen = entry
            rows.append((entry, "reused", "same question, place, period and library", stage))
        else:
            rows.append((entry, "skipped", reason or "a newer approved answer for the same question was used", stage))
    return chosen, rows


def explain(case):
    """Why each saved entry was or was not reused for this question."""
    return [{"entry": entry.get("id"), "decision": decision, "reason": reason}
            for entry, decision, reason, _ in _consider(case)[1]]


def _fingerprint(case):
    facts = case.get("facts") or [""]
    text = normalise(facts[0] if isinstance(facts[0], str) else "") or normalise(case.get("understood", ""))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _record(case, chosen, rows):
    """One line per lookup. Holds a fingerprint of the question, never its words."""
    try:
        if chosen is not None:
            reason = next(reason for entry, decision, reason, _ in rows if decision == "reused")
        elif not rows:
            reason = "no saved answers"
        else:                                                           # the entry that came closest explains most
            _, _, reason, stage = max(rows, key=lambda row: row[3])
            reason = reason if stage >= 3 else "no saved answer for this question, place and period"
        line = {"time": datetime.now().isoformat(timespec="seconds"), "question": _fingerprint(case),
                "entry": chosen.get("id") if chosen is not None else None,
                "decision": "reused" if chosen is not None else "not reused", "reason": reason}
        FOLDER.mkdir(parents=True, exist_ok=True)
        with open(FOLDER / DECISIONS, "a", encoding="utf-8") as log:
            log.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:                                                   # the log must never break an answer
        pass


def find(case):
    chosen, rows = _consider(case)
    _record(case, chosen, rows)
    return chosen


def save(ticket):
    """Keep what the person was shown. Returns False for tickets too old to be matched."""
    if not ticket.get("case"):
        return False
    match = signature(ticket["case"])
    entry_id = hashlib.sha1(json.dumps(match, sort_keys=True).encode()).hexdigest()[:10]
    entry = {"id": entry_id, "match": match, "question": ticket["question"],
             "approved": ticket.get("decided") or datetime.now().isoformat(timespec="seconds"),
             "library": library_version(),
             **{key: ticket.get(key) for key in ("written", "view", "warnings", "answer", "note", "helplines")}}
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / f"{entry_id}.json").write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def remove(entry_id):
    path = FOLDER / f"{entry_id}.json"
    if not entry_id.isalnum() or not path.is_file():
        return False
    path.unlink()
    return True

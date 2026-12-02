"""Jallad's brain: understand the question, ask for what is missing, set aside laws that do not fit.

A language model (set in .env) reads language. Code makes the decisions that must not vary:
which place and date were stated, what to ask, which regional laws apply, which laws are
never removed. Nothing is ever deleted silently; set-aside laws are listed with a reason.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

import llm
import section_map
from step3_judgment_search import adds_law

NEW_CODES_FROM = date(2024, 7, 1)       # BNS, BNSS and BSA came into force


def ask_model(system, user, schema, temperature=0, agent="JALLAD"):
    """One structured answer from this agent's model (see .env), or None if it is not available."""
    return llm.ask(agent, system, user, schema, temperature)


# ------------------------------------------------------------------ place (code, not model)

STATES = {
    "andhra pradesh": "andhra|आंध्र|vijayawada|visakhapatnam|vizag",
    "arunachal pradesh": "arunachal", "assam": "assam|असम|guwahati", "bihar": "bihar|बिहार|patna",
    "chhattisgarh": "chhattisgarh|raipur", "goa": "goa|गोवा", "gujarat": "gujarat|गुजरात|ahmedabad|surat",
    "haryana": "haryana|हरियाणा|gurgaon|gurugram|faridabad", "himachal pradesh": "himachal|shimla",
    "jharkhand": "jharkhand|ranchi", "karnataka": "karnataka|bangalore|bengaluru|mysore|mysuru",
    "kerala": "kerala|keralam|kochi|trivandrum", "madhya pradesh": "madhya pradesh|bhopal|indore",
    "maharashtra": "maharashtra|महाराष्ट्र|mumbai|bombay|मुंबई|pune|nagpur|thane",
    "manipur": "manipur|imphal", "meghalaya": "meghalaya|shillong", "mizoram": "mizoram", "nagaland": "nagaland",
    "odisha": "odisha|orissa|bhubaneswar", "punjab": "punjab|पंजाब|ludhiana|amritsar",
    "rajasthan": "rajasthan|राजस्थान|jaipur|jodhpur", "sikkim": "sikkim",
    "tamil nadu": "tamil ?nadu|chennai|madras|coimbatore", "telangana": "telangana|hyderabad",
    "tripura": "tripura", "uttar pradesh": "uttar pradesh|u\\.p\\.|up mein|up me|उत्तर प्रदेश|lucknow|लखनऊ|noida|kanpur|varanasi|agra",
    "uttarakhand": "uttarakhand|dehradun", "west bengal": "west bengal|bengal|kolkata|calcutta",
    "delhi": "delhi|दिल्ली|dilli", "jammu and kashmir": "jammu|kashmir|srinagar", "ladakh": "ladakh",
    "chandigarh": "chandigarh", "puducherry": "puducherry|pondicherry",
    "andaman and nicobar": "andaman", "lakshadweep": "lakshadweep",
    "dadra and nagar haveli and daman and diu": "daman|diu|dadra", "ajmer": "ajmer|अजमेर",
}

# a word in an Act's title -> the places where such a law can be relevant
TITLE_PLACES = {
    "madras": {"tamil nadu", "andhra pradesh", "kerala", "karnataka"},
    "bombay": {"maharashtra", "gujarat", "karnataka"},
    "bengal": {"west bengal", "bihar", "odisha", "jharkhand", "assam"},
    "calcutta": {"west bengal"}, "oudh": {"uttar pradesh"}, "agra": {"uttar pradesh"},
    "north-western provinces": {"uttar pradesh"}, "ajmer": {"ajmer", "rajasthan"},
    "hyderabad": {"telangana"}, "mysore": {"karnataka"}, "coorg": {"karnataka"},
    "murshidabad": {"west bengal"}, "ayodhya": {"uttar pradesh"}, "aligarh": {"uttar pradesh"},
    "banaras": {"uttar pradesh"}, "allahabad": {"uttar pradesh"}, "nalanda": {"bihar"},
    **{state: {state} for state in STATES if state != "ajmer"},
    "andhra": {"andhra pradesh", "telangana"}, "orissa": {"odisha"}, "pondicherry": {"puducherry"},
    "goa": {"goa", "dadra and nagar haveli and daman and diu"},
}
NATIONAL_DESPITE_NAME = ("delhi special police establishment",)


def find_place(text):
    low = text.casefold()
    for state, words in STATES.items():
        if re.search(rf"(?<![a-z])(?:{state}|{words})(?![a-z])", low):
            return state
    return ""


def regions_of(title):
    """Places named in an Act's title; empty set means the title does not limit it."""
    low = (title or "").casefold()
    if any(name in low for name in NATIONAL_DESPITE_NAME):
        return set()
    found = set()
    for word, places in TITLE_PLACES.items():
        if re.search(rf"(?<![a-z]){word}(?![a-z])", low):
            found |= places
    return found


# ------------------------------------------------------------------ date (code, not model)

MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
RECENT = (r"\b(today|yesterday|last (night|week|month)|this (week|month)|(?:\d+ )?days? ago|(?:\d+ )?weeks? ago|aaj|kal|parso|"
          r"abhi|pichle (hafte|mahine)|din pehle|hafte pehle|mahine pehle)\b|आज|कल|पिछले (हफ्ते|महीने)")
NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5}
AGO = (r"\b(\d{1,2}|" + "|".join(NUMBER_WORDS) + r") (years?|months?|saal|mahine|mahina) (ago|pehle|pahle)\b")


def find_date(text, answering=False):
    """(date or None, words the person used). `answering`: a reply to 'when?', so a bare year counts."""
    low = text.casefold()
    month = "|".join(MONTHS) + "|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec"
    found = re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-]((?:19|20)\d\d)\b", low)
    if found:
        try:
            return date(int(found[3]), int(found[2]), int(found[1])), found[0]
        except ValueError:
            pass
    found = re.search(rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)? )?({month})[a-z]*,? ((?:19|20)\d\d)\b", low)
    if found:
        number = next(i for name, i in MONTHS.items() if name.startswith(found[2][:3]))
        return date(int(found[3]), number, min(int(found[1] or 1), 28)), found[0]
    found = re.search(AGO, low)
    if found:                   # "3 years ago" is before 1 July 2024: the old codes may apply (step 5, 2026-12-02)
        count = int(found[1]) if found[1].isdigit() else NUMBER_WORDS[found[1]]
        months = count * (1 if found[2].startswith(("month", "mahin")) else 12)
        today = date.today()
        year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
        return date(year, month + 1, min(today.day, 28)), found[0]
    found = re.search(RECENT, low)
    if found:
        return date.today(), found[0]
    pattern = r"\b((?:19|20)\d\d)\b" if answering else r"\b(?:in|since|year|saal) ((?:19|20)\d\d)\b|\b((?:19|20)\d\d) (?:mein|me)\b"
    found = re.search(pattern, low)
    if found:
        year = int(next(g for g in found.groups() if g))
        return date(year, 1, 1), found[0]
    return None, ""


# ------------------------------------------------------------------ understand

# Hindi and Hinglish legal words the small model tends to mistranslate; code adds the English term
GLOSSARY = {
    r"yaun (shoshan|utpidan)|यौन (शोषण|उत्पीड़न)": "sexual abuse",
    r"zamanat|jamanat|ज़मानत|जमानत": "bail", r"giraftar|गिरफ्तार": "arrest",
    r"muavza|muawza|मुआवज़ा|मुआवजा": "compensation", r"kiray[ae]|किराया|किराये": "rent",
    r"makan ?malik|मकान ?मालिक": "landlord", r"kirayedar|किरायेदार": "tenant",
    r"talaq|तलाक": "divorce", r"dahej|दहेज": "dowry", r"chori|चोरी": "theft",
    r"dhokha|धोखा": "cheating", r"dhamki|धमकी": "criminal intimidation", r"maar ?peet|मारपीट": "assault",
    r"vasiyat|वसीयत": "will", r"tankhwah|vetan|वेतन": "wages",
    r"\b(ganja|charas|smack|heroin|afeem|opium|cocaine|brown sugar|doda|poppy straw|mdma)\b|गांजा|चरस|अफीम":
        "narcotic drugs and psychotropic substances",
}


# whether someone is describing their own trouble: the model missed this often, so code checks too
ASKING_ONLY = r"\b(tell|explain to|show) me\b|\bmujhe (batao|bataiye|batayein|samjhao|samjhaiye)\b|मुझे (बताओ|बताइए|समझाइए)"
FIRST_PERSON = (r"\b(my|me|mine|our|us|mujhe|mujhse|mera|mere|meri|maine|hamara|hamare|hamari|humare|hume|humein)\b"
                r"|\bi (was|am|got|had|have(?! to\b))\b|मुझे|मुझसे|मेरा|मेरे|मेरी|मैंने|हमारा|हमारे|हमें")
VIOLENCE = (r"\b(beat\w*|hit(s|ting)? me|attack\w*|kill\w*|threat\w*|assault\w*|rape\w*|maar\w*|peet\w*|pitai|"
            r"dhamki|jaan se)\b|मारत|मारा|पीट|धमकी|बलात्कार")
EMERGENCY = "If you or someone else is in danger now, call 112 (emergency) or 181 (women's helpline)."


# In Hindi written in English letters "me" means "in" ("BNS me kaun sa section hai?"), not the person.
# Such a question was taken for the person's own trouble and asked "in which state or city did this happen?".
HINGLISH = r"\b(hai|hain|kya|kaun|kaunsa|kitna|kitni|kaise|kab|hui|hua|hota|hoti|nahi|nahin|ka|ki|ko|ab|aur|tha|thi)\b"


ASK_BACK = False            # True: ask for the place (and the date of a crime) before answering


def is_own_trouble(text):
    low = re.sub(ASKING_ONLY, " ", text.casefold())
    if re.search(HINGLISH, low):
        low = re.sub(r"\b(me|mein)\b", " ", low)
    return bool(re.search(FIRST_PERSON, low))


def in_danger(text):
    low = text.casefold()
    return bool(re.search(VIOLENCE, low)) and is_own_trouble(low)


# everyday words -> the words the statute uses, so search can find the section. The list is kept in
# statute_words.json next to this file (pattern, words, and a note on why and when each was added).
STATUTE_WORDS_FILE = Path(__file__).resolve().with_name("statute_words.json")


def load_statute_words(path=STATUTE_WORDS_FILE):
    """The thesaurus file as {pattern: statute words}, in the file's order. Every pattern must compile."""
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    words = {}
    for entry in entries:
        re.compile(entry["pattern"])
        words[entry["pattern"]] = entry["words"]
    return words


STATUTE_WORDS = load_statute_words()
KILLING = re.compile(r"\b(kill\w*|murder\w*|shot dead|stabbed to death|beat\w* to death)\b")
VEHICLE_HIT = re.compile(r"\b(hit|ran over|run over|knock\w* down)\b.{0,40}\b(car|bike|vehicle|truck|scooter|bus)\b"
                         r"|\b(car|bike|vehicle|truck|scooter|bus)\b.{0,40}\b(hit|ran over|run over|knock\w*)\b")
BY_ACCIDENT = re.compile(r"\b(accident\w*|negligen\w*|rash\w*)\b")


def statute_words(text):
    low = text.casefold()
    words = [w for pattern, w in STATUTE_WORDS.items() if re.search(pattern, low)]
    if re.search(r"\bquash\w*", low):       # quashing an FIR is not about registering one: the FIR words found BNSS 173
        words = [w for w in words if not w.startswith("information relating to a cognizable offence given to officer")]
    if VEHICLE_HIT.search(low):                 # hitting someone with a vehicle is not murder
        words.append("causing death by negligence, duty of driver in case of accident and injury to a person")
    elif KILLING.search(low):
        words.append("causing death by negligence" if BY_ACCIDENT.search(low) else
                     "criminal intimidation" if re.search(r"\bthreat\w*|\bwill kill\b|\bgoing to kill\b", low) else
                     "murder, culpable homicide" + (", punishment for murder" if CONSEQUENCE.search(low) else ""))
    return words


# "what if I kill ...", "what happens to me", "how many years": the person wants the punishment too. Without these
# words the search found what murder IS (BNS 101) but not its punishment (BNS 103), and the answer left it out.
# "death penalty" too (step 5, 2026-12-02: "When can a court give the death penalty for murder?" found BNS 101 and
# 105 but not BNS 103, the section that gives the death penalty).
CONSEQUENCE = re.compile(r"\bwhat (if|happens|will happen)\b|\bpunish\w*|\bsentence\w*|\bpenalt\w*|\bjail\b|\bprison\b|"
                         r"\bhow (many|long)\b|\bwill (i|he|she|they|my)\b.{0,30}\b(get|go|be)\b|\bconsequence\w*|\bsaza\b")


def glossary_terms(text):
    return [english for pattern, english in GLOSSARY.items() if re.search(pattern, text.casefold())]


READ_SCHEMA = {"type": "object", "properties": {
    "english_question": {"type": "string"}, "follow_up": {"type": "boolean"},
    "own_incident": {"type": "boolean"}, "criminal_or_police": {"type": "boolean"}},
    "required": ["english_question", "follow_up", "own_incident", "criminal_or_police"]}

READ_SYSTEM = """You read a question sent to an Indian legal help desk. Fill in the fields.
english_question: the question in plain English. If it only makes sense together with the PREVIOUS question
(words like "that", "it", "and the punishment?"), write it out in full using the previous question.
Never add a law, section number, place, date or fact that was not written.
follow_up: true only if the question depends on the PREVIOUS question.
own_incident: true if something actually happened (or is happening) to the person or someone they know.
false for general questions about what the law says.
criminal_or_police: true if it involves police, arrest, FIR, bail, a crime or a criminal case.
Hindi words: yaun shoshan = sexual abuse; zamanat = bail; giraftar = arrest; muavza = compensation;
kiraya = rent; makan malik = landlord; dahej = dowry; pati = husband; patni = wife; sasural = in-laws;
maarna, maarte, peetna = to beat; dhamki = threat; saman = belongings; bina = without; chori = theft.
In Hindi written in English letters: me, mein = in (not "me"); ab = now; kaun sa = which; kya = what / whether.
A question that only asks which section applies or what the punishment is, is a general question (own_incident false).
Keep who did what to whom exactly as written."""


TERMS_SCHEMA = {"type": "object", "properties": {
    "terms": {"type": "array", "maxItems": 3, "items": {"type": "string", "maxLength": 90}}}, "required": ["terms"]}
TERMS_SYSTEM = """You help search Indian law. Read the QUESTION and write 2 or 3 short English phrases that the
HEADING of the relevant section of an Indian Act, or a Supreme Court judgment, would use for this legal issue.
Examples of the style (other topics): "eviction of tenant for bona fide personal requirement of landlord",
"maintenance of parents and senior citizens", "cancellation of bail", "specific performance of contract".
If the QUESTION names an old section (IPC, CrPC 1973 or the Indian Evidence Act), write the HEADING of that old
section in words (for example "cheating and dishonestly inducing delivery of property" for IPC 420, "murder" for
IPC 302, "anticipatory bail" for CrPC 438): the same heading is used in the new codes (BNS, BNSS, BSA).
Write in English only. No Act names, no section numbers, no facts from the story, no answer."""


def search_terms(english):
    """Statute-style phrases that help the search find the right section. Never shown to anyone."""
    reply = ask_model(TERMS_SYSTEM, f"QUESTION: {english}", TERMS_SCHEMA)
    return [str(t) for t in (reply or {}).get("terms", [])][:3]


# Codes and Acts a model phrase may name. The model wrote "right to private defence under ipc" for a 2026
# question that never named the IPC, and the search then treated the IPC as named by the person (benchmark L11).
CODE_NAMES = {
    "ipc": r"\bi\.?\s?p\.?\s?c\b|\bindian penal code\b|\bpenal code\b",
    "crpc": r"\bcr\.?\s?p\.?\s?c\b|\bcode of criminal procedure\b|\bcriminal procedure code\b",
    "cpc": r"\bc\.?\s?p\.?\s?c\b|\bcode of civil procedure\b|\bcivil procedure code\b",
    "evidence": r"\bevidence act\b|\bi\.?\s?e\.?\s?a\b",
    "bns": r"\bbns\b|\bbharatiya nyaya sanhita\b",
    "bnss": r"\bbnss\b|\bbharatiya nagarik suraksha sanhita\b",
    "bsa": r"\bbsa\b|\bbharatiya sakshya adhiniyam\b",
}
ANY_ACT = re.compile(r"\bAct\b|\b(?:act|adhiniyam)\b,?\s*(?:of\s*)?\d{4}|\bunder the \w+(?: \w+)? act\b")
MAX_MODEL_TERMS = 3


def names_unasked_law(allowed, term):
    """A model phrase that names a code or an Act the person's own words do not name."""
    asked, low = allowed.casefold(), term.casefold()
    for pattern in CODE_NAMES.values():
        if re.search(pattern, low) and not re.search(pattern, asked):
            return True
    return bool(ANY_ACT.search(term)) and not re.search(r"\bact\b|अधिनियम|एक्ट|adhiniyam", asked)


def model_terms(raw, allowed, english, already=()):
    """The model's phrases made safe and stable: no Act, code, section or number the person never wrote, no
    Hindi echo, nothing already in the question or in `already`; deduped, sorted, at most MAX_MODEL_TERMS."""
    seen = {t.casefold() for t in already}
    kept = {}
    for term in raw:
        term = " ".join(str(term).split()).strip(" .;,")
        key = term.casefold()
        hindi = any(re.search(pattern, key) for pattern in GLOSSARY)       # echoed from the word list
        if (term and len(term.split()) >= 2 and not hindi and not adds_law(allowed, term)
                and not names_unasked_law(allowed, term) and key not in english.casefold()
                and key not in seen):
            kept[key] = min(term, kept.get(key, term))      # one spelling, whatever order the model gave
    return [kept[k] for k in sorted(kept)][:MAX_MODEL_TERMS]


def ordered_terms(question, english, raw_model_terms, allowed):
    """Search words in a fixed order: the law's own words (from code) lead, then the glossary, then the model's."""
    terms = []
    for term in statute_words(question + " " + english) + [
            t for t in glossary_terms(question) if t not in english.casefold()]:
        if term.casefold() not in {t.casefold() for t in terms}:
            terms.append(term)
    return terms + model_terms(raw_model_terms, allowed, english, terms)


PARTS_SCHEMA = {"type": "object", "properties": {
    "parts": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 140}}}, "required": ["parts"]}
PARTS_SYSTEM = """Split the QUESTION into the separate things the person asks, at most 4.
Write each part as a short question in the person's own words. If the person asks only one thing, give one part.
Do not add any law, section number, fact, advice or answer. Do not split one question into its details.
A fact the person tells ("My father died in 2010", "I lived with him for five years") or a condition ("even if
the offence is not compoundable") is part of the question it belongs to, never a part of its own."""

# Step 5 (2026-12-02): the model made facts and conditions into parts ("My father died in 2010.", "I lived with my
# partner for five years without marriage.", "Is the offence not compoundable?" from "... even if the offence is
# not compoundable?"). Insight was then told to "cover" a fact, and a condition was asked as a question of its own.
QUESTION_START = re.compile(r"^(can|could|is|are|am|was|were|do|does|did|will|would|shall|should|must|may|might|has|"
                            r"have|had|what|who|whom|whose|when|where|why|how|which|whether|kya|kaun|kaise|kab|kitna|"
                            r"kitni|kyun|kahan)\b", re.IGNORECASE)
CONDITION = re.compile(r"\b(?:even if|even though|although|though|unless|whether or not)\b([^?.;]*)", re.IGNORECASE)
PART_FILLER = {"is", "are", "am", "was", "were", "be", "the", "a", "an", "not", "it", "this", "that", "if", "can",
               "do", "does", "did", "will", "would", "what", "my", "i", "me", "of", "to", "in", "and", "or"}


def is_question(part):
    """A part is a question when it ends with '?' or starts like one; a told fact is not."""
    return part.rstrip().endswith("?") or bool(QUESTION_START.search(part.strip()))


def only_a_condition(part, english):
    """The part only repeats a condition of the question ("even if X" -> "Is X?")."""
    words = set(re.findall(r"[a-z]+", part.casefold())) - PART_FILLER
    return bool(words) and any(words <= set(re.findall(r"[a-z]+", m[1].casefold())) for m in CONDITION.finditer(english))


def question_parts(english, allowed):
    """The separate questions inside one message ("what punishment can I face AND can the court order
    compensation?"), so that no part is skipped silently later. [] when there is only one, or the model
    cannot be asked, or a part adds a law or number the person never wrote (code checks that). A told fact
    or a repeated condition is not a part (code checks that too)."""
    if not re.search(r"\band\b|\bor\b|\balso\b|[?,;].*\S", english, re.IGNORECASE):
        return []
    reply = ask_model(PARTS_SYSTEM, f"QUESTION: {english}", PARTS_SCHEMA)
    parts = []
    for part in (reply or {}).get("parts", []):
        part = " ".join(str(part).split())
        if (len(part.split()) >= 3 and not adds_law(allowed, part) and is_question(part)
                and not only_a_condition(part, english) and part.casefold() not in {p.casefold() for p in parts}):
            parts.append(part)
    return parts if len(parts) > 1 else []


DANGLING = {"for", "fot", "of", "the", "a", "an", "to", "in", "on", "if", "and", "or", "about", "under", "is", "when",
            "ka", "ki", "ke", "liye", "agar", "aur"}


def looks_unfinished(text):
    """A message cut off in the middle ("what is the punishment for"), or a single word."""
    words = re.findall(r"[\w'ऀ-ॿ]+", text.casefold())
    return len(words) < 2 or (words[-1] in DANGLING and not text.rstrip().endswith("?"))


def new_section_pins(named, already=""):
    """"Section 318 BNS" for each old section the person names ("420 IPC"): the pattern library reads that form
    as an exact reference, so the search pins the new section beside the old one (which stays in the question).
    Only near-identical and close rows of the comparison table: a pinned section is always kept and shown as
    one the person named, so a weak row (IPC 438 -> BNS 327, Evidence Act 27 -> BSA 23) would put a possibly
    unrelated section in front of the reader as if asked for. Weak rows get only the note in the answer."""
    pins = []
    for m in section_map.mapped_in(named):
        pin = f"Section {m['new_section']} {m['new_short']}"
        if m["relation"] in section_map.STRONG and pin not in pins and pin.casefold() not in already.casefold():
            pins.append(pin)
    return pins


def understand(case_file, past):
    """Called by Jallad. Returns what to add to the case file."""
    question, replies = case_file["facts"][0], case_file["facts"][1:]
    if replies and looks_unfinished(question):              # the reply completes what was cut off
        question, replies = f"{question} {replies[0]}", replies[1:]
    elif looks_unfinished(question) and not case_file.get("asked"):
        return {"missing": ["your question looks unfinished. Please type the rest of it."]}
    previous = past[-1] if past else None
    reading = ask_model(READ_SYSTEM, f"PREVIOUS question: {previous['question'] if previous else '(none)'}\n"
                                     f"NEW question: {question}", READ_SCHEMA)
    warnings = []
    if reading is None:
        reading = {"english_question": question, "follow_up": False, "own_incident": False,
                   "criminal_or_police": False}
        warnings.append("Jallad's language model is not running: the question was searched as typed.")
    follow_up = bool(previous) and reading["follow_up"]
    english = reading["english_question"].strip() or question
    allowed = question + (" " + previous["question"] if follow_up else "")
    if adds_law(allowed, english):
        warnings.append("The English version added a law you did not mention, so your own words were searched.")
        english = question
    # search words only; code drops any Act, code, section or number the person did not write. With no model,
    # search_terms gives [] and the statute words still map the person's everyday words.
    terms = ordered_terms(question, english, search_terms(english), allowed)
    search_text = english + (f" ({', '.join(terms)})" if terms else "")
    pins = new_section_pins(question + " " + english, search_text)
    if pins:
        search_text += f" ({', '.join(pins)})"

    everything = " ".join(case_file["facts"])
    place = find_place(everything)
    when, when_words = find_date(question)
    for reply in replies:
        if when is None:
            when, when_words = find_date(reply, answering=True)
    own = reading["own_incident"] or is_own_trouble(question)
    criminal = reading["criminal_or_police"] or in_danger(question)
    urgent = EMERGENCY if in_danger(everything) else ""
    if follow_up:                                           # a follow-up keeps what was already said
        place = place or previous.get("place", "")
        if when is None and previous.get("date"):
            when, when_words = date.fromisoformat(previous["date"]), previous.get("date_words", "")
        own, criminal = own or previous.get("own", False), criminal or previous.get("criminal", False)

    missing = []
    # The owner switched the questions back off (2026-12-01): "Someone cheated me. What can I do?" was met with
    # "in which state or city did this happen?", which no person expects. Without a place, laws of one State are
    # set aside with a warning; without a date, the new codes are used and the answer says so.
    if ASK_BACK and own and not case_file.get("asked"):     # ask once only
        if not place:
            missing.append("in which state or city did this happen?")
        if criminal and when is None:
            missing.append("roughly when did it happen (month and year)?")
    if missing:
        return {"missing": missing, "urgent": urgent, "understood": english}
    if urgent:
        warnings.insert(0, urgent)

    if own and not place:
        warnings.append("Place not known: laws that apply only in one place were set aside.")
    if own and criminal and when is None:
        warnings.append("Date not known: this assumes it happened on or after 1 July 2024.")
    if criminal and when and when < NEW_CODES_FROM:
        year_only = when.month == 1 and when.day == 1
        if year_only and when.year == 2024:
            warnings.append("The new criminal codes began on 1 July 2024: the month in 2024 matters.")
        else:
            warnings.append("BEFORE 1 JULY 2024: the older codes (IPC, CrPC, Evidence Act) may apply. "
                            "They are NOT in the law library.")
    foreign = foreign_law(question + " " + english)
    if foreign:
        warnings.append(f"FOREIGN LAW: the question is about the law of {foreign}; the library holds Indian law only.")
    return {"question": search_text, "understood": english, "missing": [], "place": place, "date": when.isoformat() if when else "",
            "date_words": when_words, "own": own, "criminal": criminal, "follow_up": follow_up,
            "warnings": warnings, "foreign": foreign, "parts": question_parts(english, allowed + " " + english)}


FOREIGN = {"the United Kingdom": r"united kingdom|\buk\b|england|britain|british law",
           "the United States": r"united states|\busa\b|\bu\.s\.(a\.)?|american law|\bamerica\b",
           "Canada": r"\bcanad", "Australia": r"australia", "Pakistan": r"pakistan", "Bangladesh": r"bangladesh",
           "Nepal": r"\bnepal", "the UAE": r"\buae\b|dubai|abu dhabi", "Singapore": r"singapore"}


def foreign_law(text):
    """The country whose law a question asks about, when it is not India ("" otherwise). Code, not model."""
    low = text.casefold()
    if re.search(r"\bindia|\bbharat", low) or find_place(text):   # "my employer in Dubai ... I am in Mumbai"
        return ""
    return next((country for country, pattern in FOREIGN.items() if re.search(pattern, low)), "")


# ------------------------------------------------------------------ check the researchers' laws

# laws of general application: the model is never allowed to remove them
NEVER_REMOVE = ("bharatiya nyaya sanhita", "bharatiya nagarik suraksha sanhita", "bharatiya sakshya",
                "constitution of india", "code of civil procedure")

FIT_SCHEMA = {"type": "object", "properties": {"reason": {"type": "string", "maxLength": 200}, "fits": {"type": "boolean"}},
              "required": ["reason", "fits"]}

FIT_SYSTEM = """You check whether one section of an Indian Act is about the person's situation.
Many Acts give powers or rules ONLY for their own subject: for example only for offences against that Act,
only for motor vehicles, cantonments, forests, railways, armed forces or essential services.
If the person's question is not about that subject, fits is false.
If the section could reasonably help answer the question, fits is true.
reason: at most 15 words."""


# personal laws apply only to people of one religion: never used unless the question shows it
PERSONAL_LAWS = {
    "Hindus, Sikhs, Jains or Buddhists": (("hindu marriage", "hindu succession", "hindu adoptions", "hindu minority"),
                                          r"\b(hindu|sikh|jain|buddhist|coparcen\w*|joint family|huf|mitakshara|saptapadi)\b"),
    "Christians": (("divorce act, 1869", "christian marriage"), r"\b(christian|church)\b"),
    "Parsis": (("parsi",), r"\bparsi\b"),
    "Muslims": (("muslim women", "dissolution of muslim", "muslim personal law"),
                r"\b(muslim|islam\w*|talaq|nikah|iddat|mehr|khula|shariat)\b"),
}


HINDU_LAW_NOTE = ("HINDU FAMILY LAW: applies to Hindus, Sikhs, Jains and Buddhists; people of other religions "
                  "have their own family laws.")


def personal_law_misfit(title, case_file):
    """'applies only to Christians' when the question never shows the person is one; else ''."""
    said = " ".join([case_file.get("question", "")] + list(case_file.get("facts", []))).casefold()
    for people, (acts, words) in PERSONAL_LAWS.items():
        if any(a in title for a in acts) and not re.search(words, said):
            return f"applies only to {people} (your question does not say this applies to you)"
    return ""


# wording that shows a power or rule is limited to its own Act or to listed sections
LIMITED = (r"\bthis act\b|punishable under (sub-)?section|offence under section|under that section|"
           r"cantonment|railway|forest")
NEW_CODES = ("bharatiya nyaya sanhita", "bharatiya nagarik suraksha sanhita", "bharatiya sakshya")
# the codes the new ones replaced (the IPC and CrPC 1973 were added to the library on 2026-12-01, owner-approved)
# also the short and odd titles other stores use ("CRPC 1973", "the Code of Criminal Procedure Act"; 2026-12-02)
OLD_CODES = re.compile(r"indian penal code|code of criminal procedure,? 1973|code of criminal procedure act|"
                       r"\bcr\.?p\.?c\.?,? 1973\b|\bi\.?p\.?c\.?,? 1860\b|indian evidence act", re.IGNORECASE)


def validate(case_file, result):
    """Jallad's check of the Legal Researcher's work.

    Code sets aside regional laws. The small model is trusted much less: it may only question a section
    that is worded as limited to its own Act, never one in an Act the person named, and never all of them.
    """
    kept, aside, doubtful, notes_extra = [], [], [], []
    place = case_file.get("place", "")
    when = case_file.get("date")
    before_new_codes = bool(when) and date.fromisoformat(when) < NEW_CODES_FROM
    for hit in result["hits"]:
        replaced = bool(OLD_CODES.search(hit.get("act") or "")) and not before_new_codes
        if hit.get("origin") != "pdf" or "act" not in hit or hit.get("exact_reference") \
                or (replaced and hit.get("named_act")):
            kept.append({**hit, "replaced": replaced})      # a section the person named is always shown
            continue
        title = hit["act"].casefold()
        if replaced:                # the IPC / CrPC / Evidence Act govern only events before 1 July 2024
            aside.append({**hit, "why": "replaced on 1 July 2024 by the Bharatiya Nyaya Sanhita, Nagarik Suraksha "
                                        "Sanhita or Sakshya Adhiniyam; it applies only to events before that date"
                                        + ("" if when else " (you have not given a date)")})
            continue
        misfit = "" if hit.get("named_act") else personal_law_misfit(title, case_file)
        # Hindu family law covers most people in India: dropping it when the question names no religion left
        # custody, guardianship and divorce questions with no law at all (benchmark A34, A35, A37, D29; 2026-12-02).
        # It is kept with a caution; the other personal laws are still set aside unless the question shows them.
        if misfit and misfit.startswith("applies only to Hindus"):
            kept.append({**hit, "caution": misfit})
            if HINDU_LAW_NOTE not in notes_extra:
                notes_extra.append(HINDU_LAW_NOTE)
            continue
        if misfit:
            aside.append({**hit, "why": misfit})
            continue
        regions = regions_of(title)
        if regions and place not in regions:
            where = ", ".join(sorted(regions)).title()
            aside.append({**hit, "why": f"applies only in or about: {where}"
                          + ("" if place else " (you have not said you are there)")})
            continue
        if (hit.get("named_act") or any(name in title for name in NEVER_REMOVE)
                or not re.search(LIMITED, f"{hit['text']} {title}".casefold())):
            kept.append(hit)
            continue
        verdict = ask_model(FIT_SYSTEM, f"QUESTION: {case_file['question']}\n\nACT: {hit['act']}\n"
                                        f"SECTION HEADING: {hit.get('heading')}\nTEXT: {hit['text'][:3000]}", FIT_SCHEMA)
        if verdict is None or verdict["fits"]:
            kept.append(hit)
        else:
            doubtful.append({**hit, "why": "Jallad judged it off-subject: " + verdict["reason"]})
    # The fit check asks whether an ACT is limited to another subject. When another section of the same Act was
    # kept, the Act is on the question's subject, so the model's "off-subject" for its other sections is not
    # trusted (step 5, 2026-12-02: 27 of 65 removals in the 54-question runs were of this kind, e.g. the Domestic
    # Violence Act's definition of "shared household" for a question about the shared household, and a Public
    # Premises Act section rejected "because it requires notice before eviction" for a notice question).
    kept_acts = {h.get("act") for h in kept if h.get("act")}
    kept += [{key: value for key, value in hit.items() if key != "why"} for hit in doubtful if hit["act"] in kept_acts]
    doubtful = [hit for hit in doubtful if hit["act"] not in kept_acts]
    notes = list(result.get("notes", [])) + notes_extra
    if doubtful and not kept:           # it would have removed everything: do not trust that
        kept = [{key: value for key, value in hit.items() if key != "why"} for hit in doubtful]
        notes.append("Jallad doubts the laws found fit this question. Check them carefully.")
    else:
        aside += doubtful
    if when and case_file.get("criminal") and before_new_codes:
        kept = [{**h, "newer_than_event": any(n in h.get("act", "").casefold() for n in NEW_CODES)} for h in kept]
    status = result["status"] if kept or not aside else "none_applies"
    return {**result, "hits": kept, "set_aside": aside, "status": status, "notes": notes}

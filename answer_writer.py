"""Answer Writer: turns the checked points into one fixed, plain answer.

Always the same shape:  Short answer  ->  Details  ->  Important  ->  citations (kept apart).
The wording never says where the information came from, and shows no page numbers; sources live
only in the citations list, which the person opens if they want to.

Each point is rewritten on its own. A sentence is kept only if code finds no new number, section or
Act in it, no talk about sources, AND it passes the same strict support check as a citation. A failed
rewrite is tried again with the reason. If all tries fail, the checked statement itself is used,
tidied of legal numbering, so that nothing important is lost or invented.
"""
import re

from analysis import OLD_CODES, SUPPORT_SCHEMA, SUPPORT_SYSTEM, numbers_in, plain, view
from jallad_brain import ask_model
from step3_judgment_search import adds_law

VERSION = 2                  # saved answers written in an older shape are not reused
TRIES = 4
MAX_POINTS = 6

POINT_SCHEMA = {"type": "object", "properties": {
    "title": {"type": "string", "maxLength": 50}, "text": {"type": "string", "maxLength": 420}},
    "required": ["title", "text"]}
POINT_SYSTEM = """You explain one point of Indian law to an ordinary person.
Rewrite the FACT in 1 to 3 short, plain English sentences.
Keep every condition, exception, number and time limit, and keep "may" as may and "shall" as must.
Say who the rule applies to, using only the words of the fact: if it says "any person", write "any person".
"may extend to three years" means "up to three years". Do not say anyone "must" do something the fact does not require.
"shall also be liable to fine" means the court MAY also order a fine: never write "must pay a fine".
"shall be punished with death or imprisonment for life" means the court chooses ONE of these: keep "or".
Keep limiting words such as "under this law" exactly: never widen "an offence under this law" to "a crime".
Add nothing. Never mention an Act, a section number, a case, a judgment, a court's earlier ruling, or "the source".
title: 2 to 5 words naming the topic."""

SHORT_SCHEMA = {"type": "object", "properties": {"text": {"type": "string", "maxLength": 380}}, "required": ["text"]}
SHORT_SYSTEM = """Answer the QUESTION directly in 1 or 2 short, plain English sentences, using only the POINTS.
If the POINTS say WHEN or ON WHAT CONDITION something happens, the short answer must keep that condition
(for example "only in the rarest of rare cases"), not just the general rule. Keep "may" as may.
Add nothing. Never mention an Act, a section number, a case, a judgment or "the source"."""

# wording that would tell the reader where the information came from
SOURCE_TALK = re.compile(
    r"\b(sources?|paragraph|judg(e)?ment|ruling|sanhita|adhiniyam|bnss?|bsa|ipc|cr\.?p\.?c|scc|insc|according to|"
    r"as (stated|held|per)|the (court|bench) (held|observed|noted|stated|said)|the (text|passage|provision) (says|states))\b"
    r"|\bsub-section\b|\bsection \d|\bact,? (19|20)\d\d| v(s)?\. |\bsupra\b|\bread(s)? thus\b|\bdirections issued\b",
    re.IGNORECASE)

NOTHING = "I don't have reliable information to answer this question."
DISCLAIMER = "This is general information, not legal advice."


def facts_of(checked):
    """The only material the writer may use. Law comes first; judgments add to it, never repeat old codes."""
    law, other = [], []
    for point in checked["points"]:
        fact = {"summary": point["summary"], "quote": point["quote"], "source": point["source"],
                "heading": point["heading"], "type": point["type"], "notes": point["notes"]}
        (law if point["type"] == "law" else other).append(fact)
    passed_sources = {point["source"] for point in checked["points"]}
    for figure in checked["figures"]:                       # the time limit or punishment the draft missed
        found = next((f for f in figure["found"] if f["source"] in passed_sources), None)
        if found is None:               # only from a section that itself passed every check, never on its own
            continue
        law.insert(0, {"summary": None, "quote": found["text"], "source": found["source"], "heading": "",
                       "type": "law", "notes": []})
    if law:
        other = [f for f in other if not OLD_CODES.search(f"{f['summary']} {f['quote']}")][:2]
    return (law + other)[:MAX_POINTS]


def sections_named(text):
    return set(re.findall(r"\bsection\s+(\d+[A-Z]?)", text, re.IGNORECASE))


def broken(text, used):
    """Why a rewritten sentence cannot be trusted, or "" if code and model both accept it."""
    if not used:
        return "it names no fact"
    material = " ".join(f"{f.get('text') or f.get('summary') or ''} {f['quote']} {f['source']}" for f in used)
    without_years = re.sub(r"\b(Act|Sanhita|Adhiniyam|Code),? *(1[789]|20)\d\d", r"\1", text)
    if numbers_in(without_years) - numbers_in(material):
        return "it contains a number that is not in the fact"
    if sections_named(text) - sections_named(material):
        return "it names a section that is not in the fact"
    if adds_law(material, re.sub(r"\bsection\b|\d+", "", text, flags=re.IGNORECASE)):
        return "it names a law that is not in the fact"
    if re.search(r"under this law", material, re.IGNORECASE) and re.search(r"offen[cs]e|crime", text, re.IGNORECASE) \
            and not LIMIT_KEPT.search(text):
        return "it drops which offences are meant (keep the words 'under this law')"
    if ELSEWHERE.search(material):
        if re.search(r"\bthis (law|act)\b", text, re.IGNORECASE):
            return "it says 'this law', but the provisions meant are listed elsewhere"
        if re.search(r"offen[cs]e|crime", text, re.IGNORECASE) and not LIMIT_KEPT.search(text):
            return "it drops which offences are meant (keep the words about the listed provisions)"
    if plain(text) in plain(material):
        return ""
    verdict = ask_model(SUPPORT_SYSTEM, f"SOURCE:\n{material}\n\nSTATEMENT: {text}", SUPPORT_SCHEMA, agent="CITATION")
    if verdict is None:
        return "it could not be checked"
    return "" if verdict["supported"] else "it does not match the fact: " + verdict["reason"]


SECTIONS = (r"(?:sub-section\s*\(\w+\)\s*of\s+)?sections?\s+\d+[A-Z]?(?:\s*\(\w+\))?"
            r"(?:\s*(?:,|or|and)\s*(?:sub-section\s*\(\w+\)\s*of\s+)?(?:sections?\s+)?\d+[A-Z]?(?:\s*\(\w+\))?)*")


NAMED_LAW = (r"of the (?:Bharatiya (?:Nyaya|Nagarik Suraksha) Sanhita|Bharatiya Sakshya Adhiniyam|"
             r"(?:[A-Z][A-Za-z]+ )+Act|NI Act)(?:,\s*\d{4})?")
# sections of a law that is mentioned BY NAME: that may be a different law, so never call it "this law"
OF_NAMED_LAW = r"(?i:\b(?:(under|in) )?(" + SECTIONS + r"))\s*" + NAMED_LAW
ELSEWHERE = re.compile(r"certain listed legal provisions|a particular legal provision", re.IGNORECASE)


def named_elsewhere(match):
    several = len(re.findall(r"(?<![\w(])\d+[A-Z]?", match[2])) > 1
    words = "certain listed legal provisions" if several else "a particular legal provision"
    return f"{match[1]} {words}" if match[1] else words


def plain_references(text):
    """"under sub-section (1) of section 19" says nothing to an ordinary reader. Say it in words,
    keeping the limit it places: only offences under this law, not any offence."""
    text = re.sub(OF_NAMED_LAW, named_elsewhere, text)
    text = re.sub(r"\s*" + NAMED_LAW, "", text)
    text = re.sub(r"^\s*Explanation\.?\s*[—-]\s*", "", text)
    text = re.sub(r"[Ff]or the purposes of this section,\s*", "", text)
    text = re.sub(r"(?i)\b(?:under|in) " + SECTIONS, "under this law", text)
    text = re.sub(r"(?i)\b" + SECTIONS, "the relevant provisions of this law", text)
    text = re.sub(r"(?i)\b(?:under|in) sub-section\s*\(\w+\)", "under this rule", text)
    return re.sub(r"(?i)\bsub-section\s*\(\w+\)|\bthis (sub-)?section\b", "this rule", text)


LIMIT_KEPT = re.compile(r"this law|this rule|such|that offence|these offences|certain|particular|listed|specified",
                        re.IGNORECASE)


def tidy(text):
    """A legal statement made readable without changing what it says."""
    text = re.sub(r"\[fn\d+\]|[\[\]]|\*{2,}", "", text)
    text = re.sub(r"(?<=[a-z,;]) [A-H] (?=[a-z(])", " ", text)               # scanned page margin letters ("the B Court")
    text = re.sub(r"(?<=[a-z])- (?=[a-z])", "", text)                         # "circum- stances"
    text = re.sub(r"^\s*\d+[A-Z]?\.\s[^—]{0,160}—\s*", "", text)           # "21. Punishment for ....—"
    text = re.sub(r"^\s*(\(\w{1,4}\)\s*)+", "", text)                        # "(2)" "(c)"
    text = re.sub(r"^Provided (further |also )?that\s+", "However, ", text)
    text = " ".join(text.split()).strip(" ;:,—-")
    text = plain_references(text)
    return (text[:1].upper() + text[1:] + ("" if text.endswith((".", "?", '"', "”")) else ".")) if text else ""


def topic(heading):
    words = re.sub(r",? etc\.?|[.\[\]]", "", heading or "").split()
    return " ".join(words) if 0 < len(words) <= 7 else ""


def one_point(fact):
    """(title, text, was it left as the checked statement?)"""
    base = plain_references(tidy(fact["summary"] or fact["quote"]))
    checked_against = {**fact, "text": base}
    feedback = ""
    for attempt in range(TRIES):
        reply = ask_model(POINT_SYSTEM, f"FACT: {base}{feedback}", POINT_SCHEMA,
                          temperature=0 if attempt == 0 else 0.5, agent="WRITER")   # vary the wording on a retry
        if reply is None:
            break
        text = " ".join(reply["text"].split()).strip(" {}\"").strip()          # no stray braces or line breaks
        title = " ".join(reply["title"].split()).strip(" {}[]\"'.:")
        why = "it mentions where the information came from" if SOURCE_TALK.search(text) else \
              ("it is empty" if not text else broken(text, [checked_against]))
        if not why:
            if SOURCE_TALK.search(title) or numbers_in(title) or adds_law(base, title):
                title = topic(fact["heading"])
            return title, text, False
        feedback = f"\n\nYour last rewrite was rejected because {why}. Stay closer to the fact."
    if fact["summary"] and not SOURCE_TALK.search(fact["summary"]):          # already passed the citation check
        return topic(fact["heading"]), tidy(fact["summary"]), False
    return topic(fact["heading"]), tidy(fact["quote"]), True


def short_answer(question, points, facts):
    listing = "\n".join(f"- {p['text']}" for p in points)
    material = [{**f, "text": p["text"]} for p, f in zip(points, facts)]
    for attempt in range(3):
        reply = ask_model(SHORT_SYSTEM, f"QUESTION: {question}\n\nPOINTS:\n{listing}", SHORT_SCHEMA,
                          temperature=0 if attempt == 0 else 0.5, agent="WRITER")
        text = " ".join((reply or {}).get("text", "").split())
        if text and whole_sentence(text) and not SOURCE_TALK.search(text) and not broken(text, material):
            return text, False
    if whole_sentence(points[0]["text"]):
        return points[0]["text"], True
    return PLEASE_READ, False                               # never a sentence cut off in the middle


PLEASE_READ = "The main rules that apply are set out below."


def whole_sentence(text):
    """Starts like a sentence (not "cannot afford ..." or "D) has since ...") and ends like one."""
    text = text.strip(" \"'“”")
    return bool(re.match(r"[A-Z0-9]", text)) and not re.match(r"\(?[A-Za-z0-9]{1,4}\)\s", text) \
        and text.endswith((".", "!", "?"))


def cautions(state, checked, used):
    """Built by code, in the reader's words, without naming any source."""
    warnings = " ".join(state.get("warnings") or [])
    out = []
    if "BEFORE 1 JULY 2024" in warnings:
        out.append("This happened before 1 July 2024, so the older criminal laws may apply instead.")
    if any("began after the date" in note for f in used for note in f["notes"]):
        out.append("A newer law is described here and may not apply to something that happened earlier.")
    if "NOT IN THE LAW LIBRARY" in warnings:
        out.append("I do not have information on one of the laws you mentioned.")
    if "Only weak matches" in warnings or "Jallad doubts" in warnings:
        out.append("I may not have matched your situation exactly, so check this carefully.")
    if checked["conditions"]:
        out.append("There are conditions and exceptions. A lawyer can tell you whether any applies to you.")
    if checked["may_not_answer"]:
        out.append("This may not answer every part of your question.")
    out.append("The law may have changed since, so confirm it before you act.")
    return out + [DISCLAIMER]


def citation_name(source):
    """A readable name for the citations list: no page, paragraph or file names."""
    name = re.sub(r",\s*(paragraph \d+|unnumbered text)\s*$", "", source)
    law = re.match(r"^(?:The )?(.*?),?\s*((?:19|20|18)\d\d), section (\w+)$", name)
    if law:
        return f"{law[1]}, {law[2]} — Section {law[3]}"
    return re.sub(r"^\S+\.pdf\s*\((.*?)\)$", r"Supreme Court of India, \1", name)


def citations_for(facts):
    found = []
    for fact in facts:
        name = citation_name(fact["source"])
        entry = next((c for c in found if c["name"] == name), None)
        if entry is None:
            entry = {"name": name, "quotes": []}
            found.append(entry)
        quote = " ".join(re.sub(r"\[fn\d+\]", "", fact["quote"]).split())
        if quote not in entry["quotes"]:
            entry["quotes"].append(quote)
    return found


def says_the_same(one, other):
    """Two sentences made mostly of the same words (usually two sources saying one thing)."""
    first, second = ({w[:5] for w in re.findall(r"[a-z]{4,}", s.lower())} for s in (one, other))
    return bool(first and second) and len(first & second) / min(len(first), len(second)) >= 0.7


def rewrite(state):
    checked = view(state)
    facts = facts_of(checked)
    if not facts:
        return {"version": VERSION, "short": NOTHING, "points": [], "important": ["Please speak to a lawyer.", DISCLAIMER],
                "citations": [], "unsimplified": 0}

    case = state["case_file"]
    question = case.get("understood") or case["question"]
    points, used, unsimplified = [], [], 0
    for fact in facts:
        title, text, left = one_point(fact)
        if text and not any(says_the_same(text, p["text"]) for p in points):
            if title.casefold() in {p["title"].casefold() for p in points}:      # no repeated headings
                title = ""
            points.append({"title": title, "text": text})
            used.append(fact)
            unsimplified += left
    # an exception clause ("However, if ...") is never summed up: its limits are easily lost
    main = [(p, f) for p, f in zip(points, used)
            if not re.match(r"\s*(\(\w+\)\s*)?(Provided|However)\b", f["quote"])] or list(zip(points, used))
    short, borrowed = short_answer(question, [p for p, _ in main], [f for _, f in main])
    if borrowed and len(points) > 1:                      # do not print the same sentence twice
        points = points[1:]
    return {"version": VERSION, "short": short, "points": points, "important": cautions(state, checked, used),
            "citations": citations_for(used), "unsimplified": unsimplified}


def as_text(written):
    """The same answer for the terminal (citations stay on the web page and the lawyer's desk)."""
    lines = ["SHORT ANSWER", written["short"]]
    if written["points"]:
        lines += ["", "DETAILS"]
        for number, point in enumerate(written["points"], 1):
            lines.append(f"{number}. {point['title'] + ': ' if point['title'] else ''}{point['text']}")
    lines += ["", "IMPORTANT", *[f"- {note}" for note in written["important"]]]
    return "\n".join(lines)

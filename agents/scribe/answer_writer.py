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

from analysis import OLD_CODES, REASON, answers_question, numbers_in, plain, view
from jallad_brain import ask_model
from step3_judgment_search import adds_law

# The rewrite of an already-checked fact must keep ALL of it, so this stays stricter than the Citation Checker's
# prompt (which lets a point leave out other parts of a long source): with that looser wording, rewrites that
# widened who a rule covers ("staff" for "the person in charge") were accepted in test_answer_writer.py.
SUPPORT_SYSTEM = """You check legal citations strictly. Decide whether the SOURCE supports the STATEMENT.
supported is false if the statement adds anything, changes who may do what, drops an important condition,
turns "may" into "must", or is about a different situation from the source.
reason: at most 20 words."""

SUPPORT_SCHEMA = {"type": "object", "properties": {"reason": REASON, "supported": {"type": "boolean"}},
                  "required": ["reason", "supported"]}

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
Write so a person can act on it: who, what is forbidden or allowed, the punishment or result, the conditions.
Never write vague phrases such as "a particular legal provision", "the relevant provisions" or "certain listed
legal provisions": if the fact points to another rule, write "another provision of the law".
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

# the small model sometimes slips into another script mid-sentence ("the police can arrest a嫌疑人")
NOT_ENGLISH = re.compile(r"[^\x00-ɏ‐-›₹]")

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
    text = re.sub(r"(?i)\b(?:the )?provisions? of " + SECTIONS, "the relevant provisions of this law", text)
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
              "it is not all in English" if NOT_ENGLISH.search(text) else \
              ("it is empty" if not text else broken(text, [checked_against]))
        if not why:
            if SOURCE_TALK.search(title) or numbers_in(title) or adds_law(base, title) or NOT_ENGLISH.search(title) \
                    or re.search(r"[{}\[\]]", title) or len(title.split()) > 7:
                title = topic(fact["heading"])
            return title, text, False
        feedback = f"\n\nYour last rewrite was rejected because {why}. Stay closer to the fact."
    for text, left in ((fact["summary"], False), (fact["quote"], True)):    # both already passed the citation check
        clean = without_source_talk(text or "")
        if clean:
            return topic(fact["heading"]), clean, left
    return topic(fact["heading"]), "", True          # it cannot be said without naming a source: left out


# citing language: narrower than SOURCE_TALK, which also refuses plain words such as "judgment" that a checked
# statement may use as its subject ("from the date the Apex Court judgment is pronounced")
CITING = re.compile(
    r"\b(the sources?|paragraph|para|sanhita|adhiniyam|bnss?|bsa|ipc|cr\.?p\.?c|scc|insc|"
    r"(according to|as per|as stated in|as held in) (the )?(section|act|code|sanhita|court|judgment|source|passage|"
    r"provision|ruling|bench|[LC]\d)|as held|the (court|bench) (held|observed|noted|stated|said)|"
    r"the (text|passage|provision) (says|states))\b"
    r"|\bsub-section\b|\bsection \d|\bact,? (19|20)\d\d| v(s)?\. |\bsupra\b|\bread(s)? thus\b|\bdirections issued\b",
    re.IGNORECASE)


def without_source_talk(text):
    """The text tidied, with bracketed asides that name a source ("(now Section 35 of the BNSS)") dropped;
    "" if it still cites where it came from ("Arnesh Kumar (supra) read thus")."""
    text = re.sub(r"\s*\([^()]*\)", lambda m: "" if CITING.search(m[0]) else m[0], text)
    text = tidy(text)
    return "" if CITING.search(text) or NOT_ENGLISH.search(text) else text


def short_answer(question, points, facts, plain_points):
    """(text, borrowed a point?, how it was made). `plain_points`: which points were put in plain words."""
    listing = "\n".join(f"- {p['text']}" for p in points)
    material = [{**f, "text": p["text"]} for p, f in zip(points, facts)]
    for attempt in range(3):
        reply = ask_model(SHORT_SYSTEM, f"QUESTION: {question}\n\nPOINTS:\n{listing}", SHORT_SCHEMA,
                          temperature=0 if attempt == 0 else 0.5, agent="WRITER")
        text = " ".join((reply or {}).get("text", "").split())
        if text and whole_sentence(text) and not SOURCE_TALK.search(text) and not NOT_ENGLISH.search(text) \
                and not copies_legal_text(text, points, facts) \
                and not broken(text, material):
            return text, False, "model"
    if plain_points[0] and whole_sentence(points[0]["text"]):     # never the law's raw words as the short answer
        return points[0]["text"], True, "first point"
    return PLEASE_READ, False, "none"                       # never a sentence cut off in the middle


def copies_legal_text(text, points, facts):
    """The short answer repeats a passage's raw words that no plain point says ("Whoever, except in the cases
    provided for ..."): accepted by the word-for-word check, but not an answer an ordinary person can read."""
    said = plain(" ".join(p["text"] for p in points))
    runs = [" ".join(w) for w in zip(*(plain(text).split()[i:] for i in range(12)))]
    return any(run in plain(f["quote"]) and run not in said for run in runs for f in facts)


PLEASE_READ = "The main rules that apply are set out below."
ASKS_SECTION = re.compile(r"\b(which|what|kaun ?sa|kon ?sa|konsa) (new )?section\b|\bsection (number|no\.?)\b"
                          r"|\b(corresponding|equivalent|new) section\b|\bsection\b.{0,40}\b(now|ab)\b"
                          r"|\bsection\b.{0,60}\breplace[ds]?\b|\breplaced\b.{0,40}\bsection\b", re.IGNORECASE)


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
    if any("replaced on 1 July 2024" in note for f in used for note in f["notes"]):
        out.insert(0, "Part of this answer describes the old criminal law, replaced on 1 July 2024. It applies only "
                      "to events before that date.")
    if "HINDU FAMILY LAW" in warnings:
        out.append("This uses Hindu family law, which applies to Hindus, Sikhs, Jains and Buddhists. "
                   "People of other religions have their own family laws.")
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


def case_question(case):
    """What the person asked: their own words (or the full English reading), not the search text with terms."""
    return case.get("understood") or " ".join(case.get("facts") or []) or case.get("question", "")


NOT_CHECKED = "I could not check the sources just now, so I cannot give an answer yet. Please try again in a few minutes."


def checking_was_down(state):
    return ((state.get("draft") or {}).get("status") == "model_unavailable"
            or bool((state.get("verification") or {}).get("unavailable")))


def refusal(why):
    """Nothing reliable to say. `why` is kept for the lawyer's desk; the person sees the plain refusal."""
    return {"version": VERSION, "short": NOTHING, "points": [], "important": ["Please speak to a lawyer.", DISCLAIMER],
            "citations": [], "unsimplified": 0, "short_from": "none", "withheld": why}


def rewrite(state):
    case = state["case_file"]
    if case.get("foreign"):                                 # code decides: the library holds Indian law only
        return {**refusal(f"the question is about the law of {case['foreign']}"),
                "short": f"I can only answer questions about Indian law, and this asks about the law of {case['foreign']}."}
    checked = view(state)
    facts = facts_of(checked)
    if not facts:
        if checking_was_down(state):        # an infrastructure status, not "the law has no answer"
            return {**refusal("the checking model was not available"), "short": NOT_CHECKED}
        return refusal("no checked point")

    question = case.get("understood") or case["question"]
    points, used, lefts = [], [], []
    for fact in facts:
        title, text, left = one_point(fact)
        if text and not any(says_the_same(text, p["text"]) for p in points):
            if title.casefold() in {p["title"].casefold() for p in points}:      # no repeated headings
                title = ""
            points.append({"title": title, "text": text, "source": citation_name(fact["source"]),
                           "quote": " ".join(re.sub(r"\[fn\d+\]", "", fact["quote"]).split())})
            used.append(fact)
            lefts.append(left)
    if not points:                                        # every checked point needed a source's name to be said
        return refusal("every checked point needed a source's name to be said")
    # deterministic output checks: a point that fails is dropped (all points are verified evidence, so dropping
    # one never adds anything unchecked); if none is left, the safe refusal
    keep = [i for i, p in enumerate(points) if not output_problems(p["text"])]
    dropped = [output_problems(points[i]["text"]) for i in range(len(points)) if i not in keep]
    points, used, lefts = [points[i] for i in keep], [used[i] for i in keep], [lefts[i] for i in keep]
    if not points:
        return refusal("every point failed the output checks: " + "; ".join(sorted({d[0] for d in dropped})))
    # an exception clause ("However, if ...") is never summed up: its limits are easily lost
    main = [(p, f, left) for p, f, left in zip(points, used, lefts)
            if not re.match(r"\s*(\(\w+\)\s*)?(Provided|However)\b", f["quote"])] or list(zip(points, used, lefts))
    short, borrowed, made = short_answer(question, [p for p, _, _ in main], [f for _, f, _ in main],
                                         [not left for _, _, left in main])
    # the Act and section (or judgment) are named beside the words they support, not only in the folded list
    short_source = citation_name(main[0][1]["source"]) if borrowed else ""
    short_quote = main[0][0].get("quote", "") if borrowed else ""
    if borrowed and len(points) > 1:                      # do not print the same sentence twice
        points = [p for p in points if p is not main[0][0]]
    if short not in (PLEASE_READ, NOTHING) and output_problems(short):
        short, made = PLEASE_READ, "none"
    # the final gate: true, checked points that do not answer what was asked are not an answer (2026-12-01:
    # "What if I kill someone and hide?" got a correct point on ordering de novo investigations)
    # "Which section of the BNS is IPC 420 now?": the answer IS the section, so name it (code, from the checked source)
    named = [p["source"] for p in points if " — Section " in p.get("source", "")]
    if named and ASKS_SECTION.search(case_question(case) + " " + case.get("question", "")):
        lead = f"The section is {named[0]}."
        short = lead if short in (PLEASE_READ, NOTHING) else f"{lead} {short}"
    whole = " ".join([short] + [p["text"] for p in points])
    off_question = answers_question(case_question(case), whole) is False
    # 2026-12-02: with two or more checked points the gate threw away correct answers (benchmark A03 s.66A struck
    # down, A33 maintenance, A39 power-of-attorney sale: right law found and checked, then refused). A single point
    # that does not answer is still refused (the "kill someone and hide" case had one off-topic point).
    if off_question and len(points) < 2:
        return refusal("the checked points do not answer the question asked")
    coverage = parts_covered(case, whole)
    notes = cautions(state, checked, used)
    if off_question:
        notes.insert(0, "This may not answer exactly what you asked, so read it carefully.")
    for part in [c["part"] for c in coverage if not c["covered"]]:      # never skip a part silently
        notes.insert(0, f'This does not answer: "{part}"')
    citations = citations_for(used)
    if not citations:                                      # an answer with points must say where they come from
        return refusal("the answer had no citations")
    return {"version": VERSION, "short": short, "points": points, "important": notes,
            "citations": citations, "unsimplified": sum(lefts), "short_from": made, "short_source": short_source, "short_quote": short_quote,
            "dropped_points": len(dropped), "coverage": coverage}


def parts_covered(case, answer):
    """For a question Nexus split into parts: does the finished answer deal with each one? A part that is not
    covered is named in the notes. (No reply from the model counts as not covered: never a silent skip.)"""
    parts = case.get("parts") or []
    if len(parts) < 2:
        return []
    return [{"part": part, "covered": answers_question(part, answer) is True} for part in parts]


RAW_LABEL = re.compile(r"\[[LC]\d{1,2}\]|\b[LC]\d{1,2}\b")
# a sentence cut off by the source's line break ("... knows or believes to be false shall."); "is" / "be" are
# left out: "how serious the crime is." is a whole sentence
DANGLING_END = re.compile(r"\b(shall|may|must|the|a|an|of|to|and|or|with|by|for|which|that)\s*[.?!]\s*$", re.IGNORECASE)


def output_problems(text):
    """Deterministic checks on a sentence the person will read: [] if it is fine."""
    t = " ".join((text or "").split())
    problems = []
    if not t:
        return ["empty"]
    if not whole_sentence(t):
        problems.append("not a whole sentence")
    if DANGLING_END.search(t):
        problems.append("ends in the middle of a sentence")
    if RAW_LABEL.search(t):
        problems.append("raw source label")
    if CITING.search(t):
        problems.append("names its source")
    if NOT_ENGLISH.search(t):
        problems.append("not all in English")
    if re.search(r"[{}\[\]]|\"\s*:\s*\"", t):
        problems.append("broken JSON or brackets")
    return problems


def as_text(written):
    """The same answer for the terminal (citations stay on the web page and the lawyer's desk)."""
    lines = ["SHORT ANSWER", written["short"]]
    if written["points"]:
        lines += ["", "DETAILS"]
        for number, point in enumerate(written["points"], 1):
            lines.append(f"{number}. {point['title'] + ': ' if point['title'] else ''}{point['text']}")
    lines += ["", "IMPORTANT", *[f"- {note}" for note in written["important"]]]
    return "\n".join(lines)

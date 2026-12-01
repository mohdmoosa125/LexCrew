"""Legal Analysis writes the points. Citation Checker tries to break them.

Analysis (local model): every point must name a source and copy words from it.
Checker (code first, then model): the source exists, the words are really there, the numbers are in
the source, the words are not a party's argument, and the source supports the point.
A point that fails is removed. Nothing here shows that a law or judgment is still good today.
"""
import difflib
import re

from jallad_brain import ask_model
from step3_judgment_search import ARGUMENT

LAW_SOURCES, CASE_SOURCES = 4, 4
STRONG_LAW = 0.30           # a section scoring below this (and not named by the person) is only a weak match
LAW_CHARS, CASE_CHARS = 6000, 1600        # whole sections; the prompt still fits the 12k context
MIN_QUOTE = 25
MAX_CLAIMS = 5


# ------------------------------------------------------------------ the sources

def evidence_of(state):
    """The only text Analysis may use, each with a short label."""
    found = {}
    for number, h in enumerate(state["legal_result"]["hits"][:LAW_SOURCES], 1):
        found[f"L{number}"] = {
            "kind": "law", "name": f"{h['act']}, section {h['section']}" if h.get("section") else h["act"],
            "heading": h.get("heading") or "", "page": h["page"], "text": h["text"][:LAW_CHARS],
            "newer": h.get("newer_than_event", False), "replaced": h.get("replaced", False),
            "shortened": len(h["text"]) > LAW_CHARS or h.get("cut", False),
            "strong": h.get("score", 0) >= STRONG_LAW or h.get("exact_reference", False) or h.get("named_act", False),
        }
    usable = [h for h in state["case_result"]["hits"] if not h.get("looks_like_argument")]
    for number, h in enumerate(usable[:CASE_SOURCES], 1):
        para = f"paragraph {h['paragraph']}" if h["paragraph"] is not None else "unnumbered text"
        found[f"C{number}"] = {
            "kind": "case", "name": f"{h['title'] or h['source_file']} ({h['citation'] or 'no neutral citation'}), {para}",
            "heading": "", "page": h["page_start"], "text": h["text"][:CASE_CHARS], "segments": h.get("segments", []),
            "coarse": not h["paragraph_reliable"], "cited_by": h.get("cited_by", 0),
        }
    return found


# ------------------------------------------------------------------ Legal Analysis

ANALYSIS_SCHEMA = {"type": "object", "properties": {
    "claims": {"type": "array", "maxItems": MAX_CLAIMS, "items": {"type": "object", "properties": {
        "source": {"type": "string"}, "quote": {"type": "string"}, "point": {"type": "string"}},
        "required": ["source", "quote", "point"]}},
    "not_answered": {"type": "string", "maxLength": 300}}, "required": ["claims", "not_answered"]}

ANALYSIS_SYSTEM = """You are the Legal Analysis agent of an Indian legal help desk.
Answer the QUESTION using only the SOURCES. Do not use anything you remember.
Give up to 5 claims, the most useful first. For each claim:
 source: the label of ONE source, such as L1 or C2.
 quote:  one unbroken stretch of at least 8 words copied EXACTLY from that source. Do not change or skip words.
 point:  one or two plain English sentences saying only what the quote and its source say, keeping every
         condition, exception and time limit.
Rules:
- Use a source only if it is about the person's situation. A rule for people NOT yet arrested does not help
  someone already arrested.
- L sources are sections of Acts. C sources are paragraphs of Supreme Court judgments. Use the source that
  DIRECTLY answers the question. When the question is about how or when courts decide something (a sentence,
  bail, relief, whether something is a crime or a right), the judgments usually answer it.
- Never use a source about a different law or situation just because it shares words with the question:
  for example, a rule about extradited fugitives does not answer a question about sentencing for murder.
- A source marked WEAK MATCH probably does not fit; use it only if it plainly answers the question.
- A source marked LEADING CASE is a judgment that the other judgments follow; prefer its words.
- not_answered: say what part of the question the sources do not answer. Write "" if they answer it fully."""


def analyse(state):
    case, evidence = state["case_file"], evidence_of(state)
    blocks = []
    for label, e in evidence.items():
        note = " [this law began AFTER the event date]" if e.get("newer") else ""
        if e.get("replaced"):
            note += " [REPEALED: replaced on 1 July 2024 by the new criminal codes; say so if you use it]"
        if e["kind"] == "law" and not e.get("strong"):
            note += " [WEAK MATCH: may not be about this question]"
        if e.get("cited_by"):
            note += f" [LEADING CASE: followed by {e['cited_by']} of the other judgments found]"
        blocks.append(f"[{label}] {e['name']}. {e['heading']}{note}\n{e['text']}")
    facts = f"Place: {case.get('place') or 'not stated'}. When: {case.get('date_words') or 'not stated'}."
    prompt = f"QUESTION: {case.get('understood') or case['question']}\n{facts}\n\nSOURCES:\n\n" + "\n\n".join(blocks)
    if state.get("feedback"):
        prompt += "\n\nYour last attempt was rejected. Do not repeat these mistakes:\n" + "\n".join(state["feedback"])
    reply = ask_model(ANALYSIS_SYSTEM, prompt, ANALYSIS_SCHEMA, agent="ANALYSIS")
    if reply is None:                   # an infrastructure status, never a legal finding
        return {"claims": [], "not_answered": "The language model is not running.", "evidence": evidence,
                "status": "model_unavailable"}
    # every claim gets a stable id: Counterpoint and CiteProof match on it, never on the (edited) wording
    claims = [{**c, "id": f"P{n}"} for n, c in enumerate(reply["claims"][:MAX_CLAIMS], 1)]
    return {"claims": claims, "not_answered": reply["not_answered"].strip(), "evidence": evidence, "status": "ok"}


# ------------------------------------------------------------------ Citation Checker

def plain(text):
    text = re.sub(r"\[fn\d+\]|[\[\]*]", "", text or "")
    text = text.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "—": "-", "–": "-"}))
    return " ".join(text.split()).casefold()


WORD_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
                "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
                "eighteen": 18, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90,
                "hundred": 100, "thousand": 1000, "lakh": 100000, "twice": 2}


def numbers_in(text):
    low = plain(text)
    low = re.sub(r"\b(twenty|thirty|forty|fifty)[- ](four|five|one)\b",
                 lambda m: str(WORD_NUMBERS[m[1]] + {"one": 1, "four": 4, "five": 5}[m[2]]), low)
    found = {int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", low)}
    return found | {value for word, value in WORD_NUMBERS.items() if re.search(rf"\b{word}\b", low)}


# A model failure is an INFRASTRUCTURE status, kept apart from legal rejections (check() files it under
# "unavailable"); it must never read as "the source does not support this".
UNAVAILABLE = "it could not be checked: the language model is not running"

# every free-text reason has a length cap: on long sections with (i), (ii) lists the model can otherwise keep
# writing inside the string until Ollama aborts ("token repeat limit reached") and the check is lost
REASON = {"type": "string", "maxLength": 200}

SUPPORT_SCHEMA = {"type": "object", "properties": {"reason": REASON, "supported": {"type": "boolean"}},
                  "required": ["reason", "supported"]}

SUPPORT_SYSTEM = """You check legal citations strictly. Decide whether the SOURCE supports the STATEMENT.
supported is false if the statement adds anything the source does not say, gets a number, time limit or person
wrong, changes who may do what, turns "may" into "must", says the opposite, or is about a different situation from
the source. It is also false if it states a rule as applying always when the source makes that rule depend on a
condition or exception.
The statement does NOT have to repeat everything in the source: leaving out other parts, other rules, reasons or
details is fine, as long as everything the statement does say is true to the source.
reason: at most 20 words."""


HOLDING_SCHEMA = {"type": "object", "properties": {
    "kind": {"type": "string", "enum": ["rule", "description", "argument", "this_case_only", "changed"]},
    "answers": {"type": "boolean"}, "reason": REASON}, "required": ["kind", "answers", "reason"]}
HOLDING_SYSTEM = """You check one point taken from an Indian court judgment before it is shown to a person.
Read the PASSAGE and decide what the QUOTED WORDS are:
 rule = the court ITSELF states the law or principle that it applies or lays down;
 description = the court describes facts, history, foreign or older law, a religious practice, or what another
               court, authority or report said;
 argument = what a party or counsel argued;
 this_case_only = an order or finding about these particular parties (for example "the appeal is allowed",
               "the High Court erred", "the accused is acquitted");
 changed = the passage says this rule was struck down, repealed, overruled, replaced or is no longer law.
answers: true only if the POINT directly answers the QUESTION as it stands today.
reason: at most 15 words."""

# A separate, SHORT look at relevance for judgment points: question and point only, no passage. With the long
# passage in front of it the model read the question from the passage ("can a court order a fresh
# investigation?") and passed Kusumavati's de novo point for "what if I kill someone and hide?" (test_relevance.py)
ANSWERS_SCHEMA = {"type": "object", "properties": {
    "question_asks": {"type": "string", "maxLength": 150}, "point_tells": {"type": "string", "maxLength": 150},
    "answers": {"type": "string", "enum": ["yes", "partly", "no"]}}, "required": ["question_asks", "point_tells", "answers"]}
ANSWERS_SYSTEM = """A person asked a legal QUESTION. Decide whether the POINT answers it.
question_asks: in a few words, what the person wants to know.
point_tells: in a few words, what the POINT tells them.
answers: yes = it answers the question; partly = it answers one part of it or gives a rule the person needs for it;
no = it is about a different matter. A true statement of law about a different matter is "no" (for example: how
courts order investigations does not answer "what happens if I commit a crime")."""


def answers_question(question, point):
    """True / False, or None if the model cannot be asked. "partly" counts: a two-part question is often
    answered one point at a time (a yes/no field dropped 8 of 30 sound points in the 50-question set)."""
    reply = ask_model(ANSWERS_SYSTEM, f"QUESTION: {question}\n\nPOINT: {point}", ANSWERS_SCHEMA, agent="CITATION")
    return None if reply is None else reply["answers"] != "no"

FIT_SCHEMA = {"type": "object", "properties": {"applies": {"type": "boolean"}, "answers": {"type": "boolean"},
                                              "reason": REASON}, "required": ["applies", "answers", "reason"]}
FIT_SYSTEM = """You check one point taken from a section of an Indian Act before it is shown to a person.
applies: true only if this section governs the situation in the QUESTION. It is false if the section is about a
different subject (for example cosmetics instead of narcotic drugs), a different group of people (for example
only life-convicts, only the armed forces, or only one religion the person has not mentioned), or a different stage.
answers: true only if the POINT directly helps answer the QUESTION.
reason: at most 15 words."""


def fit_check(question, point, source):
    """The second, stricter look: is this really the court's own rule / does this section really apply?"""
    if not question:
        return ""
    if source["kind"] == "case":
        reply = ask_model(HOLDING_SYSTEM, f"QUESTION: {question}\n\nJUDGMENT: {source['name']}\nPASSAGE: {source['text']}"
                                          f"\n\nQUOTED WORDS: {point['quote']}\nPOINT: {point['point']}",
                          HOLDING_SCHEMA, agent="CITATION")
        if reply is None:
            return UNAVAILABLE
        if reply["kind"] != "rule":
            return {"description": "the judgment is only describing something here, not stating its own rule",
                    "argument": "the words are a party's argument, not the court's decision",
                    "this_case_only": "the words decide only that particular case",
                    "changed": "the passage says this rule was later changed or struck down"}[reply["kind"]]
        if not reply["answers"]:
            return "it does not answer the question: " + reply["reason"]
        verdict = answers_question(question, point["point"])
        if verdict is None:
            return UNAVAILABLE
        return "" if verdict else "it does not answer the question asked"
    reply = ask_model(FIT_SYSTEM, f"QUESTION: {question}\n\nSECTION: {source['name']}. {source['heading']}\n"
                                  f"TEXT: {source['text'][:2500]}\n\nPOINT: {point['point']}", FIT_SCHEMA, agent="CITATION")
    if reply is None:
        return UNAVAILABLE
    if not reply["applies"]:
        return "the section does not govern this situation: " + reply["reason"]
    return "" if reply["answers"] else "it does not answer the question: " + reply["reason"]


SOURCE_WORD = re.compile(r"[0-9a-z]+")
# "The Supreme Court in C1 holds" -> "The Supreme Court holds": the little word before a label goes with it
LABEL = re.compile(r"\s*(?:\b(?:in|under|per|from|by|see|according to)\s+)?\[?\b[LC]\d{1,2}\b\]?,?", re.IGNORECASE)


def source_span(quote, text):
    """The source's OWN words for a quote the model copied almost exactly.

    Scanned judgments carry margin letters ("the B Court"), broken hyphens and odd punctuation that the
    model tidies while copying. The quote is accepted only if at least 90% of its words appear in one
    stretch of the source in the same order; what is then shown is the source's text, never the model's.
    """
    wanted = SOURCE_WORD.findall(plain(quote))
    if len(wanted) < 8:
        return None
    folded = text.casefold()
    tokens = [(m.group(0), m.start(), m.end()) for m in SOURCE_WORD.finditer(folded)]
    words = [t[0] for t in tokens]
    best = None
    for start in {i for i, w in enumerate(words) if w in wanted[:3]}:
        window = words[start:start + len(wanted) + 12]
        blocks = difflib.SequenceMatcher(None, wanted, window, autojunk=False).get_matching_blocks()
        matched = sum(b.size for b in blocks)
        if matched >= 0.9 * len(wanted) and (best is None or matched > best[0]):
            used = [b for b in blocks if b.size]
            first, last = start + used[0].b, start + used[-1].b + used[-1].size - 1
            best = (matched, tokens[first][1], tokens[last][2])
    return " ".join(text[best[1]:best[2]].split()) if best else None


def repair(claim, evidence):
    """Use the source's real words for the quote, and drop the model's source labels ("in C1") from the point."""
    point = " ".join(re.sub(r"\(\s*\)", "", LABEL.sub(" ", claim["point"])).split()).replace(" .", ".")
    claim = {**claim, "point": point[:1].upper() + point[1:]}
    source = evidence.get(claim["source"].strip().strip("[]").upper())
    if source and plain(claim["quote"]).strip(" .\"'") not in plain(source["text"]):
        span = source_span(claim["quote"], source["text"])
        if span:
            claim["quote"] = span
    return claim


def check_claim(claim, evidence, question=""):
    """Return (verified claim, "") or (None, why it was rejected)."""
    label = claim["source"].strip().strip("[]").upper()
    source = evidence.get(label)
    if source is None:
        return None, "it names a source that was not given"
    quote = plain(claim["quote"]).strip(" .\"'")
    if len(quote) < MIN_QUOTE:
        return None, "the quote is too short to prove anything"
    if quote not in plain(source["text"]):
        return None, "the quote is not in the source word for word"
    stated = re.sub(r"\b(Act|Sanhita|Adhiniyam|Code),? *\(?(1[789]|20)\d\d\)?", r"\1", claim["point"])
    extra = numbers_in(stated) - numbers_in(f"{source['text']} {source['name']} {source['heading']}")
    if extra:
        return None, f"it states a number that is not in the source: {sorted(extra)}"
    voice = ""
    if source["kind"] == "case":
        if ARGUMENT.search(quote):
            return None, "the quote reads as a party's argument, not the court's view"
        in_court_words = any(quote in plain(s["text"]) for s in source["segments"] if s["kind"] == "court")
        if not in_court_words and any(quote in plain(s["text"]) for s in source["segments"] if s["kind"] == "headnote"):
            return None, "the quote is from the law report's summary (headnote), not the court's words"
        voice = "" if in_court_words else "This wording is a quotation inside the judgment; it may not be that court's own view."
    verdict = ask_model(SUPPORT_SYSTEM, f"SOURCE ({source['name']}. {source['heading']}):\n{source['text']}\n\n"
                                        f"STATEMENT: {claim['point']}", SUPPORT_SCHEMA, agent="CITATION")
    if verdict is None:
        return None, UNAVAILABLE
    if not verdict["supported"]:
        return None, "the source does not support it: " + verdict["reason"]
    missing = topic_not_in_source(question, claim["point"], source)
    if missing:
        return None, f"the source never mentions {missing}: the point links it to your question by itself"
    if source["kind"] == "case" and NOW.search(question) and OLD_CODES.search(source["text"]):
        return None, ("the passage is about the old IPC / CrPC / Evidence Act, replaced on 1 July 2024, "
                      "so it cannot say what the law is now")
    why = fit_check(question, claim, source)
    if why:
        return None, why
    return {**claim, "source": label, "voice": voice}, ""


# a question about whether something is STILL the law
NOW = re.compile(r"\b(still|any ?more|nowadays|today|currently|in force|abolished|repealed)\b", re.IGNORECASE)
COMMON = set("about after against allowed answer before being between can could court does family first given "
             "india indian legal person place police right rights shall should their there these under which while "
             "whether would years yesterday month months happen happened please tell".split())


def topic_not_in_source(question, point, source):
    """A word of the question that the point uses but the source never does ('sedition' added to a passage
    about laws in general). Five-letter stems, so 'dishonour' / 'dishonoured' still agree."""
    where = plain(f"{source['text']} {source['name']} {source.get('heading', '')}")
    have = {w[:5] for w in re.findall(r"[a-z]{5,}", where)}
    asked = {w[:5] for w in re.findall(r"[a-z]{5,}", plain(question)) if w not in COMMON}
    for word in re.findall(r"[a-z]{5,}", plain(point)):
        if word not in COMMON and word[:5] in asked and word[:5] not in have:
            return f'"{word}"'
    return ""


def check(state):
    draft = state["draft"]
    case = state.get("case_file") or {}
    question = case.get("understood") or case.get("question") or ""
    passed, words_only, rejected, unavailable, shown = [], [], [], [], set()
    for claim in draft["claims"]:
        drafted = claim["point"]        # kept for old drafts without ids (objections were keyed by wording)
        claim = repair(claim, draft["evidence"])
        verified, why = check_claim(claim, draft["evidence"], question)
        if verified:
            passed.append({**verified, "drafted": drafted})
            continue
        if why == UNAVAILABLE:          # not checked is not rejected: no words-only fallback, no legal verdict
            unavailable.append({**claim, "why": why})
            continue
        rejected.append({**claim, "why": why})
        label = claim["source"].strip().strip("[]").upper()
        source = draft["evidence"].get(label)
        quote = plain(claim["quote"]).strip(" .\"'")
        real = (source and source["kind"] == "law" and source.get("strong") and len(quote) >= MIN_QUOTE
                and quote in plain(source["text"]))            # a weak match's words are never shown on their own
        unfit = why.startswith(("the section does not govern", "it does not answer"))
        if real and not unfit and (label, quote) not in shown and not fit_check(
                question, {"quote": claim["quote"], "point": claim["quote"]}, source):
            shown.add((label, quote))
            words_only.append({"source": label, "quote": claim["quote"], "was": drafted, "id": claim.get("id")})
    # Opposing Counsel's objections are final. A "second look with the source" was tried on 2026-12-01: in the
    # full eval both objections it withdrew were wrong (a repealed maintenance rule; a riot-compensation section
    # for a custodial death), so it was removed.
    return {"passed": passed, "words_only": words_only, "rejected": rejected, "unavailable": unavailable}


def objection_for(item, opposing):
    """Counterpoint's objection to one checked item: by claim id when the draft has ids, else by wording."""
    by_id = opposing.get("objections_by_id") or {}
    if item.get("id") and by_id:
        return by_id.get(item["id"])
    return opposing["objections"].get(item.get("drafted") or item.get("point", item.get("was")))


# ------------------------------------------------------------------ laying out the answer (not the Explainer yet)

OLD_CODES = re.compile(r"\bcr\.? ?p\.? ?c\b|code of criminal procedure|indian penal code|\bipc\b|evidence act|"
                       r"section 154\b", re.IGNORECASE)


def rank(label):
    """Laws before judgments, then in the order the search ranked them."""
    return (label[0] != "L", int(label[1:]))


def view(state):
    """The checked answer as data. The terminal and the web page both draw from this."""
    draft, checked = state["draft"], state["verification"]
    evidence = draft["evidence"]
    opposing = state.get("opposing") or {"objections": {}, "conditions": [], "figures": []}
    items = [(c["source"], c) for c in checked["passed"]] + [(w["source"], w) for w in checked.get("words_only", [])]
    items.sort(key=lambda item: rank(item[0]))

    points, set_aside = [], []
    for label, item in items:
        source = evidence[label]
        quote = " ".join(item["quote"].split())
        why = objection_for(item, opposing)
        if why:
            words = item.get("point") or f'the law\'s words: "{quote[:160]}"'
            set_aside.append({"source": source["name"], "text": words, "why": why})
            continue
        notes = []
        if source.get("newer"):
            notes.append("This law began after the date you gave. It may not apply.")
        if source.get("replaced"):
            notes.append("This law was replaced on 1 July 2024 by the new criminal codes; it applies only to "
                         "events before that date.")
        if source.get("shortened"):
            notes.append("The section is long and only part of it was read.")
        if source["kind"] == "case" and OLD_CODES.search(source["text"]):
            notes.append("This paragraph discusses the older codes. Check what the new law says.")
        if item.get("voice"):
            notes.append(item["voice"])
        if source.get("coarse"):
            notes.append("Paragraph number may be coarse; check the page.")
        points.append({"summary": item.get("point"), "quote": quote, "source": source["name"],
                       "heading": source["heading"], "page": source["page"], "type": source["kind"], "notes": notes})

    reasons = [r["why"].split(":")[0] for r in checked["rejected"]]
    return {
        "points": points,
        "set_aside": set_aside,
        "figures": [{"asked": f["asked"], "found": [{"source": evidence[label]["name"], "page": evidence[label]["page"],
                                                     "text": text}
                                                    for label, text in f["found"]]} for f in opposing["figures"]],
        "conditions": [{"source": evidence[c["source"]]["name"], "texts": c["first"], "more": c["more"]}
                       for c in opposing["conditions"]],
        "may_not_answer": bool(draft["not_answered"]),     # the model's own wording is unchecked, so not shown
        "rejected": {reason: reasons.count(reason) for reason in reasons},
    }


def write(state):
    answer = view(state)
    lines = ["DRAFT ANSWER. Checked by Citation Checker and Opposing Counsel. Not yet in simple language.", ""]
    if not answer["points"]:
        lines.append("No point survived the checks. Read the sources listed below.")
    for number, point in enumerate(answer["points"], 1):
        if point["summary"]:
            lines.append(f"{number}. {point['summary']}")
            lines.append(f"   Source: {point['source']} (PDF page {point['page']})")
            lines.append(f'   Words in the source: "{point["quote"]}"')
        else:
            lines.append(f"{number}. THE LAW'S OWN WORDS (the plain summary failed the check, so it is not shown)")
            lines.append(f"   Source: {point['source']}. {point['heading']} (PDF page {point['page']})")
            lines.append(f'   "{point["quote"]}"')
            lines.append("   Read the whole section: conditions and exceptions may be outside these words.")
        lines += [f"   NOTE: {note}" for note in point["notes"]]
    for figure in answer["figures"]:
        lines += ["", f"OPPOSING COUNSEL: you asked about a {figure['asked']} and no point resting on an Act "
                  "gives one. The law found says:"]
        lines += [f'   - {f["source"]}: "{f["text"]}"' for f in figure["found"]]
    if answer["conditions"]:
        lines += ["", "OPPOSING COUNSEL: conditions and exceptions the points above did not mention:"]
        for entry in answer["conditions"]:
            lines.append(f"   {entry['source']}:")
            lines += [f'      - "{text}"' for text in entry["texts"]]
            if entry["more"]:
                lines.append(f"      - and {entry['more']} more in the same section")
    if answer["set_aside"]:
        lines += ["", "OPPOSING COUNSEL SET THESE ASIDE (shown so you can judge for yourself):"]
        for item in answer["set_aside"]:
            lines.append(f"   - {item['source']}: {item['text']}")
            lines.append(f"     Objection: {item['why']}.")
    if answer["may_not_answer"]:
        lines += ["", "These sources may not answer all of your question."]
    if answer["rejected"]:
        lines += ["", f"Citation Checker rejected {sum(answer['rejected'].values())} summary(ies): "
                  + "; ".join(f"{count} x {reason}" for reason, count in answer["rejected"].items())]
    lines += ["", "Not checked: whether the law or judgment is still good. Relevance checks can miss things."]
    return "\n".join(lines)

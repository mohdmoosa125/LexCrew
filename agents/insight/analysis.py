"""Legal Analysis writes the points. Citation Checker tries to break them.

Analysis (local model): every point must name a source and copy words from it.
Checker (code first, then model): the source exists, the words are really there, the numbers are in
the source, the words are not a party's argument, and the source supports the point.
A point that fails is removed. Nothing here shows that a law or judgment is still good today.
"""
import difflib
import re

from jallad_brain import ask_model
from step3_judgment_search import ARGUMENT, role_of_quote

STRONG_LAW = 0.30           # a section scoring below this (and not named by the person) is only a weak match
# Every source the researchers kept reaches Insight (there used to be a cut at 4 Acts and 4 judgments, which
# silently dropped the 5th and 6th). What is limited is the TEXT, by a budget shared fairly between sources, so
# the prompt still fits the 12k context: 20,000 + 7,000 characters is about 7,000-8,500 tokens of legal text.
LAW_BUDGET, CASE_BUDGET = 20000, 7000
LAW_CHARS, CASE_CHARS = 6000, 1600        # the most any one source may take
MIN_QUOTE = 25
MAX_CLAIMS = 6              # was 5; 8 was too slow on qwen2.5:14b (7 minutes per answer, 2026-12-01)


# ------------------------------------------------------------------ the sources

def fair_shares(lengths, budget, most):
    """How many characters each source may use: short ones in full, the long ones share what is left equally."""
    allowed = [min(n, most) for n in lengths]
    while sum(allowed) > budget:
        top = max(allowed)
        rest = sum(a for a in allowed if a < top)
        level = max((budget - rest) // max(sum(a == top for a in allowed), 1), 200)
        if level >= top:
            break
        allowed = [min(a, level) for a in allowed]
    return allowed


def main_section(heading, asked):
    """The section whose heading IS the thing asked about ("Theft" for a question about theft), not a special form
    of it ("Theft in dwelling house"). Code decides, because the small model kept choosing special forms."""
    h = re.sub(r"^(punishment|penalty) for ", "", (heading or "").casefold()).strip(" .")
    return len(h) >= 4 and re.search(r"(?<![a-z])" + re.escape(h) + r"(?![a-z])", asked.casefold()) is not None


def evidence_of(state):
    """The only text Analysis may use. One structured record per source, kept through every later agent:
    id (label), kind, name, heading, page, paragraph, text, score, and what gives it authority."""
    found = {}
    laws = state["legal_result"]["hits"]
    case = state.get("case_file") or {}
    asked = " ".join([case.get("question", ""), case.get("understood", "")])
    laws = sorted(laws, key=lambda h: not main_section(h.get("heading"), asked))      # the general rule first
    for number, (h, room) in enumerate(zip(laws, fair_shares([len(h["text"]) for h in laws], LAW_BUDGET, LAW_CHARS)), 1):
        found[f"L{number}"] = {
            "id": f"L{number}", "kind": "law",
            "name": f"{h['act']}, section {h['section']}" if h.get("section") else h["act"],
            "heading": h.get("heading") or "", "page": h["page"], "paragraph": None, "text": h["text"][:room],
            "score": h.get("score"), "origin": h.get("origin", "pdf"), "act": h.get("act"), "section": h.get("section"),
            "file": h.get("file"), "main": main_section(h.get("heading"), asked),
            "newer": h.get("newer_than_event", False), "replaced": h.get("replaced", False),
            "shortened": len(h["text"]) > room or h.get("cut", False),
            "strong": h.get("score", 0) >= STRONG_LAW or h.get("exact_reference", False) or h.get("named_act", False),
            "authority": {"type": "Act", "replaced": h.get("replaced", False),
                          "named_by_person": bool(h.get("exact_reference") or h.get("named_act"))},
        }
    usable = [h for h in state["case_result"]["hits"] if not h.get("looks_like_argument")]
    shares = fair_shares([len(h["text"]) for h in usable], CASE_BUDGET, CASE_CHARS)
    for number, (h, room) in enumerate(zip(usable, shares), 1):
        para = f"paragraph {h['paragraph']}" if h["paragraph"] is not None else "unnumbered text"
        found[f"C{number}"] = {
            "id": f"C{number}", "kind": "case",
            "name": f"{h['title'] or h['source_file']} ({h['citation'] or 'no neutral citation'}), {para}",
            "heading": "", "page": h["page_start"], "paragraph": h["paragraph"], "text": h["text"][:room],
            "segments": h.get("segments", []), "score": h.get("score"), "origin": h.get("origin", "pdf"),
            "citation": h.get("citation"), "date": h.get("date"), "file": h.get("source_file"),
            "coarse": not h["paragraph_reliable"], "cited_by": h.get("cited_by", 0),
            "leading_for": h.get("leading_for", ""),
            "shortened": len(h["text"]) > room,
            "role": h.get("role", ""), "has_holding": h.get("has_holding", False),
            "argument_share": h.get("argument_share", 0),
            "authority": {"type": "judgment", "court": h.get("court", "Supreme Court of India"), "date": h.get("date"),
                          "followed_by": h.get("cited_by", 0)},
        }
    return found


def sources_left_out(state):
    """Retrieved sources that Insight does not get, each with the reason: nothing is dropped silently."""
    return [{"name": f"{h.get('title') or h.get('source_file')} para {h.get('paragraph')}", "score": h.get("score"),
             "why": "the passage is mostly a party's argument, not the court's view"}
            for h in state["case_result"]["hits"] if h.get("looks_like_argument")]


def source_blocks(evidence):
    blocks = []
    for label, e in evidence.items():
        note = " [this law began AFTER the event date]" if e.get("newer") else ""
        if e.get("replaced"):
            note += " [REPEALED: replaced on 1 July 2024 by the new criminal codes; say so if you use it]"
        if e.get("main"):
            note += " [MAIN SECTION: the general rule for what was asked. Use it first]"
        if e["kind"] == "law" and not e.get("strong"):
            note += " [WEAK MATCH: may not be about this question]"
        if e.get("cited_by"):
            note += f" [LEADING CASE: followed by {e['cited_by']} of the other judgments found]"
        if e.get("leading_for"):
            note += f" [LEADING AUTHORITY on {e['leading_for']} (checked list)]"
        if e.get("has_holding"):
            note += " [THE COURT'S OWN RULING is in this passage]"
        elif e.get("role") in ("facts", "procedural history"):
            note += f" [mostly {e['role'].upper()} of that case, not a rule]"
        if e.get("argument_share", 0) >= 0.2:
            note += " [part of this is a PARTY'S ARGUMENT: do not quote that part]"
        blocks.append(f"[{label}] {e['name']}. {e['heading']}{note}\n{e['text']}")
    return blocks


# ------------------------------------------------------------------ Legal Analysis

ANALYSIS_SCHEMA = {"type": "object", "properties": {
    "claims": {"type": "array", "maxItems": MAX_CLAIMS, "items": {"type": "object", "properties": {
        "source": {"type": "string"}, "quote": {"type": "string"}, "point": {"type": "string"}},
        "required": ["source", "quote", "point"]}},
    "not_answered": {"type": "string", "maxLength": 300}}, "required": ["claims", "not_answered"]}

ANALYSIS_SYSTEM = """You are the Legal Analysis agent of an Indian legal help desk.
Answer the QUESTION using only the SOURCES. Do not use anything you remember.
Give up to 6 claims, the most useful first. Be thorough: where the SOURCES say it, give separate claims for
what the rule is, who it applies to, the punishment or consequence, the conditions and exceptions, the time
limits, and the steps the person can take. Never invent a claim to fill the list. For each claim:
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
How an Indian lawyer chooses the law:
- Put the section that DEFINES or PUNISHES the offence or right asked about first. Use a special or aggravated
  form (theft in a dwelling house, cheating by personation, grievous hurt) only when the facts fit that form.
- For events on or after 1 July 2024 the Bharatiya Nyaya Sanhita (BNS), Bharatiya Nagarik Suraksha Sanhita
  (BNSS) and Bharatiya Sakshya Adhiniyam (BSA) apply, not the IPC, CrPC or Evidence Act. When the person asks
  what an old section is now, answer with the new code's section that has the same heading, and say what it was.
- Give the punishment exactly as the section words it (the maximum, "or fine", "or both"), and any time limit,
  notice or limitation period, as a separate claim.
- When the person asks what they can do, include the remedy or procedure the SOURCES give (complaint, FIR,
  notice, appeal), each as its own claim.
- If two sources say the same thing, use the Act's section, not a judgment repeating it.
- A SCHEDULE that lists offences of another Act (the BNSS First Schedule: "Section 318(4) ... 7 years ...
  Cognizable") only classifies them. Take the offence and its punishment from the offence's own section when it
  is among the SOURCES; use the schedule only for whether the offence is cognizable, bailable, and which court
  tries it.
- not_answered: say what part of the question the sources do not answer. Write "" if they answer it fully."""


def analyse(state):
    case, evidence = state["case_file"], evidence_of(state)
    left_out = sources_left_out(state)
    prompt = question_block(case) + "\n\nSOURCES:\n\n" + "\n\n".join(source_blocks(evidence))
    if state.get("feedback"):
        prompt += "\n\nYour last attempt was rejected. Do not repeat these mistakes:\n" + "\n".join(state["feedback"])
    reply = ask_model(ANALYSIS_SYSTEM, prompt, ANALYSIS_SCHEMA, agent="ANALYSIS")
    if reply is None:                   # an infrastructure status, never a legal finding
        return {"claims": [], "not_answered": "The language model is not running.", "evidence": evidence,
                "status": "model_unavailable", "left_out": left_out, "history": []}
    # every claim gets a stable id: Counterpoint and CiteProof match on it, never on the (edited) wording
    claims = [{**c, "id": f"P{n}"} for n, c in enumerate(reply["claims"][:MAX_CLAIMS], 1)]
    return {"claims": claims, "not_answered": reply["not_answered"].strip(), "evidence": evidence, "status": "ok",
            "left_out": left_out, "history": []}


def question_block(case):
    """The question as every drafting prompt states it, with its separate parts when Nexus found more than one."""
    text = f"QUESTION: {case.get('understood') or case['question']}\n" \
           f"Place: {case.get('place') or 'not stated'}. When: {case.get('date_words') or 'not stated'}."
    parts = case.get("parts") or []
    if len(parts) > 1:
        text += "\nThe question has these parts. Cover each part that the sources answer:\n" + \
                "\n".join(f"  {n}. {p}" for n, p in enumerate(parts, 1))
    return text


# ------------------------------------------------------------------ repairing single points (not the whole draft)

REPAIR_SCHEMA = {"type": "object", "properties": {"repairs": {"type": "array", "maxItems": MAX_CLAIMS, "items": {
    "type": "object", "properties": {
        "id": {"type": "string", "maxLength": 8}, "action": {"type": "string", "enum": ["repair", "remove"]},
        "source": {"type": "string", "maxLength": 6}, "quote": {"type": "string"}, "point": {"type": "string"}},
    "required": ["id", "action", "source", "quote", "point"]}}}, "required": ["repairs"]}

REPAIR_SYSTEM = """You are the Legal Analysis agent of an Indian legal help desk. Some of your points were checked
and have a PROBLEM. Fix ONLY those points; the others are already accepted.
For each point listed under POINTS TO FIX give its id and an action:
 repair = write the point again so the stated problem is gone. If the problem says something was left out, add
          it. If it says the source does not say that, say only what the source says, or use a different SOURCE
          that does. If it says the passage is an argument, facts or one case's order, use the court's own ruling.
          source: the label of ONE source. quote: at least 8 words copied EXACTLY from that source.
          point: one or two plain sentences saying only what the quote and its source say, with every condition.
 remove = no source supports a correct version of this point (leave source, quote and point as "").
Use only the SOURCES. Do not use anything you remember. Never invent a quote."""


def repair_claims(state):
    """Insight's second job: mend the points Counterpoint objected to or CiteProof rejected, one by one.
    The other points, and the verdicts they already have, are left exactly as they were. Every change is
    written to draft['history'] (the problem, what the point was, what became of it)."""
    draft, case = state["draft"], state["case_file"]
    wanted = {r["id"]: r for r in state.get("repair") or []}
    targets = [c for c in draft["claims"] if c.get("id") in wanted]
    history = list(draft.get("history") or [])
    if not targets:
        return draft
    listing = "\n".join(f"[{c['id']}] source {c['source']} | point: {c['point']} | PROBLEM: {wanted[c['id']]['problem']}"
                        for c in targets)
    prompt = (question_block(case) + "\n\nSOURCES:\n\n" + "\n\n".join(source_blocks(draft["evidence"]))
              + "\n\nPOINTS TO FIX:\n" + listing)
    reply = ask_model(REPAIR_SYSTEM, prompt, REPAIR_SCHEMA, agent="ANALYSIS")
    if reply is None:                   # nothing changes; the points keep the verdicts they had
        return {**draft, "history": history + [{"id": c["id"], "stage": wanted[c["id"]]["stage"],
                                                "problem": wanted[c["id"]]["problem"], "outcome": "repair unavailable"}
                                               for c in targets]}
    answers = {r["id"].strip().strip("[]").upper(): r for r in reply["repairs"]}
    claims = []
    for c in draft["claims"]:
        if c.get("id") not in wanted:
            claims.append(c)
            continue
        fix, record = answers.get(c["id"].upper()), {"id": c["id"], "stage": wanted[c["id"]]["stage"],
                                                     "problem": wanted[c["id"]]["problem"],
                                                     "before": {k: c.get(k) for k in ("source", "quote", "point")}}
        usable = fix and fix["action"] == "repair" and fix["point"].strip() and fix["quote"].strip() \
            and fix["source"].strip().strip("[]").upper() in draft["evidence"]
        if not usable:                  # removed, or the repair names no real source: the point is excluded
            history.append({**record, "outcome": "removed"})
            continue
        new_id = f"{c['id']}r"
        claims.append({"id": new_id, "source": fix["source"].strip(), "quote": fix["quote"], "point": fix["point"],
                       "replaces": c["id"], "origin": "repair"})
        history.append({**record, "outcome": "repaired", "new_id": new_id})
    return {**draft, "claims": claims, "history": history}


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

VERDICTS = ["supported", "partially_supported", "unsupported", "contradicted", "insufficient_evidence"]
SUPPORT_SCHEMA = {"type": "object", "properties": {
    "verdict": {"type": "string", "enum": VERDICTS}, "missing": {"type": "string", "maxLength": 160},
    "misleading_without_it": {"type": "boolean"}, "reason": REASON},
    "required": ["verdict", "missing", "misleading_without_it", "reason"]}

# Five verdicts instead of yes/no. With yes/no the model rejected sound points only for leaving out detail
# (2026-12-01 baseline: 91 of 226 "does not support" rejections said the point was accurate but "omits" something).
SUPPORT_SYSTEM = """You check one legal STATEMENT against its SOURCE, strictly. Choose the verdict:
 supported = everything the statement says is in the source.
 partially_supported = everything the statement says is true to the source, but it leaves out part of what the
   source says on that point. Write what is left out in `missing`.
 unsupported = the statement says something the source does not say, or is about a different situation.
 contradicted = the statement says the opposite of the source, gets a number, time limit or person wrong,
   changes who may do what, or turns "may" into "must".
 insufficient_evidence = the source is too short or unclear to tell.
missing: what the statement leaves out ("" if nothing).
misleading_without_it: true if a person relying on the statement could be misled because that part is left out:
   a condition that must be met, an exception, a time limit, or who the rule applies to. It is also true if the
   statement states a rule as applying always when the source makes it depend on a condition.
   false if what is left out is only extra detail, reasons, procedure or other rules.
reason: at most 20 words."""


def support_verdict(reply):
    """(passes?, why not, status) from CiteProof's reply. A true point that only leaves out detail passes; one
    that leaves out a condition, exception or limit does not, and says what to add (so Insight can repair it)."""
    verdict, missing = reply["verdict"], reply["missing"].strip()
    if verdict == "supported" or (verdict == "partially_supported" and not reply["misleading_without_it"]):
        return True, "", "SUPPORTED"
    if verdict == "partially_supported":
        return False, "it leaves out something a person needs: " + (missing or reply["reason"]), "PARTIALLY_SUPPORTED"
    if verdict == "contradicted":
        return False, "it contradicts the source: " + reply["reason"], "CONTRADICTED"
    if verdict == "insufficient_evidence":
        return False, "the source is not enough to tell: " + reply["reason"], "INSUFFICIENT_EVIDENCE"
    return False, "the source does not support it: " + reply["reason"], "UNSUPPORTED"


def status_of(why):
    """The class of a rejection, for the audit trail, the trace and the benchmark."""
    for start, status in (("it could not be checked", "VERIFICATION_UNAVAILABLE"),
                          ("it leaves out", "PARTIALLY_SUPPORTED"), ("it contradicts", "CONTRADICTED"),
                          ("the source is not enough", "INSUFFICIENT_EVIDENCE"),
                          ("the source does not support", "UNSUPPORTED"), ("the source never mentions", "UNSUPPORTED"),
                          ("it states a number", "CONTRADICTED"), ("it names a source", "INCORRECT_CITATION"),
                          ("the quote is from", "NOT_THE_COURTS_VIEW"), ("the quote is", "INCORRECT_QUOTATION"), ("the quote reads", "NOT_THE_COURTS_VIEW"),
                          ("the judgment is only", "NOT_THE_COURTS_VIEW"), ("the words", "NOT_THE_COURTS_VIEW"),
                          ("the passage says this rule", "OUTDATED_AUTHORITY"), ("the passage is about the old", "OUTDATED_AUTHORITY"),
                          ("the section does not govern", "NOT_RELEVANT"), ("it does not answer", "NOT_RELEVANT")):
        if why.startswith(start):
            return status
    return "UNSUPPORTED"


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
                                  f"TEXT: {section_window(source['text'], point.get('quote', ''))}\n\nPOINT: {point['point']}",
                      FIT_SCHEMA, agent="CITATION")
    if reply is None:
        return UNAVAILABLE
    if not reply["applies"]:
        return "the section does not govern this situation: " + reply["reason"]
    return "" if reply["answers"] else "it does not answer the question: " + reply["reason"]


def section_window(text, quote, size=2500):
    """The start of the section plus the stretch around the quoted words. Only the first 2,500 characters were
    shown before, and a rule further down was never seen: RP Act s.8(3), the two-year rule, starts at character
    3,808, so the point was rejected as "does not govern this situation" (benchmark A12, 2026-12-02)."""
    if len(text) <= size:
        return text
    at = text.casefold().find(" ".join(quote.split()[:8]).casefold()) if quote else -1
    if at < 0 or at + 600 < size:
        return text[:size]
    return f"{text[:700]}\n[...]\n{text[max(700, at - 800):at + 1000]}"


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
        if ARGUMENT.search(quote) or role_of_quote(source["text"], claim["quote"]) == "argument":
            return None, "the quote reads as a party's argument, not the court's view"
        in_court_words = any(quote in plain(s["text"]) for s in source["segments"] if s["kind"] == "court")
        if not in_court_words and any(quote in plain(s["text"]) for s in source["segments"] if s["kind"] == "headnote"):
            return None, "the quote is from the law report's summary (headnote), not the court's words"
        voice = "" if in_court_words else "This wording is a quotation inside the judgment; it may not be that court's own view."
    verdict = ask_model(SUPPORT_SYSTEM, f"SOURCE ({source['name']}. {source['heading']}):\n{source['text']}\n\n"
                                        f"STATEMENT: {claim['point']}", SUPPORT_SCHEMA, agent="CITATION")
    if verdict is None:
        return None, UNAVAILABLE
    passes, why, _ = support_verdict(verdict)
    if not passes:
        return None, why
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
             "whether would years yesterday month months happen happened please tell "
             # everyday question words that rejected correct points ("the source never mentions 'named'"; 8 such
             # rejections in benchmark areas A21-A30, 2026-12-02)
             "named tried without victim questioning someone somebody another anyone person's people other "
             "allowed using taken taking getting asked asking really still".split())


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
    # verdicts already given stay: after a single point is repaired only the new point is checked (ids are stable)
    earlier, earlier_words = {}, {}
    for bucket in ("passed", "rejected"):
        for item in (state.get("verification") or {}).get(bucket, []):
            if item.get("id"):
                earlier[item["id"]] = (bucket, item)
    for item in (state.get("verification") or {}).get("words_only", []):
        earlier_words[item.get("id")] = item
    for claim in draft["claims"]:
        if claim.get("id") in earlier:
            bucket, item = earlier[claim["id"]]
            (passed if bucket == "passed" else rejected).append(item)
            if claim["id"] in earlier_words:
                words_only.append(earlier_words[claim["id"]])
                shown.add((earlier_words[claim["id"]]["source"], plain(earlier_words[claim["id"]]["quote"]).strip(" .\"'")))
            continue
        drafted = claim["point"]        # kept for old drafts without ids (objections were keyed by wording)
        claim = repair(claim, draft["evidence"])
        verified, why = check_claim(claim, draft["evidence"], question)
        if verified:
            passed.append({**verified, "drafted": drafted, "status": "SUPPORTED"})
            continue
        if why == UNAVAILABLE:          # not checked is not rejected: no words-only fallback, no legal verdict
            unavailable.append({**claim, "why": why, "status": "VERIFICATION_UNAVAILABLE"})
            continue
        rejected.append({**claim, "why": why, "status": status_of(why)})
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

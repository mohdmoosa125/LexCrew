"""LexCrew's legal library as MCP tools, so a strong outside model (Claude Desktop / Claude Code) does the reading
and writing while LexCrew's own library does the finding.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" "C:\\agentic AI\\mcp_server\\server.py"

It talks over stdio (the MCP way). Nothing here searches on its own: every tool calls the chatbot's own LexScan /
CaseTrace search (agents/lexscan/researchers.py, judgments_aws/search.py) and Nexus's date and wording rules
(agents/nexus/jallad_brain.py). The search object loads the models (about 3 GB of memory) on the FIRST tool call
that needs it, and is then kept for every later call. Read-only: nothing in the library is changed.
"""
import contextlib
import re
import sys
import threading
from pathlib import Path

_HOME = Path(__file__).resolve().parents[1]
sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                 if _p.is_dir() and str(_p) not in sys.path]      # the project, core/ and every agents/<name>/

import jallad_brain     # noqa: E402  (code rules only; no model is called here)

ACT_TEXT_CHARS = 3000
CASE_TEXT_CHARS = 2000
SECTION_TEXT_CHARS = 20000      # get_section: a whole section, but never a runaway one
NOT_IN_LIBRARY = "not in the library"

# common short names a model may use for an Act
ACT_ALIASES = {
    "bns": "bharatiya nyaya sanhita", "bnss": "bharatiya nagarik suraksha sanhita",
    "bsa": "bharatiya sakshya adhiniyam", "ipc": "indian penal code",
    "crpc": "code of criminal procedure 1973", "cpc": "code of civil procedure",
    "constitution": "constitution of india", "ni act": "negotiable instruments",
}

_researchers = None
_cross_ref = None
_lock = threading.Lock()


# ------------------------------------------------------------------ the shared search object (lazy)

def get_researchers():
    """The chatbot's own Researchers, built once on first use (it loads the models) and then reused."""
    global _researchers, _cross_ref
    with _lock:
        if _researchers is None:
            with contextlib.redirect_stdout(sys.stderr):    # stdout carries the MCP messages: keep it clean
                import researchers
                _cross_ref = researchers.CROSS_REF
                _researchers = researchers.Researchers()
    return _researchers


def cross_ref_pattern():
    """The chatbot's own "section 103" pattern (researchers.CROSS_REF)."""
    global _cross_ref
    if _cross_ref is None:
        import researchers
        _cross_ref = researchers.CROSS_REF
    return _cross_ref


def _trim(text, most, at=0):
    """At most `most` characters. For an Act section, `at` is where the matched piece starts (researchers'
    "match_at"): the kept part is placed around it and the section's number and heading stay at the start
    (2026-12-02 step 1: a cut from the start lost a match deep in a long section). Same rule as
    researchers.trim_around, copied so that importing this file loads no search code."""
    text = text or ""
    if len(text) <= most:
        return text, False
    m = re.match(r"\s*\[?\d+[A-Z]*\.\s.{0,200}?(—|–|―|\.-|:-)", text)
    head = m.group(0) if m else ""
    if at <= max(len(head), most // 3):
        return text[:most].rstrip() + " [...]", True
    room = max(0, most - len(head) - 12)
    start = max(len(head), min(at - room // 3, len(text) - room))
    return (head + " [...] " + text[start:start + room].strip() + " [...]").strip(), True


def _gpu(r):
    return getattr(r, "gpu", None) or contextlib.nullcontext()


def _search_phrase(question):
    """The question plus the law's own words for everyday crime words, as Nexus adds them (statute_words)."""
    words = jallad_brain.statute_words(question)
    return question + (" (" + "; ".join(words) + ")" if words else "")


def _notes_for(question):
    notes = []
    foreign = jallad_brain.foreign_law(question)
    if foreign:
        notes.append(f"FOREIGN LAW: the question is about the law of {foreign}; the library holds Indian law only.")
    return notes


# ------------------------------------------------------------------ tools

def search_acts(question: str, k: int = 6) -> dict:
    """Search the Acts in LexCrew's library (LexScan's own search). Returns the best sections, each with its Act,
    section number, heading, text (at most 3000 characters; "trimmed" says if cut) and score, plus notes (for
    example "NOT IN THE LAW LIBRARY: ..." or why IPC / CrPC 1973 sections were set aside). At most 6 sections."""
    r = get_researchers()
    with contextlib.redirect_stdout(sys.stderr), _gpu(r):
        hits, notes = r._search_law(question, _search_phrase(question))
    grade = getattr(r, "grade", None)
    if grade is not None:                       # the chatbot's own score floor and "weak matches" note
        graded = grade({"hits": hits, "notes": list(notes)})
        hits, notes = graded["hits"], graded["notes"]
    sections = []
    for h in hits[: max(0, int(k))]:
        text, trimmed = _trim(h.get("text"), ACT_TEXT_CHARS, h.get("match_at") or 0)
        sections.append({"act": h.get("act"), "section": h.get("section"), "heading": h.get("heading"),
                         "text": text, "trimmed": trimmed, "score": h.get("score")})
    notes = _notes_for(question) + list(notes)
    if not sections:
        notes.append(f"No section fits: say the law asked about is {NOT_IN_LIBRARY}.")
    return {"sections": sections, "notes": notes}


def search_judgments(question: str, k: int = 5) -> dict:
    """Search the Supreme Court judgments in LexCrew's library (CaseTrace's own search). Returns passages, each
    with the case title, citation, date, paragraph, text (at most 2000 characters), role (facts / argument /
    reasoning / holding / order), score and leading_for (the area of law it is a leading case for, if any).
    At most 5 passages. A passage whose role is "argument" is what a party said, not what the Court held."""
    r = get_researchers()
    with contextlib.redirect_stdout(sys.stderr), _gpu(r):
        hits, notes = r._search_cases(question, _search_phrase(question))
    grade = getattr(r, "grade", None)
    if grade is not None:
        graded = grade({"hits": hits, "notes": list(notes)})
        hits, notes = graded["hits"], graded["notes"]
    cases = []
    for h in hits[: max(0, int(k))]:
        text, trimmed = _trim(h.get("text"), CASE_TEXT_CHARS)
        cases.append({"title": h.get("title"), "citation": h.get("citation"), "date": h.get("date"),
                      "paragraph": h.get("paragraph"), "text": text, "trimmed": trimmed, "role": h.get("role"),
                      "score": h.get("score"), "leading_for": h.get("leading_for", "")})
    notes = _notes_for(question) + list(notes)
    if not cases:
        notes.append(f"No judgment fits: say a case on this is {NOT_IN_LIBRARY}.")
    return {"judgments": cases, "notes": notes}


def _plain(name):
    """'The Bharatiya Nyaya Sanhita, 2023' -> 'bharatiya nyaya sanhita 2023'."""
    low = re.sub(r"[^a-z0-9 ]+", " ", (name or "").casefold())
    low = re.sub(r"^\s*the\s+", "", low)
    return re.sub(r"\s+", " ", low).strip()


def _section_no(section):
    return re.sub(r"^(section|sec|s)\.?\s*", "", str(section).strip(), flags=re.IGNORECASE).strip().casefold()


def _find_act_file(r, act):
    """The library file of the Act named, or (None, close titles). Exact title first, then all words present."""
    wanted = _plain(act)
    wanted = ACT_ALIASES.get(wanted, wanted)
    titles = {}
    for (file, _), chunk in r.by_number.items():
        titles.setdefault(file, chunk.act_title or "")
    words = set(wanted.split())
    exact = sorted(f for f, t in titles.items() if _plain(t) == wanted)
    if exact:
        return exact[0], []
    close = sorted((f for f, t in titles.items() if words and words <= set(_plain(t).split())),
                   key=lambda f: (len(titles[f]), f))
    if close:
        return close[0], []
    some = sorted({t for t in titles.values() if words & set(_plain(t).split()) - {"act", "of", "and", "the"}})
    return None, some[:10]


def _whole(r, chunk):
    pieces = r.sections[r._section_key(chunk)]
    return "\n".join(p.text for p in pieces)


def get_section(act: str, section: str) -> dict:
    """The full text of one section of an Act, read from LexCrew's library. `act` may be the title ("Bharatiya
    Nyaya Sanhita, 2023") or a common short name (BNS, BNSS, BSA, IPC, CrPC, CPC). found=false means the section is
    not in the library (then say so; never fill it in from memory)."""
    r = get_researchers()
    file, close = _find_act_file(r, act)
    number = _section_no(section)
    if file is None:
        return {"found": False, "note": f"Act {NOT_IN_LIBRARY}: {act}", "close_titles": close}
    chunk = next((c for (f, n), c in r.by_number.items() if f == file and n.casefold() == number), None)
    if chunk is None:
        title = next(c.act_title for (f, _), c in r.by_number.items() if f == file)
        return {"found": False, "act": title, "note": f"Section {section} {NOT_IN_LIBRARY} for this Act."}
    text, trimmed = _trim(_whole(r, chunk), SECTION_TEXT_CHARS)
    return {"found": True, "act": chunk.act_title, "section": chunk.section_no, "heading": chunk.section_heading,
            "text": text, "trimmed": trimmed, "page": chunk.page_start, "file": chunk.source_file}


def related_sections(act: str, section: str) -> dict:
    """The sections of the same Act that this section points to ("punishable under section 103"), with their text
    (at most 3000 characters each)."""
    r = get_researchers()
    main = get_section(act, section)
    if not main["found"]:
        return {"found": False, "note": main["note"], "related": []}
    file = main["file"]
    related = []
    for number in dict.fromkeys(cross_ref_pattern().findall(main["text"])):
        chunk = r.by_number.get((file, number))
        if chunk is None or str(chunk.section_no) == str(main["section"]):
            continue
        text, trimmed = _trim(_whole(r, chunk), ACT_TEXT_CHARS)
        related.append({"act": chunk.act_title, "section": chunk.section_no, "heading": chunk.section_heading,
                        "text": text, "trimmed": trimmed})
    return {"found": True, "act": main["act"], "section": main["section"], "related": related}


def law_on_date(question: str) -> dict:
    """Which criminal codes apply, from the date in the question (Nexus's own date rule, find_date). Events before
    1 July 2024: IPC, CrPC 1973, Indian Evidence Act. From 1 July 2024: BNS, BNSS, BSA."""
    when, words = jallad_brain.find_date(question)
    start = jallad_brain.NEW_CODES_FROM.isoformat()
    if when is None:
        codes = "new"
        note = (f"No date found in the question. Use the new codes (Bharatiya Nyaya Sanhita, Bharatiya Nagarik "
                f"Suraksha Sanhita, Bharatiya Sakshya Adhiniyam), in force from {start}. If the event happened "
                f"before {start}, the old codes (IPC, CrPC 1973, Indian Evidence Act) apply: ask the person when.")
    elif when < jallad_brain.NEW_CODES_FROM:
        codes = "old"
        note = (f"The event date ({when.isoformat()}, from \"{words}\") is before {start}: the Indian Penal Code, "
                f"the Code of Criminal Procedure 1973 and the Indian Evidence Act apply to the offence. Procedure "
                f"started on or after {start} may follow the BNSS.")
    else:
        codes = "new"
        note = (f"The event date ({when.isoformat()}, from \"{words}\") is on or after {start}: the Bharatiya Nyaya "
                f"Sanhita, Bharatiya Nagarik Suraksha Sanhita and Bharatiya Sakshya Adhiniyam apply.")
    foreign = jallad_brain.foreign_law(question)
    return {"date": when.isoformat() if when else None, "date_words": words, "codes": codes,
            "new_codes_from": start, "note": note, "foreign_law": foreign or None}


ANSWER_RULES = """Rules for answering with LexCrew's library (Indian law):
1. Answer ONLY from what the LexCrew tools returned (search_acts, search_judgments, get_section, related_sections).
   Do not add law from memory.
2. Cite every legal statement: Act + section (e.g. "Bharatiya Nyaya Sanhita, 2023, section 103") or case title +
   citation. A statement you cannot cite is left out.
3. Old and new criminal codes: the IPC, CrPC 1973 and Indian Evidence Act apply only to events before 1 July 2024;
   from 1 July 2024 the BNS, BNSS and BSA apply. Call law_on_date with the question when a date matters.
4. If nothing returned fits the question, say plainly that it is not in the library. Never guess a section number.
5. A judgment passage whose role is "argument" is what a party argued, not what the Court decided.
6. The library holds Indian law only (Central Acts and Supreme Court judgments). For another country's law, say so.
7. Write in plain English for a person who is not a lawyer: short sentences, legal terms explained.
8. End with: "This is general legal information, not legal advice. Please consult a lawyer for your situation."
"""


def answer_rules() -> str:
    """The rules a model must follow when it answers from LexCrew's library. Read these first."""
    return ANSWER_RULES


TOOLS = [search_acts, search_judgments, get_section, related_sections, law_on_date, answer_rules]


def main():
    from mcp.server.fastmcp import FastMCP      # pip install "mcp[cli]" (see README.md)
    server = FastMCP("lexcrew")
    for tool in TOOLS:
        server.tool()(tool)
    server.run()                                # stdio


if __name__ == "__main__":
    main()

"""The "Sources" view: the law and judgment passages the search found, in their own words.

No model writes anything here. It is shown beside every answer, and it is what a person still gets when the
answer is refused or waits for a lawyer. It is not legal advice and not the checked answer.
"""
import re

try:
    import section_map
except Exception:                       # the sources view never fails for want of the comparison table
    section_map = None

LAW_SHOWN, CASES_SHOWN = 6, 5
LAW_LETTERS, CASE_LETTERS = 1500, 1100
REPLACED = re.compile(r"indian penal code|code of criminal procedure,? 1973|indian evidence act", re.IGNORECASE)
REPLACED_NOTE = "Repealed code: applies only to events before 1 July 2024. The new codes (BNS, BNSS, BSA) replaced it."


def _same(text):
    return re.sub(r"\W+", "", (text or "").casefold())[:400]


def _cut(text, most):
    text = re.sub(r"[ \t]+", " ", (text or "").strip())
    if len(text) <= most:
        return text
    end = text.rfind(". ", 0, most)
    return text[:end + 1 if end > most // 2 else most].rstrip() + " …"


def _now(act, section):
    """" Now: The Bharatiya Nyaya Sanhita, 2023, Section 318." for an old-code section the table maps; "" otherwise."""
    try:
        m = section_map.now_is(act, section) if section_map and section else None
    except Exception:
        m = None
    if not m:
        return ""
    weak = "" if m["relation"] in section_map.STRONG else " (only a weak match in the comparison table: check it)"
    return f" Now: {m['new_act']}, Section {m['new_section']}{weak}."


def _later_change(hit):
    """"Later change: <note>" from the judgment-standing list (core/judgment_standing.py); "" without one."""
    try:
        import judgment_standing
        standing = judgment_standing.standing_of(judgment_standing.case_id_of(hit.get("source_file")))
        note = " ".join(str((standing or {}).get("note") or "").split())
    except Exception:
        return ""
    return f"Later change: {note}" if note else ""


def build(state):
    """{"laws": [...], "cases": [...]} from what the researchers kept, or None when there is nothing."""
    laws, cases, seen = [], [], set()
    hits = ((state or {}).get("legal_result") or {}).get("hits") or []
    for hit in sorted(hits, key=lambda h: (not h.get("exact_reference"), -(h.get("score") or 0))):
        if hit.get("origin") not in ("pdf", "state_store") or not hit.get("text") or not hit.get("act"):
            continue
        key = (re.sub(r"\W+", "", hit["act"].casefold()), str(hit.get("section")), _same(hit["text"]))
        if key in seen:                                   # the library holds a few Acts twice
            continue
        seen.add(key)
        section = f"Section {hit['section']}" if hit.get("section") else ""
        laws.append({"name": ", ".join(x for x in (hit["act"], section) if x), "heading": hit.get("heading") or "",
                     "text": _cut(hit["text"], LAW_LETTERS),
                     "note": REPLACED_NOTE + _now(hit["act"], hit.get("section"))
                     if hit.get("replaced") or REPLACED.search(hit["act"]) else ""})
        if len(laws) == LAW_SHOWN:
            break
    hits = ((state or {}).get("case_result") or {}).get("hits") or []
    for hit in sorted(hits, key=lambda h: (bool(h.get("looks_like_argument")), -(h.get("score") or 0))):
        if hit.get("origin") != "pdf" or not hit.get("text") or not hit.get("title"):
            continue
        key = ("case", hit.get("citation") or hit["title"], _same(hit["text"]))
        if key in seen:
            continue
        seen.add(key)
        year = (hit.get("date") or "")[:4]
        name = " · ".join(x for x in (hit["title"], hit.get("citation") or "", year) if x)
        para = hit.get("paragraph") if hit.get("paragraph_reliable") else None      # most numbers are not reliable
        notes = ["This passage reports an argument or the facts, not the court's decision."
                 if hit.get("looks_like_argument") else "", _later_change(hit)]
        cases.append({"name": name, "heading": f"Paragraph {para}" if para else "",
                      "text": _cut(hit["text"], CASE_LETTERS), "note": " ".join(n for n in notes if n)})
        if len(cases) == CASES_SHOWN:
            break
    return {"laws": laws, "cases": cases} if laws or cases else None

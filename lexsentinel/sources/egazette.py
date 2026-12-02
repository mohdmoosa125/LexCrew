"""The Gazette of India (egazette.gov.in), read from Gazette PDFs already on this computer.

Live access: OFF. egazette.gov.in publishes no terms of use and no robots.txt; its disclaimer says nothing about
automated access; there is no API or RSS feed, and its search and "recent uploads" lists work through browser
sessions and form posts (read 2026-12-01, docs/lexsentinel/EYE_SOURCE_POLICIES.md). Silence is not permission, so
LexSentinel does not fetch from it until the owner records a decision in source_policy.json.

What this adapter does instead (permitted: it reads files a person already downloaded): every PDF in the given folder
that is a Gazette of India copy of an Act (Part II, Section 1) becomes one observation with what the Gazette prints:

  item_id     the Gazette's own id, e.g. CG-DL-E-29032025-262126
  title, act_number, year, enacted (assent "[29th March, 2025.]"), published (the Gazette's date line)
  evidence    gazette number, part and section, the ministry, and "amends": the principal Act an amending Act names
              ("An Act to amend the Disaster Management Act, 2005"); the address from the archive's INDEX.csv if any

    python -m lexsentinel eye scan --source egazette --snapshots "C:/Data/2 Central Acts"
"""
from __future__ import annotations

import re

from .base import Observation, SourceAdapter, sha256_of

GAZETTE = re.compile(r"GAZETTE\s+OF\s+INDIA", re.I)
PART = re.compile(r"PART\s+II\s*\W{0,3}\s*Section\s+1\b", re.I)
GAZETTE_ID = re.compile(r"\bCG-[A-Z]{2}-E-\d{8}-\d{4,7}\b")
DATE_LINE = re.compile(r"No\.\s*(\d{1,4})\s*\]\s*NEW\s+DELHI,\s*[A-Z]+DAY,\s*([A-Z]+)\s+(\d{1,2}),\s*((?:19|20)\d\d)", re.I)
MINISTRY = re.compile(r"(MINISTRY\s+OF\s+[A-Z ,&]+?)\s*\(\s*([A-Za-z ]+Department)\s*\)", re.I)
TITLE = re.compile(r"THE\s+(?!GAZETTE)([A-Z](?:(?!GAZETTE)[A-Z0-9 ,()'’&.\-]){3,200}?(?:ACT|CODE|SANHITA|ADHINIYAM)),\s*((?:19|20)\d\d)\s*"
                   r"(?:\(\s*)?No\.\s*(\d{1,4})\s+(?:OF|of)\s+((?:19|20)\d\d)")
ASSENT = re.compile(r"\[\s*(\d{1,2})(?:st|nd|rd|th)?\s+([A-Z][a-z]+),?\s+((?:19|20)\d\d)\s*\.?\s*\]")
AMENDS = re.compile(r"An\s+Act\s+(?:further\s+)?to\s+amend\s+the\s+(.{3,160}?(?:Act|Code|Sanhita|Adhiniyam)),\s*((?:18|19|20)\d\d)")
CALLED = re.compile(r"(?:This\s+Act|It)\s+may\s+be\s+called\s+the\s+(.{3,160}?),\s*((?:19|20)\d\d)")
RECEIVED = re.compile(r"received\s+the\s+assent\s+of\s+the\s+President\s+on\s+the\s+(\d{1,2})(?:st|nd|rd|th)?\s+([A-Z][a-z]+),?\s+((?:19|20)\d\d)")
SMALL = {"OF", "AND", "THE", "FOR", "ON", "IN", "TO"}


def _word(word):
    """ "DISASTER" -> "Disaster", "(AMENDMENT)" -> "(Amendment)", "OF" -> "of"; anything else as printed."""
    if word in SMALL:
        return word.lower()
    if word.isupper() and len(word) > 2:
        return re.sub(r"[A-Za-z]", lambda m: m.group(0).upper(), word.lower(), count=1)
    return word


MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]


def _dmy(day, month, year):
    try:
        return f"{int(day):02d}-{MONTHS.index(month.lower()) + 1:02d}-{year}"
    except ValueError:
        return None


def read_gazette(text):
    """What a Gazette Act's first pages print, or None if this is not a Gazette copy of an Act."""
    flat = " ".join(text.split())
    if not GAZETTE.search(flat) or not PART.search(flat):
        return None
    title = TITLE.search(flat)
    called = None if title else CALLED.search(flat)          # the title line is sometimes not in the text layer
    if not title and not called:
        return None
    after = title.end() if title else 0
    line = DATE_LINE.search(flat)
    assent = ASSENT.search(flat, after) if title else None
    assent_words = None if assent else RECEIVED.search(flat)
    amends = AMENDS.search(flat, after)
    ministry = MINISTRY.search(flat)
    if title:
        words = " ".join(_word(w) for w in title.group(1).split())
        name, year, number = f"The {words}, {title.group(2)}", int(title.group(2)), f"{title.group(3)} of {title.group(4)}"
    else:
        name, year, number = f"The {' '.join(called.group(1).split())}, {called.group(2)}", int(called.group(2)), None
    return {"title": name, "act_number": number, "year": year,
            "enacted": _dmy(*assent.groups()) if assent else _dmy(*assent_words.groups()) if assent_words else None,
            "published": _dmy(line.group(3), line.group(2), line.group(4)) if line else None,
            "gazette_id": (GAZETTE_ID.search(flat) or [None])[0],
            "gazette_no": f"Extraordinary, Part II, Section 1, No. {line.group(1)}" if line else None,
            "ministry": " ".join(ministry.group(0).split()) if ministry else None,
            "amends": {"title": " ".join(amends.group(1).split()), "year": int(amends.group(2))} if amends else None}


class EGazette(SourceAdapter):
    name = "egazette"
    official_hosts = ("egazette.gov.in",)

    def observe(self, transport):
        if getattr(transport, "live", True):
            from .base import NotPermitted                    # reading files only; there is no live mode
            raise NotPermitted("e-Gazette is read from downloaded Gazette PDFs only (--snapshots <folder>)")
        import pymupdf
        from ..candidate import archive_record
        observations, problems = [], []
        for path in transport.files():
            try:
                with pymupdf.open(path) as doc:
                    text = "\n".join(doc[i].get_text() for i in range(min(3, doc.page_count)))
            except Exception as error:                        # a damaged file is a problem, not a stop
                problems.append(f"{path.name}: not readable ({error!r})"[:200])
                continue
            seen = read_gazette(text)
            if seen is None:
                continue                                      # not a Gazette copy of an Act
            record = archive_record(path, git=False) or {}    # the address only; git is asked when a copy is registered
            row = record.get("row") or {}
            observations.append(Observation(
                source=self.name, item_id=seen["gazette_id"] or f"{seen['title']}|{seen['year']}", kind="act",
                title=seen["title"], act_number=seen["act_number"], year=seen["year"], enacted=seen["enacted"],
                published=seen["published"], url=row.get("pdf_url"), file_name=path.name, sha256=sha256_of(path),
                evidence={"as_passed": True, "gazette": seen["gazette_no"], "ministry": seen["ministry"], "amends": seen["amends"],
                          "file": str(path), "archive_index": record.get("index")}))
        return observations, problems

"""Leading cases: the judgments that the found judgments keep citing.

A search for "when can death be given" finds many later judgments that all cite
"Bachan Singh v. State of Punjab, (1980) 2 SCC 684". That case is the leading authority, but its own
words may not rank highest. This module reads the citations in the found passages and maps them to
judgments in the library, so the search can offer the leading case's best passage as well.

A citation is matched only by its NAME ON BOTH SIDES plus its YEAR (or an exact S.C.R. reference).
A bare name is never enough: many different people are called "Bachan Singh".
"""
import re
from collections import Counter, defaultdict

NOISE = {"ETC", "ORS", "ANR", "OTHERS", "ANOTHER", "AND", "THE", "SMT", "SHRI", "SRI", "M/S", "MS", "MR", "DR",
         "LTD", "LIMITED", "&", "DECEASED", "LRS", "THROUGH", "BY", "MRS", "KUMARI", "KM"}
WORD = re.compile(r"[A-Z][A-Z]+|[A-Z]")


SAME = {"GOVT": "GOVERNMENT", "GOVERNMENT": "GOVERNMENT", "UOI": "UNION", "ST": "STATE", "STATES": "STATE",
        "COMMR": "COMMISSIONER", "CIT": "COMMISSIONER"}


def tokens_of(side):
    return [SAME.get(t, t) for t in WORD.findall(side.upper().replace("S/O", " ").replace("@", " ")) if t not in NOISE]


def name_key(side, words=2):
    """'BACHAN SINGH ETC. ETC.' -> 'BACHAN SINGH'; 'State of Punjab' -> 'STATE OF'."""
    return " ".join(tokens_of(side)[:words])


def other_key(side):
    """The other party: its first word only ('GOVT. OF U.P.' and 'Government of Uttar Pradesh' agree)."""
    tokens = tokens_of(side)
    return tokens[0] if tokens else ""


def title_key(title):
    if not title or " v. " not in title:
        return None
    left, right = title.split(" v. ", 1)
    a, b = name_key(left), other_key(right)
    return (a, b) if a and b else None


SCR = re.compile(r"[\[(]\s*((?:19|20)\d\d)\s*[\])]\s*(SUPPL?\.?\s*)?(\d+)?\s*(?:SUPPL?\.?\s*)?S\.?\s?C\.?\s?R\.?\s*(\d+)",
                 re.IGNORECASE)
YEAR = re.compile(r"[\[(]\s*((?:19|20)\d\d)\s*[\])]|\bAIR\s*((?:19|20)\d\d)|\b((?:19|20)\d\d)\s*INSC")
# "Bachan Singh v. State of Punjab, (1980) 2 SCC 684" : up to 6 capitalised words each side of "v."
CITATION = re.compile(
    r"((?:[A-Z][\w.'&/@-]*\s+){0,5}[A-Z][\w.'&/@-]*)\s+v(?:s)?\.?\s+"
    r"((?:(?:[A-Z][\w.'&/@()-]*|of|and|the|for)\s+){0,6}?[A-Z][\w.'&/@()-]*)\s*[,;:]?\s*(?=[\[(]|AIR|\d{4}\s*INSC)")


def scr_key(text):
    m = SCR.search(text or "")
    if not m:
        return None
    year, supp, volume, page = m.groups()
    return f"{year}|{'S' if supp else ''}{volume or ''}|{page}"


class LeadingCases:
    def __init__(self, cases):
        """cases: iterable of (case_id, title, decision year, report_citation)."""
        self.by_name = defaultdict(list)
        self.by_scr = {}
        self.by_page = defaultdict(list)
        for case_id, title, year, report in cases:
            if title and " v. " in title and year:
                left, right = title.split(" v. ", 1)
                tokens, b = tokens_of(left), other_key(right)
                for start in range(min(3, len(tokens))):      # "JUSTICE K S PUTTASWAMY" is cited "K.S. Puttaswamy"
                    a = " ".join(tokens[start:start + 2])
                    if a and b and case_id not in self.by_name[(a, b, int(year))]:
                        self.by_name[(a, b, int(year))].append(case_id)
            scr = scr_key(report)
            if scr:
                self.by_scr[scr] = case_id
                year_, volume_, page_ = scr.split("|")
                self.by_page[(year_, volume_.startswith("S"), page_)].append(case_id)

    def scr_lookup(self, year, supp, volume, page):
        """'[1985] Suppl. SCR 741' finds '[1985] SUPP. 1 S.C.R. 741': the volume is often left out."""
        exact = self.by_scr.get(f"{year}|{'S' if supp else ''}{volume or ''}|{page}")
        if exact:
            return exact
        same = self.by_page.get((year, bool(supp), page), [])
        return same[0] if len(same) == 1 else None

    def cited_in(self, text):
        """The library judgments a passage cites (by name on both sides + year, or exact S.C.R.)."""
        found = set()
        for m in CITATION.finditer(text):
            tail = text[m.end():m.end() + 40]
            scr = scr_key(tail)
            if scr and scr in self.by_scr:
                found.add(self.by_scr[scr])
                continue
            y = YEAR.search(tail)
            if not y:
                continue
            year = int(next(g for g in y.groups() if g))
            left, b = tokens_of(m[1]), other_key(m[2])
            ids = None
            for start in range(len(left)):                   # "In Bachan Singh v." : skip the "In"
                a = " ".join(left[start:start + 2])
                for delta in (0, -1, 1):                      # reports can be dated a year apart
                    ids = self.by_name.get((a, b, year + delta))
                    if ids:
                        break
                if ids:
                    break
            if ids and len(ids) <= 2:                         # many same-name cases that year: too unsure
                found.update(ids)
        return found

    def most_cited(self, passages, already, top=3, at_least=2):
        """Judgments cited by at least `at_least` DIFFERENT judgments among the passages.
        passages: list of (case_id of the passage, text). Returns [(case_id, how many cite it)]."""
        citing = defaultdict(set)
        for case_id, text in passages:
            for target in self.cited_in(text):
                if target != case_id:
                    citing[target].add(case_id)
        counts = Counter({t: len(c) for t, c in citing.items() if len(c) >= at_least and t not in already})
        return counts.most_common(top)


CITATION_MARK = re.compile(r"\bS\.?\s?C\.?\s?C\b|\bS\.?\s?C\.?\s?R\b|\bAIR\b|\bSCALE\b|\bINSC\b|\bCri\.?\s?L\.?\s?J\b|"
                           r"\bv(?:s)?\.\s|\(\d{4}\)\s*\d+|\[\d{4}\]")


PROSE = re.compile(r"[a-z][a-z'-]+")


def citation_heavy(text):
    """A list of citations ("(1996) 9 SCC 502; AIR 1980 SC 898 ...") rather than reasoning."""
    words = text.split()
    if len(words) < 25:
        return False
    marks = len(CITATION_MARK.findall(text))
    prose = sum(1 for w in words if PROSE.fullmatch(w.strip(".,;:()[]\"'")))
    return marks >= 6 and prose / len(words) < 0.25          # reasoning is mostly ordinary lowercase words

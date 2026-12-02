"""Find the legal references in a piece of text. Rules only: no language model is used here.

What is found, and with what:
  judgments      party names followed by a law report ("Bachan Singh v. State of Punjab, (1980) 2 SCC 684"),
                 and law-report citations standing alone. Names are compared later with the same rules the
                 chatbot uses (judgments_aws/leading.py).
  Acts, sections the chatbot's own Pattern Library (C:/RAG System, configs/legal_patterns.yaml), one sentence
                 at a time, so a section is only tied to an Act named beside it.
  Constitution   "Article 21", "Articles 14, 19 and 21", when the piece speaks of the Constitution.
  rules          "... Rules, 1964" / "... Regulations, 2016" (a year is required).
  notifications  "S.O. 1234(E)" / "G.S.R. 12(E) dated ...".

A reference that names nothing by itself ("the said Act", a bare "Section 13", "X v. Y" with no
report or year) is counted but not stored: it cannot be checked against the library.
"""
from __future__ import annotations

import re
from collections import Counter

from . import config, normalize

Y = r"((?:1[89]|20)\d\d)"
YB = rf"(?:[\[(]\s*)?\b{Y}\b(?:\s*[\])])?"                  # a year, with or without brackets
SUPP = r"(SUPPL?\.?\s*)?"
VOL = r"(?:\(\s*(\d{1,2})\s*\)|(\d{1,2})\b)?"
SERIES = r"(?:\(\s*(Cri|Crl|Cr|L\s?&\s?S|LS|Civ|Tax)\.?\s*\)\s*)?"
RELATION = {"case": "cites", "act": "refers_to", "sec": "cites_provision", "art": "cites_article",
            "rule": "refers_to_rule", "regulation": "refers_to_rule", "notif": "refers_to_notification"}


# ------------------------------------------------------------------ law reports

def _cite(reporter, court, year, key, m):
    if year and int(year) > config.THIS_YEAR:
        return None
    return {"key": f"{reporter}|{key}", "reporter": reporter, "court": court, "year": int(year or 0),
            "text": " ".join(m.group(0).split())}


def _insc(m):
    return _cite("insc", "sc", m[1], f"{m[1]}|{int(m[2])}", m)


def _scr(m):
    year, supp1, v1, v2, supp2, v3, page = m.groups()
    return _cite("scr", "sc", year, f"{year}|{'S' if supp1 or supp2 else ''}{v1 or v2 or v3 or ''}|{int(page)}", m)


def _scc(m):
    year, supp, v1, v2, series, page = m.groups()
    series = re.sub(r"[^a-z]", "", (series or "").lower())
    series = {"crl": "cri", "cr": "cri"}.get(series, series)
    return _cite("scc", "sc", year, f"{year}|{'S' if supp else ''}{v1 or v2 or ''}|{series}|{int(page)}", m)


def _scconline(m):
    court = m[2].upper()
    return _cite("scconline", "sc" if court == "SC" else "hc", m[1], f"{m[1]}|{court}|{int(m[3])}", m)


def _air(m):
    court = re.sub(r"[^A-Za-z&]", "", m[2]).upper()
    kind = {"SC": "sc", "SCW": "sc", "PC": "foreign", "FC": "old"}.get(court, "hc")      # SCW: Supreme Court Weekly
    return _cite("air", kind, m[1], f"{m[1]}|{court}|{int(m[3])}", m)


def _vol_page(reporter, court):
    def build(m):
        return _cite(reporter, court, m[1], f"{m[1]}|{m[2] or ''}|{int(m[3])}", m)
    return build


def _crilj(m):
    return _cite("crilj", "unknown", m[1], f"{m[1]}|{int(m[2])}", m)


def _ilr(m):
    return _cite("ilr", "hc", m[1], f"{m[1]}|{m[2].upper()}|{int(m[3])}", m)


def _foreign(m):
    report = re.sub(r"[^A-Za-z]", "", m[3]).upper()
    return _cite("foreign", "foreign", None, f"{m[1]}|{m[2] or ''}|{report}|{int(m[4])}", m) | {"year": int(m[1])}


def _us(m):
    return _cite("us", "foreign", None, f"{m[1]}|{m[2]}", m) | {"year": int(m[3] or 0)}


def _other(m):
    report = re.sub(r"[^A-Za-z]", "", m[3]).upper()
    return _cite("other", "unknown", m[1], f"{m[1]}|{m[2]}|{report}|{int(m[4])}", m)


# (words that must be in the text, pattern, builder). Order matters where two could start at one place.
REPORTERS = [
    (("INSC",), re.compile(rf"{YB}\s*INSC\s*(\d{{1,4}})\b"), _insc),
    (("SCR", "C.R", "C. R"),
     re.compile(rf"{YB}\s*{SUPP}{VOL}\s*{SUPP}(?:\(\s*(\d{{1,2}})\s*\)\s*)?S\.?\s?C\.?\s?R\.?\s*(\d{{1,4}})\b", re.I), _scr),
    (("ONLINE", "ON LINE"), re.compile(rf"{YB}\s*SCC\s*On\s?[Ll]ine\s*([A-Z][A-Za-z&]{{0,5}})\s*(\d{{1,6}})\b"), _scconline),
    (("SCC", "S.C.C"), re.compile(rf"{YB}\s*{SUPP}{VOL}\s*S\.?C\.?C\.?\s*{SERIES}(\d{{1,4}})\b", re.I), _scc),
    (("AIR", "A.I.R", "A. I. R"),
     re.compile(rf"\bA\.?\s?I\.?\s?R\.?\s*(?:\(\s*\d{{1,2}}\s*\)\s*)?\(?{Y}\)?\s*"
                rf"(S\.?\s?C\.?|[A-Z](?:[A-Za-z.]|\s?&\s?){{0,12}}?)\s*(\d{{1,5}})\b"), _air),
    (("SCALE",), re.compile(rf"{YB}\s*\(?\s*(\d{{1,2}})\s*\)?\s*(?:SCALE|Scale)\s*(\d{{1,4}})\b"), _vol_page("scale", "sc")),
    (("JT", "J.T"), re.compile(rf"\bJ\.?T\.?\s*{YB}\s*\(\s*(\d{{1,2}})\s*\)\s*(?:S\.?C\.?\s*)?(\d{{1,4}})\b"), _vol_page("jt", "sc")),
    (("JT", "J.T"), re.compile(rf"{YB}\s*\(\s*(\d{{1,2}})\s*\)\s*J\.?T\.?\s*(?:\(?S\.?C\.?\)?\s*)?(\d{{1,4}})\b"), _vol_page("jt", "sc")),
    (("LJ", "L.J", "L. J"), re.compile(rf"{YB}\s*Cr(?:i|l)?\.?\s?L\.?\s?J\.?\s*(\d{{1,5}})\b"), _crilj),
    (("ILR", "I.L.R"),
     re.compile(rf"\bI\.?L\.?R\.?\s*{YB}\s*(?:\(?\d{{1,2}}\)?\s*)?([A-Z][A-Za-z]{{2,10}})\.?\s*(\d{{1,5}})\b"), _ilr),
    (("[", "("),
     re.compile(r"[\[(]\s*(1[6-9]\d\d|20\d\d)\s*[\])]\s*(\d{1,3})?\s*(A\.?C\.?|All\s?E\.?R\.?|W\.?L\.?R\.?|K\.?B\.?|"
                r"Q\.?B\.?D?\.?|Ch\.?\s?D?\.?|UKSC|UKHL|UKPC|EWCA(?:\s*Civ)?|EWHC|App\.?\s?Cas\.?|M\.?I\.?A\.?|I\.?A\.?|"
                r"Lloyd'?s\s?Rep\.?|CLR|DLR|NZLR)\s*(\d{1,5})\b"), _foreign),
    (("U.S", "U. S"), re.compile(r"\b(\d{1,3})\s*U\.\s?S\.\s*(\d{1,4})\b(?:\s*\(\s*(1[789]\d\d|20\d\d)\s*\))?"), _us),
]
OTHER = re.compile(rf"[\[(]\s*{Y}\s*[\])]\s*(\d{{1,3}})\s*([A-Z][A-Za-z.&]{{1,10}}(?:\s[A-Z][A-Za-z.&]{{1,10}}){{0,2}}?)\s*(\d{{1,5}})\b")
YEAR_ONLY = re.compile(rf"[\[(]\s*{Y}\s*[\])]")

# after the names and before the report: ", " / "(P) Ltd." / "(Dead) by LRs" / "& Ors." / "reported in"
SKIP = re.compile(r"[\s,;:.\-–—]*"
                  r"(?:\(\s*[A-Za-z][A-Za-z .]{0,12}\)\s*(?:Ltd\.?|Limited|(?:by|through)\s+L\.?\s?Rs?\.?)?[\s,.]*){0,2}"
                  r"(?:(?:&|and)\s+(?:Ors|Anr|Others|Another|others|another)\.?[\s,.]*)?"
                  r"(?:reported\s+(?:in|as|at)\s+)?")
BETWEEN = re.compile(r"\s*[:=/,]?\s*")                      # between two reports of ONE judgment; never ";" or "and"

WORD = r"[A-Z][\w.'’&/@-]*"
LEFT = rf"{WORD}(?:\s+(?:(?:of|and|the|for|&)\s+)*{WORD}){{0,6}}"
RWORD = r"[A-Z][\w.'’&/@()-]*"
RIGHT = rf"(?:(?:{RWORD}|of|and|the|for|&|by|through),?\s+){{0,9}}?{RWORD}"
AHEAD = (r"(?=[\s,;:.]{0,4}(?:[\[(]|A\.?\s?I\.?\s?R\b|(?:1[89]|20)\d\d\s*(?:\(|INSC|S\.?C\.?[CR]|Supp|SCALE|Cr)|"
         r"J\.?T\.?\s|I\.?L\.?R\b|reported\b))")
NAMES = re.compile(rf"({LEFT})\s+(?:v\.?|vs\.?|versus|Vs\.?|VS\.?|V\.|Versus|VERSUS|[vV]/s\.?)\s+({RIGHT}){AHEAD}")
FOOTNOTE = re.compile(r"\[fn(\w+)\]")


def with_footnotes(text, footnotes):
    """Recent judgments put the report in a footnote: 'Ude Singh versus State of Haryana.[fn4]'."""
    if "[fn" not in text:
        return text

    def put(m):
        note = (footnotes or {}).get(m[1])
        return f", {' '.join(str(note).split())[:300]} " if note else " "
    return FOOTNOTE.sub(put, text)


def _one_at(text, at):
    for _, pattern, build in REPORTERS:
        m = pattern.match(text, at)
        if m:
            cite = build(m)
            if cite:
                return cite, m.end()
    m = OTHER.match(text, at)
    return (_other(m), m.end()) if m and _other(m) else None


def _fit_together(first, cite):
    """Two reports of one judgment come from different law reports, a year apart at most."""
    if cite["reporter"] == first["reporter"]:
        return False
    return not (first["year"] and cite["year"]) or abs(first["year"] - cite["year"]) <= 1


def _cites_at(text, at):
    """The law reports printed right after a pair of names (several when they are parallel citations)."""
    at = SKIP.match(text, at).end()
    found, end = [], at
    while len(found) < 4:
        one = _one_at(text, at)
        if not one or (found and not all(_fit_together(f, one[0]) for f in found)):
            break
        found.append(one[0])
        end = one[1]
        at = BETWEEN.match(text, end).end()
    return found, end


def cases(text, stats):
    out, used = [], []
    if " v" in text or " V" in text:
        for m in NAMES.finditer(text):
            found, end = _cites_at(text, m.end())
            year = found[0]["year"] if found else None
            if not found:
                only = YEAR_ONLY.match(text, SKIP.match(text, m.end()).end())
                if only and int(only[1]) <= config.THIS_YEAR:
                    year, end = int(only[1]), only.end()
            if not found and not year:
                stats["names_without_citation"] += 1
                continue
            left, right = " ".join(m[1].split()), " ".join(m[2].split())
            junk = normalize.junk_names(left, right)
            if junk and not found:
                stats["unreadable_names"] += 1
                continue
            used.append((m.start(), end))
            # each spelling of the parties is kept as its own form, so one garbled copy cannot decide the matter
            key = (f"{normalize.primary(found)['key']}|{'' if junk else normalize.variant(left, right)}" if found
                   else normalize.name_key(left, right, year))
            out.append({"key": f"case|{key}", "kind": "case", "span": (m.start(), end),
                        "raw": " ".join(text[m.start():end].split())[:200],
                        "detail": {"names": None if junk else [left, right], "cites": found, "year": year}})
    upper = text.upper()
    spots = []
    for needles, pattern, build in REPORTERS:
        if any(n in upper for n in needles):
            for m in pattern.finditer(text):
                cite = build(m)
                if cite:
                    spots.append((m.start(), m.end(), cite))
    spots.sort(key=lambda s: (s[0], -s[1]))
    group, last_end = None, -1
    for start, end, cite in spots:
        if start < last_end or any(start < b and a < end for a, b in used):
            continue                                                  # inside a citation already taken
        joined = group and BETWEEN.fullmatch(text, last_end, start) and all(_fit_together(c, cite) for c in group["cites"])
        if joined:
            group["cites"].append(cite)
            group["span"] = (group["span"][0], end)
        else:
            group = {"cites": [cite], "span": (start, end)}
            out.append({"kind": "case", "group": group})
        last_end = end
    for item in out:
        group = item.pop("group", None)
        if group:
            a, b = group["span"]
            item.update(key=f"case|{normalize.primary(group['cites'])['key']}|", span=(a, b),
                        raw=" ".join(text[a:b].split())[:200],
                        detail={"names": None, "cites": group["cites"], "year": group["cites"][0]["year"]})
    return out


# ------------------------------------------------------------------ Acts and sections

NOT_A_SENTENCE_END = {"s", "ss", "sec", "secs", "art", "arts", "no", "nos", "cr", "crl", "cri", "v", "vs", "dr", "mr",
                      "mrs", "smt", "ltd", "co", "pvt", "ors", "anr", "etc", "viz", "cl", "para", "paras", "rs", "pc",
                      "suppl", "supp", "vol"}                     # "[1976] Suppl. SCR 172" is one citation, not two sentences
SENTENCE_END = re.compile(r"([.;])\s+(?=[A-Z(\"“‘])")
LAST_WORD = re.compile(r"([A-Za-z]+)$")
ACT_WORD = re.compile(r"\b(?:Act|Code|Sanhita|Adhiniyam|Ordinance)\b|[A-Z]{3,}|P\.\s?C\b")
NAMES_NOTHING = {"code", "codes", "acts", "ordinance", "sanhita", "adhiniyam", "bill", "rules", "regulations", "order",
                 "scheme", "statute", "enactment", "legislation", "constitution", "amendment", "amending"}


def sentences(text):
    start = 0
    for m in SENTENCE_END.finditer(text):
        if m[1] == ".":
            word = LAST_WORD.search(text, start, m.start())
            if word and (len(word[1]) == 1 or word[1].lower() in NOT_A_SENTENCE_END):
                continue                                              # "S. 5", "Cr. P.C.", "v. State"
        yield text[start:m.end()].strip()
        start = m.end()
    if start < len(text):
        yield text[start:].strip()


def _beside(sentence, provision, hint):
    """Is the Act named right beside the section: 'Section 7 of the X Act', 'Section 302 IPC'?"""
    at = sentence.find(provision)
    while at != -1:
        end = at + len(provision)
        if sentence.find(hint, end, end + 40 + len(hint)) != -1:
            return True
        if sentence.rfind(hint, max(0, at - 45 - len(hint)), at) != -1:
            return True
        at = sentence.find(provision, end)
    return False


def statutes(text, lib, stats):
    from legal_rag.shared.patterns import PHRASE_KINDS
    from legal_rag.shared.text import normalize as tidy
    out = []
    for sentence in sentences(text):
        if not ACT_WORD.search(sentence):
            continue
        sentence = tidy(sentence)
        for ref in lib.extract(sentence):
            if ref.kind in PHRASE_KINDS:
                continue
            hint = normalize.clean_hint(ref.act_hint)
            words = lib.hint_tokens(hint) if hint else []
            if not ref.act_titles and (not words or all(
                    len(w) == 1 or w in NAMES_NOTHING or w in normalize.PLACES     # "the Bombay Act" names no one Act
                    or w in lib.generic_qualifiers or w in lib.leading_stopwords for w in words)):
                stats["contextual"] += 1                              # "Section 13" alone, "the said Act", "the Code"
                continue
            section = normalize.section(ref.section) if ref.section else ""
            if section and not _beside(sentence, ref.raw, ref.act_hint or ""):
                section = ""
                stats["section_far_from_act"] += 1
            name, year = normalize.act_name(hint), ref.act_year
            if year and not 1800 <= year <= config.THIS_YEAR:
                year = None
            detail = {"hint": hint, "year": year, "titles": list(ref.act_titles)}
            if section:
                key, kind, raw = f"sec|{name}|{year or ''}|{section}", "sec", f"{ref.raw} / {hint}"
                detail["section"] = section
            else:
                key, kind, raw = f"act|{name}|{year or ''}", "act", hint + (f", {year}" if year else "")
            out.append({"key": key, "kind": kind, "raw": raw[:200], "detail": detail})
    return out


# ------------------------------------------------------------------ Constitution, rules, notifications

NUMBER = r"\d{1,3}(?:-?[A-Z]{1,2})?(?:\s*\(\s*\w{1,3}\s*\))*"
ARTICLE = re.compile(rf"\bArt(?:icles?|s?\.)\s*({NUMBER}(?:\s*(?:,|and|&|or|to|read\s+with|r/w)\s*{NUMBER}){{0,12}})")
NOT_THE_CONSTITUTION = re.compile(r"\s*(?:of\s+)?(?:the\s+)?(?:\w+\s+){0,3}?(?:Limitation|Schedule|Convention|Covenant|"
                                  r"Treaty|Declaration|Agreement|Association|Charter|GATT|Protocol|Statute)", re.I)
ARTICLE_NUMBER = re.compile(r"(?<![(\w])(\d{1,3})(-?[A-Z]{1,2})?(?![\w)])")


def articles(text, stats):
    out = []
    if "Art" not in text:
        return out
    constitution = "onstitution" in text
    for m in ARTICLE.finditer(text):
        if not constitution or NOT_THE_CONSTITUTION.match(text, m.end(), m.end() + 60):
            stats["articles_not_of_constitution"] += 1                # Limitation Act schedule, treaties ...
            continue
        for number, letters in ARTICLE_NUMBER.findall(re.sub(r"\([^)]*\)", " ", m[1])):
            if 1 <= int(number) <= 395:
                article = normalize.section(number + letters)
                out.append({"key": f"art|{article}", "kind": "art", "raw": " ".join(m[0].split())[:200],
                            "span": m.span(), "detail": {"article": article}})
    return out


TITLE_WORD = r"[A-Z(][\w&'’.()/-]*"
RULES = re.compile(rf"\b([A-Z][\w&'’.()/-]*(?:\s+(?:{TITLE_WORD}|of|and|the|for|in|to|on)){{0,12}}?\s+(Rules|Regulations))"
                   rf"\s*,?\s*{Y}\b")
NOT_A_TITLE = {"in", "under", "the", "by", "as", "of", "see", "vide", "per", "and", "but", "thus", "both", "that", "this",
               "these", "those", "whether", "since", "when", "where", "while", "after", "before", "rule", "rules",
               "regulation", "regulations", "section", "said", "new", "old", "amended", "amendment", "draft", "framed",
               "statutory", "relevant", "aforesaid", "such", "also", "held", "to", "for", "on"}


def rules(text, stats):
    out = []
    if "Rules" not in text and "Regulations" not in text:
        return out
    for m in RULES.finditer(text):
        words = m[1].split()
        while words and (len(words[0]) == 1 or words[0].strip("(),.").casefold() in NOT_A_TITLE):
            words = words[1:]
        if len(words) < 3 or int(m[3]) > config.THIS_YEAR:           # "the Rules, 1964" names nothing
            stats["contextual"] += 1
            continue
        title = " ".join(words)
        kind = "rule" if m[2] == "Rules" else "regulation"
        out.append({"key": f"{kind}|{normalize.act_name(title)}|{m[3]}", "kind": kind, "raw": f"{title}, {m[3]}"[:200],
                    "span": m.span(), "detail": {"title": title, "year": int(m[3])}})
    return out


NOTIFICATION = re.compile(r"\b(S\.\s?O\.|SO|G\.\s?S\.\s?R\.|GSR)\s*(?:No\.?\s*)?(\d{1,5})\s*(\(\s*E\s*\))?")
DATED = re.compile(r"[\s,]*(?:dated|dt\.?)\s*(?:the\s*)?(\d{1,2})(?:st|nd|rd|th)?[\s./\-]*([A-Za-z]{3,9}|\d{1,2})"
                   r"[\s.,/\-]*((?:19|20)\d\d)", re.I)


def notifications(text, stats):
    out = []
    if "S.O" not in text and "SO " not in text and "G.S.R" not in text and "GSR" not in text:
        return out
    for m in NOTIFICATION.finditer(text):
        dated = DATED.match(text, m.end())
        if not m[3] and not dated:
            continue                                                  # "SO" the word, or a bare serial number
        series = "so" if m[1].upper().startswith("S") else "gsr"
        year = int(dated[3]) if dated and int(dated[3]) <= config.THIS_YEAR else None
        end = dated.end() if dated else m.end()
        out.append({"key": f"notif|{series}|{int(m[2])}|{year or ''}", "kind": "notif", "span": (m.start(), end),
                    "raw": " ".join(text[m.start():end].split())[:200],
                    "detail": {"series": series, "number": int(m[2]), "year": year,
                               "date": " ".join(dated[0].split(None, 1)[-1].split()) if dated else None}})
    return out


# ------------------------------------------------------------------ one piece, one document

# How a court treats an earlier judgment. Order matters: the first pattern that matches a phrase names it.
TREATMENTS = [
    ("partly_overruled", re.compile(r"\b(?:partly|partially|impliedly)\s+over-?\s?ruled\b|\bover-?\s?ruled\s+(?:in\s+part|to\s+the\s+extent)\b", re.I)),
    ("overruled", re.compile(r"\bover-?\s?rul(?:ed|ing)\b", re.I)),
    ("not_good_law", re.compile(r"\bno\s+longer\s+(?:a\s+)?good\s+law\b|\bnot\s+(?:a\s+)?good\s+law\b|\bper\s+incuriam\b|"
                                r"\bdoes\s+not\s+lay\s+down\s+(?:the\s+)?(?:correct|good)\s+law\b", re.I)),
    ("reversed", re.compile(r"\breversed\b", re.I)),
    ("doubted", re.compile(r"\bdoubted\b|\bdoubt\s+the\s+correctness\b", re.I)),
    ("referred_to_larger_bench", re.compile(r"\breferred\s+to\s+a\s+larger\s+bench\b|\brequires?\s+reconsideration\b", re.I)),
    ("distinguished", re.compile(r"\bdistinguish(?:ed|able)\b", re.I)),
    ("affirmed", re.compile(r"\baffirmed\b", re.I)),
    ("followed", re.compile(r"\b(?:followed|relied\s+(?:up)?on|reaffirmed)\b", re.I)),
]
NEGATED = re.compile(r"\b(?:not|never|no)\s+(?:been\s+|be\s+|yet\s+)?$|\bneed\s+not\s+(?:be\s+)?$|\bcannot\s+(?:be\s+)?$", re.I)
BEFORE_ONLY = {"overruled", "partly_overruled"}             # "X was overruled"; "overruling X" is handled below
STOP = re.compile(r"[.;]\s+(?=[A-Z(\"“‘])")


def boundaries(text):
    """Where sentences end: "." or ";" then a capital, except after "v.", "No.", "Ltd.", initials and the like."""
    out = []
    for m in STOP.finditer(text):
        if m.group(0)[0] == ".":
            word = LAST_WORD.search(text, 0, m.start())
            if word and (len(word[1]) == 1 or word[1].lower() in NOT_A_SENTENCE_END):
                continue
        out.append(m.end())
    return out


NAMED_TREATMENTS = {"overruled", "partly_overruled", "not_good_law"}   # strong words only, for a case named without a citation
NAME_RUN = re.compile(r"[A-Z][\w'’.\-]*(?:,?\s+(?:[A-Z][\w'’.\-]*|of|v\.?|vs\.?))*")
NOT_A_NAME = {"THE", "THIS", "THAT", "THESE", "COURT", "SUPREME", "HIGH", "BENCH", "CONSTITUTION", "JUDGMENT", "JUDGMENTS",
              "DECISION", "DECISIONS", "CASE", "CASES", "VIEW", "IN", "OF", "AND", "V", "VS", "WE", "IT", "HON", "BLE",
              "LEARNED", "JUDGE", "JUDGES", "JUSTICE", "J", "JJ", "ARTICLE", "SECTION", "ACT", "LAW", "PARA", "MAJORITY",
              "MINORITY", "OPINION", "FULL", "LARGER", "DIVISION", "SINGLE", "THEREFORE", "ACCORDINGLY", "HENCE", "THUS",
              "ALSO", "HOWEVER", "SUPRA", "RATIO", "DECIDENDI", "HOLDING", "PRINCIPLE", "RULE", "PRIVY", "COUNCIL", "LORDSHIPS",
              "HOUSE", "LORDS", "MR", "DR", "SMT", "SHRI", "I", "A", "AN", "AS", "SO", "IS", "WAS", "BE", "BY", "ON", "TO", "FOR"}


def name_words(text):
    """The words of a case name that can tell it apart ("ADM Jabalpur" -> {"ADM", "JABALPUR"})."""
    return {w for w in re.findall(r"[A-Z0-9]+", (text or "").upper()) if w not in NOT_A_NAME and len(w) > 1}


# "Gian Kaur's case has overruled the view taken in P. Rathinam": the case before the word did the overruling
ACTIVE = re.compile(r"\b(?:has|have|had)\s+(?:(?:expressly|impliedly|specifically|clearly|also|thus|rightly|since|partly|"
                    r"partially)\s+)?$", re.I)
# "it cannot be deemed to have overruled ...", "can not be said to have been overruled"
NOT_SAID = re.compile(r"\b(?:cannot|can\s+not|could\s+not|not)\s+(?:be\s+)?(?:said|deemed|held|treated|taken|read|regarded)\s+to\s+(?:have\s+)?(?:been\s+)?$", re.I)
# "the doctrine of prospective overruling in Bimlesh Tanwar" names a doctrine, not a treatment of that case
DOCTRINE = re.compile(r"\bprospective(?:ly)?\s+$|\bdoctrine\s+of\s+$|\bprinciple\s+of\s+$", re.I)


# after "overruling" / "has overruled" the case must come next: "overruled X", "overruled the view taken in X",
# "overruling its earlier decision in X" (not "had overruled the objection, relying on X")
OBJECT_GAP = re.compile(r"^[\s,:—–-]*(?:(?:the|its|their|an?|this\s+Court'?s)\s+)?(?:(?:earlier|said|previous|own|two|three|"
                        r"aforesaid|majority)\s+){0,2}(?:(?:decisions?|judgments?|views?|ratio|law|propositions?|principles?|"
                        r"observations?|cases?|dicta|dictum)\b[^.;]{0,70}?\b(?:in|of)\s+(?:the\s+(?:case|matter)s?\s+of\s+)?)?$", re.I)


def _named(full, start, end, m, forward=False):
    """The case a sentence names, when it names one without a citation: the last name before the treatment word
    ("ADM Jabalpur must be and is accordingly overruled"), or the first after "overruling" / "has overruled"."""
    if forward or m.group(0).lower().endswith("ing"):
        runs = [r for r in list(NAME_RUN.finditer(full, m.end(), end))[:1] if OBJECT_GAP.match(full[m.end():r.start()])]
    else:
        runs = list(NAME_RUN.finditer(full, start, m.start()))[-1:]
    words = name_words(runs[0].group(0)) if runs else set()
    return f"name:{' '.join(sorted(words))}" if words else None


def treatments(full, items):
    """[(form key, treatment)] for what this piece says about the judgments it cites. A treatment belongs to the
    citation nearest before it in the same sentence ("X was overruled in Y" is not attributed to Y), or, for
    "overruling X", the one right after it. Negated phrases ("has not been overruled") are skipped.
    A sentence with a strong treatment word and no citation at all may name the case instead ("ADM Jabalpur must be and
    is accordingly overruled"): that gives ("name:ADM JABALPUR", treatment), which Findings links to a case the same
    document cites under that name, or drops."""
    spans = sorted((i["span"][0], i["span"][1], i["key"]) for i in items if i["kind"] == "case")
    out = []
    for name, pattern in TREATMENTS:
        for m in pattern.finditer(full):
            lead = full[max(0, m.start() - 40):m.start()]
            if NEGATED.search(lead[-25:]) or NOT_SAID.search(lead) or (name in BEFORE_ONLY and DOCTRINE.search(lead)):
                continue
            active = name in BEFORE_ONLY and bool(ACTIVE.search(lead))
            stops = boundaries(full)
            start = max([b for b in stops if b <= m.start()] or [0])
            end = min([b for b in stops if b > m.end()] or [len(full)])
            before = [s for s in spans if start <= s[0] and s[1] <= m.start()]
            after = [s for s in spans if m.end() <= s[0] < end]
            if (m.group(0).lower().endswith("ing") or active) and after:
                if OBJECT_GAP.match(full[m.end():after[0][0]]):
                    out.append((after[0][2], name))          # "overruling X", "Y has overruled the view taken in X"
            elif active:
                named = None if before else _named(full, start, end, m, forward=True)
                if named:
                    out.append((named, name))
            elif before:
                out.append((before[-1][2], name))
            elif after and name not in BEFORE_ONLY:
                out.append((after[0][2], name))
            elif not before and not after and name in NAMED_TREATMENTS:
                named = _named(full, start, end, m)
                if named:
                    out.append((named, name))
    seen, unique = set(), []
    for key, name in out:                                    # one phrase, one treatment (the first pattern wins)
        if (key, name) not in seen:
            seen.add((key, name))
            unique.append((key, name))
    return unique


def find(text, footnotes=None, lib=None, with_treatments=False):
    """Every reference in one piece of text: (list of references, counters of what was set aside)."""
    stats = Counter()
    full = with_footnotes(text or "", footnotes)
    found = cases(full, stats) + articles(full, stats) + rules(full, stats) + notifications(full, stats)
    treated = treatments(full, found)
    for item in found:
        item.pop("span")                                              # the place in the text is not kept, only the piece
    if lib is not None:
        found += statutes(full, lib, stats)
    return (found, stats, treated) if with_treatments else (found, stats)


class Findings:
    """All the references of one document, one row per distinct reference."""

    def __init__(self):
        self.forms, self.stats, self.pieces, self.treated = {}, Counter(), 0, {}

    def add(self, location, text, footnotes=None, lib=None):
        self.pieces += 1
        found, stats, treated = find(text, footnotes, lib, with_treatments=True)
        self.stats.update(stats)
        for key, name in treated:                            # (form, treatment) -> times, first place it was said
            have = self.treated.setdefault((key, name), [0, location])
            have[0] += 1
        for item in found:
            row = self.forms.get(item["key"])
            if row is None:
                self.forms[item["key"]] = {"kind": item["kind"], "count": 1, "location": location, "raw": item["raw"],
                                           "detail": item["detail"]}
                continue
            row["count"] += 1
            if item["kind"] == "case":                               # keep the names and every parallel report seen
                have, new = row["detail"], item["detail"]
                have["names"] = have["names"] or new["names"]
                known = {c["key"] for c in have["cites"]}
                have["cites"] += [c for c in new["cites"] if c["key"] not in known and len(have["cites"]) < 6]

    def rows(self):
        """(reference, kind, times, where first found, as written, parsed details). No text of the document."""
        return [(key, f["kind"], f["count"], f["location"], f["raw"], f["detail"]) for key, f in self.forms.items()]

    def _same_judgment(self):
        """Case forms of this document that are one judgment: they share a citation, or print the same names in the
        same year. form key -> group number."""
        keys = [k for k, f in self.forms.items() if f["kind"] == "case"]
        parent = {k: k for k in keys}

        def root(k):
            while parent[k] != k:
                parent[k] = parent[parent[k]]
                k = parent[k]
            return k
        by_mark = {}
        for k in keys:
            detail = self.forms[k]["detail"] or {}
            parts = k.split("|")
            marks = {f"cite:{c['key']}" for c in detail.get("cites") or []}
            if len(parts) > 2 and parts[-1]:
                marks.add(f"names:{parts[-1]}:{parts[2]}")
            for mark in marks:
                if mark in by_mark:
                    parent[root(k)] = root(by_mark[mark])
                else:
                    by_mark[mark] = k
        return {k: root(k) for k in keys}

    def _by_name(self, words, groups):
        """The one judgment this document cites under a name containing all these words; None if none or several."""
        found = set()
        for k, group in groups.items():
            detail = self.forms[k]["detail"] or {}
            printed = " ".join(detail.get("names") or []) + " " + k.split("|")[-1].replace("~", " ")
            if words <= name_words(printed):
                found.add(group)
        if len(found) != 1:
            return None
        group = found.pop()
        members = [k for k, g in groups.items() if g == group]
        return max(members, key=lambda k: (self.forms[k]["count"], "|scr|" in k or "|insc|" in k))

    def treatment_rows(self):
        """(form key, treatment, times, where first said). A case named without a citation is linked to the one
        judgment this document cites under that name ("by name" in the place); an unclear name is dropped."""
        rows, groups = {}, None
        for (key, name), (n, where) in self.treated.items():
            if key.startswith("name:"):
                groups = groups if groups is not None else self._same_judgment()
                linked = self._by_name(set(key[5:].split()), groups)
                if linked is None:
                    continue
                key, where = linked, f"by name '{key[5:]}': {where}"
            have = rows.get((key, name))
            if have:
                have[0] += n
            else:
                rows[(key, name)] = [n, where]
        return [(key, name, n, where) for (key, name), (n, where) in rows.items()]

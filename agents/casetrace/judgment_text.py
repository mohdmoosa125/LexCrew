"""Tidy the raw text of scanned Supreme Court Reports (S.C.R.) before any agent reads it.

The judgment library stores the text exactly as it was scanned. Three kinds of print furniture are mixed into
the sentences, and the drafting agent (Insight) tidies them away while copying a quote, so CiteProof's
word-for-word check then fails on a sound quote:

  - running page headers: "814 SUPREME COURT REPORTS [2018] 11 S.C.R." and
    "JOSEPH SHINE v. UNION OF INDIA [DIPAK MISRA, CJI.] 815";
  - margin letters A-H that the report prints beside every fifth line ("the B Court held");
  - words broken at the end of a printed line ("circum- stances").

clean(text) removes only those. It never removes any other word, number or punctuation mark: a digit can
disappear only as part of a page header (see headers(text)). When a case is doubtful the text is left as it
is: a leftover margin letter costs little (analysis.source_span still matches the quote), a deleted initial
or a "Schedule A" would change the law. Nothing is stored: this runs when a passage is read
(researchers.Researchers._search_cases).
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[2]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import bisect
import re
from pathlib import Path

# ------------------------------------------------------------------ running headers

SCR = r"[Ss]\s?\.?\s?[Cc]\s?\.?\s?R\b\.?"                      # S.C.R.  s.c.R.  SC R  S.C.R
# "SUPREME COURT REPORTS", also as scanned: "SUPREM~,COURT REPORTS", "SUPREME c-oORT REPOk rs"
REPORTS = r"SUPREM\S{0,2}\s*\S?[CcG][-oO0U]{1,3}U?RT\s+REPO(?:RTS|\S{1,3}\s[a-z]{2})"
YEAR = r"(?:[\[\(]|\bf\s)\s?\d{4}(?:\s?\(\d\))?\s?[\]\)1]?"   # [2018]  (1996]  [19521  f 19901  [1960 (2)]
# "SUPP. 2 S.C.R."  "13 (ADDL.) S.C.R."  "l S.C.R." (a volume number is taken only with S.C.R. after it)
VOLUME = rf"(?:\s*(?:SUPP|Supp)\.?)?(?:\s*(?:\d{{1,2}}|[lI]{{1,3}})(?:\s*\((?:ADDL|Addl)\.?\))?\s*{SCR}|\s*{SCR})?"
REPORT_HEADER = re.compile(
    rf"(?:\b[A-H]\s+)?(?:\b(?P<pages>\d{{1,4}}(?:\s+\d{{1,4}})?)\s+)?"   # bottom margin letter "H", page number(s)
    rf"(?:(?:\d{{1,2}}\s+)?{SCR}[\s.]+)?{REPORTS}"                                 # "3 S.C.R. SUPREME COURT REPORTS 691"
    rf"(?:\s*{YEAR}{VOLUME}|\s+\d{{1,4}}\b(?![.,]\d))?")
ENDS_SCR = re.compile(rf"{SCR}$")
TOP_LETTER = re.compile(r"\s+[A-H](?=\s|$)")              # the margin letter "A" that opens the next page
# "[2018] 11 S.C.R." on its own. Followed by a page number, or named in a sentence ("reported in [2018] 11 S.C.R.
# at page 5", "Shine v. Union of India, [2018] 11 S.C.R."), it is a citation and stays.
BARE_VOLUME = re.compile(rf"(?<!, )(?<!in )\[\d{{4}}\]\s(?:SUPP\.\s)?\d{{1,2}}(?:\s\(ADDL\.\))?\s{SCR}"
                         rf"(?!\.?\s*(?:[\d\[(]|at\b|p\.|pp\.|page))(?:\s+[A-H](?=\s|$))?")
PAGE_LINE = re.compile(r"(?m)^[ \t]*\d{1,4}[ \t]*$")

# "[DIPAK MISRA, CJI.]"  "[M. R. SHAH, J.]"  "[V. RAMASWAMl,J.]"  "[SA WANT, J.)"  "[THAKKER, J.J"
JUDGE = re.compile(r"\[(?P<name>[A-Z][A-Z0-9.'!~\\l ]{1,45}?)\s?,?\s?(?:CJI|CJ|J)\s?\.?\s?[\]\)J]")
V_TOKENS = {"v.", "v", "v,", "vs.", "V.", "V", "r.", "1.", "&"}
TITLE_SKIP = {"THE", "M/S.", "M/S", "MIS.", "MESSRS.", "SMT.", "SHRI", "SRI", "DR.", "IN", "RE:", "RE", "MR.", "MRS."}


def _caps_token(tok):
    """A word that can belong to a running header: no lower-case letters (OCR may print "v." as "1." or "r.")."""
    if tok in V_TOKENS or re.fullmatch(r"\d{1,4}", tok) or re.fullmatch(r"1\W\.", tok):
        return True
    if re.match(r"v\.[A-Z]", tok):                             # "v.GANESHI"
        tok = tok[2:]
    return not re.search(r"[a-z]", tok) and bool(re.search(r"[A-Z]", tok))


def _key(word):
    return re.sub(r"[^A-Z0-9]", "", word.upper())


def _title_words(title):
    words = [_key(w) for w in (title or "").upper().split() if w not in TITLE_SKIP]
    return [w for w in words if w][:2]


def _judge_headers(text, title=None):
    """Spans of the case-name running headers: "PARTY v. PARTY [JUDGE, J.] 815" and the scanned variants
    where the page number sits inside the names ("A.C. MUTHIAH v. BOARD OF CONTROL FOR 473 CRICKET IN INDIA
    [GYAN SUDHA MISRA, J.]"). The opening caption of a report ("[M.P. THAKKAR AND K.N. SINGH, JJ.]") stays."""
    spans = []
    wanted = _title_words(title)
    for m in JUDGE.finditer(text):
        name = m.group("name")
        if " AND " in f" {name} " or "JJ" in m.group(0) or not re.search(r"[A-Z]{3}", name):
            continue
        # walk back over the capitals before the bracket
        before = text[:m.start()]
        toks = list(re.finditer(r"\S+", before))
        run = []
        for t in reversed(toks):
            if len(run) >= 25 or not _caps_token(t.group(0)):
                break
            run.insert(0, t)
        at_start = len(run) == len(toks)
        # a number at the left edge belongs to the text before ("within 30 STATE OF ..."), unless the
        # header opens the passage ("91 STATE OF ANDHRA PRADESH [ALTAMAS KABIR, J.]")
        while run and not at_start and re.fullmatch(r"\d{1,4}", run[0].group(0)):
            run.pop(0)
        if wanted and run:
            keys = [_key(t.group(0)) for t in run]
            # the title's first word, also run together or split by the scan ("JAGDISHCHANDER", "MANOHAR LAL")
            first = next((i for i, k in enumerate(keys) if k and (k == wanted[0] or (len(wanted[0]) >= 3 and (
                k.startswith(wanted[0]) or wanted[0] == k + "".join(keys[i + 1:i + 2]))))), None)
            if first is not None:
                while first > 0 and run[first - 1].group(0).upper() in TITLE_SKIP:
                    first -= 1                                  # "M/S" "THE" in front of the name
                if first > 0 and re.fullmatch(r"[A-H]", run[first - 1].group(0)):
                    first -= 1                                  # the bottom margin letter "H"
                run = run[first:]
        start = run[0].start() if run else m.start()
        end = m.end()
        has_page = any(re.fullmatch(r"\d{1,4}", t.group(0)) for t in run)
        after = re.match(r"\s+\d{1,4}(?![\d.,/:-])", text[end:])
        if not run and not after:
            continue                                        # a judge's signature "...... [R. MAHADEVAN, J.]"
        if after and not has_page:                              # "[DIPAK MISRA, CJI.] 815"; "] 23." is a paragraph
            end += after.end()
        letter = re.match(r"\s+[A-H](?=\s)", text[end:])
        if letter:                                              # the top margin letter "A" of the new page
            end += letter.end()
        spans.append((start, end))
    return spans


def _report_headers(text):
    """Spans of "814 SUPREME COURT REPORTS [2018] 11 S.C.R." with the margin letters around it."""
    spans = []
    for m in REPORT_HEADER.finditer(text):
        start, end = m.span()
        pages = (m.group("pages") or "").split()
        if len(pages) == 2 and int(pages[1]) != int(pages[0]) + 1:
            start = m.start("pages") + m.group("pages").rindex(pages[1])    # "within 30 142 SUPREME ...": 30 stays
        if ENDS_SCR.search(m.group(0)):                    # modern reports: the next page opens with margin "A"
            letter = TOP_LETTER.match(text, end)
            if letter:
                end = letter.end()
        spans.append((start, end))
    return spans


def _header_spans(text, title=None):
    spans = _report_headers(text) + [m.span() for rx in (BARE_VOLUME, PAGE_LINE) for m in rx.finditer(text)]
    spans += _judge_headers(text, title)
    merged = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(e, merged[-1][1]))
        else:
            merged.append((s, e))
    return merged


def headers(text, title=None):
    """The running headers clean() removes, as found in the text (used by the tests and measurements)."""
    return [text[s:e] for s, e in _header_spans(text, title)]


def _drop_headers(text, title=None):
    out, last = [], 0
    for s, e in _header_spans(text, title):
        out.append(text[last:s])
        out.append(" ")
        last = e
    out.append(text[last:])
    return "".join(out)


# ------------------------------------------------------------------ margin letters

# a capital letter after these words is a name, not a margin letter: "Schedule A", "Group D posts", "Part B"
KEEP_AFTER = set("""schedule schedules form forms exhibit exhibits ex exh ext exts annexure annexures annex appendix
group groups part parts category categories class classes grade grades type types table tables item items list
lists column columns clause plan vitamin envelope envelopes cover covers bid bids packet packets port ports
tranche slab slabs tier version sample samples specimen vehicle vehicles truck plant plants scenario hepatitis
block blocks phase zone ward wing flat plot plots unit units
series para paragraph point points mark marks step option model section sections article articles rule rules
chapter entry serial size scale band level levels route gate room house building tower platform proforma format
statement register lot batch shift team row box letter symbol sector sectors pool range circle site division
accused witness witnesses document documents map maps sketch figure figures chart note notes deed deeds
scheme schemes account accounts property properties survey khasra khata portion portions area areas region
alternative alternatives company companies party parties person persons firm firms bank banks country
countries entity entities individual buyer seller vendor vendee candidate candidates village villages""".split())
# a capital letter beside these words is a party in an example: "If A sells to B", "between A and B"
PARTY_BEFORE = set("and or nor between from to by against if than versus vs v whether unless where when "
                   "said both either neither".split())
PARTY_AFTER = set("and or nor & is was has had are were would will shall may might can could should must does "
                  "did being been be sells sold gives gave buys bought owes owed pays paid transfers transferred "
                  "agrees agreed dies died".split())
# capitalised words that follow a margin letter in practice ("the B Court held"); a name ("son of C Ramaswamy")
# is never in this list, so its initial stays
COMMON_CAP = set("""The This That These Those It Its He She His Her They Their Them We Our Us In On At As If Of For
To By With From Under Upon Into However Thus Therefore Hence Accordingly Further Moreover But And Or Nor
Court Courts High Supreme Act Acts Section Sections Article Articles Government State States Union Tribunal
Commission Constitution Code Rules Rule Regulation Regulations Bench Division Judge Judges Magistrate Sessions
Trial Appellate Collector Commissioner Board Corporation Company Bank Police Officer Inspector Legislature
Parliament Assembly Order Orders Schedule Chapter Clause Explanation Proviso Notification Statute Department
Ministry Secretary Registrar Petitioner Petitioners Respondent Respondents Appellant Appellants Accused
Plaintiff Plaintiffs Defendant Defendants Counsel Advocate Attorney Solicitor Indian India Penal Criminal Civil
Procedure Evidence Central Municipal District Revenue Income Customs Excise Sales Tax Writ Special Leave
Petition Appeal Review Full Fundamental Directive Learned Single Hon'ble Ld. Mr. Mrs. Ms. Shri Smt. Dr. Sri
Lordships Lordship Lord Justice Government's State's Court's Tribunal's Ordinance Bill Amendment Part Clauses
Sub-section Sub-Section Explanation Annexure Exhibit Ex. P.W. PW Prosecution Defence Deputy Additional
Assistant Chief Director General Managing Manager Executive Authority Authorities Council Committee Municipality
Panchayat Settlement Land Lands Acquisition Industrial Labour Workmen Employees Employer Insurance Arbitrator
Arbitration Award Agreement Contract Deed Will Trust Society Societies Cooperative Co-operative Hindu Muslim
Limitation Transfer Property Specific Relief Contract Companies Income-tax Wealth Gift Estate Duty Investigating
Station House FIR F.I.R. Sessions Additional Principal Family Sub-Divisional Divisional Railway Railways
Electricity Housing Development Bombay Calcutta Madras Delhi Allahabad Punjab Haryana Rajasthan Gujarat Kerala
Karnataka Mysore Bihar Orissa Odisha Assam Maharashtra Andhra Pradesh Madhya Uttar Tamil Nadu Jammu Kashmir
Bengal West East North South English American Privy Before After Since Although Though While When Where What
Whether Having Admittedly Similarly Again Also Even Thereafter Here Now Once Such So Then There Without Both
Neither Either No Not Every Each All Any Some One Two Three First Second Third Graduate Post Pay Selection
Committee Report Reports Union's Constitution's Petitioner's Respondent's Appellant's""".split())
NAME_TITLES = set("Mr. Mrs. Ms. Shri Smt. Dr. Sri Justice Lord Lordship Lordships Hon'ble Sardar Pandit".split())
# after a full stop only words that can never follow the article "A" count ("A Division Bench" is real English)
SENTENCE_START = set("The This That These Those It Its He She His Her They Their We Our In On At As If However "
                     "Thus Therefore Hence Accordingly Further Moreover But".split())


# what opens a new paragraph: "14."  "20.4"  "(b)"  "(iii)"  “12.3  "“The
NEW_PART = re.compile(r"\d{1,3}\.(?:\d{1,2}\.?)*$|\((?:[a-z]|[ivx]{1,4}|\d{1,2})\)$|[“\"](?=[A-Z0-9])")


def _core(tok):
    return re.sub(r"^[\"'(\[“‘]+|[\"')\].,;:”’]+$", "", tok)


def _is_margin(prev, letter, nxt, scanned=True):
    """Is this lone capital A-H a margin letter of the printed page? Doubtful cases say no. `scanned`: the
    passage shows other signs of a scanned report (a page header, or a lone letter B-H); without them a lone
    "A" is taken for the word "A" (typed judgments have no margin letters)."""
    if letter == "A" and not scanned:
        return False
    if nxt is None:                                         # last word: "... disposed of. C"
        return prev is not None and prev.endswith((".", ";", ":")) and not re.fullmatch(r"(?:[A-Z]\.)+", prev)
    if prev is None:                                        # first word: "B The appellant ..." (never "A")
        return letter != "A" and nxt in SENTENCE_START
    pcore, ncore = _core(prev), _core(nxt)
    if re.search(r"[a-z]-$", prev) and nxt[0].islower():   # "the Con- G stitution": joined afterwards
        return True
    if pcore.casefold() in PARTY_BEFORE or ncore.casefold() in PARTY_AFTER:
        return False
    if pcore.casefold() in ("xxx", "***", "...", "…"):     # "xxx xxx A reading of ...": a new sentence
        prev = pcore = "omitted."
    ends = prev.endswith((".", "?", "!", ":")) and not re.fullmatch(r"(?:[A-Za-z]\.)+", prev) and len(pcore) > 2
    if ends and letter != "A" and NEW_PART.match(nxt):      # "was advised. B 2. Contusion", "follows: G “12.3"
        return True
    if prev.endswith((".", "?", "!")):                       # after a full stop: "... held. B The appeal"
        if not ends:
            return False                                    # "S. B Sinha", "No. B"
        return (letter != "A" and nxt in COMMON_CAP) or nxt in SENTENCE_START
    if prev.endswith(":"):                                  # "summarised below: B a."; "Complaints: A redressal"
        return ends and letter != "A" and (nxt[0].islower() or nxt in COMMON_CAP)
    if pcore.casefold() in KEEP_AFTER or not re.search(r"[a-z][,;]?$", prev):
        return False                                        # "Schedule A", "Group D posts", "Article 21 A"
    if nxt[0].islower() or (nxt[0] == "(" and len(nxt) > 1 and nxt[1].islower()):
        return True                                         # "while E considering"
    if nxt not in COMMON_CAP:                               # "son of C Ramaswamy": an initial stays
        return False
    # "the B Court", "Pradesh High G Court"; never "Justice B Sudershan" (the name is not in COMMON_CAP)
    return pcore[:1].islower() or (pcore in COMMON_CAP and pcore not in NAME_TITLES)


def _in_page_sequence(i, toks, pos, lone):
    """The letter is one of the page's margin run: A, B, C ... are printed about every five lines, so a lone
    letter with a neighbouring letter (one or two steps away) at the distance of a few printed lines, in the
    right order, is a margin letter. Example parties ("A and B", "sells to C") sit a few words apart, and a
    letter that occurs twice in the passage is never taken this way."""
    seen = {}
    for j in lone:
        seen[toks[j]] = seen.get(toks[j], 0) + 1
    if seen[toks[i]] > 1:
        return False
    for j in lone:
        step = ord(toks[j]) - ord(toks[i])
        if j == i or seen[toks[j]] > 1 or abs(step) not in (1, 2):
            continue
        gap = pos[j] - pos[i]
        if gap * step > 0 and 100 <= abs(gap) / abs(step) <= 700:
            return True
    return False


def _sequence_may_drop(prev, letter, nxt):
    """Places where even a letter of the margin run is left alone."""
    if prev is None or nxt is None:
        return False
    if _core(prev).casefold() in KEEP_AFTER or re.search(r"\d[A-Za-z]?$", prev):
        return False                                        # "Schedule A", "Section 7 A"
    if letter == "A" and not re.search(r"[a-z,;]$", prev):
        return False                                        # "A" opening a sentence is the word "A"
    if not re.search(r"[a-z]", prev + nxt):
        return False                                        # inside capitals: "NOTIFICATIONS E VALIDITY OF RULE"
    return not nxt[0].isdigit()


def _margin_keep(toks, scanned=True):
    """For each word of one line: keep it (True) or drop it as a margin letter (False)."""
    pos, at = [], 0
    for tok in toks:
        pos.append(at)
        at += len(tok) + 1
    lone = [i for i, tok in enumerate(toks) if re.fullmatch(r"[A-H]", tok)]
    keep = [True] * len(toks)
    for i in lone:
        prev = toks[i - 1] if i > 0 else None
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if _is_margin(prev, toks[i], nxt, scanned) or \
                (_sequence_may_drop(prev, toks[i], nxt) and _in_page_sequence(i, toks, pos, lone)):
            keep[i] = False
    # a column of margin letters left by the scan: "A B c D", "E F G" (three or more, in alphabetical order)
    kept = [i for i in range(len(toks)) if keep[i]]
    k = 0
    while k < len(kept):
        j = k
        while j < len(kept) and re.fullmatch(r"[A-Hc]", toks[kept[j]]) and \
                (j == k or toks[kept[j]].upper() > toks[kept[j - 1]].upper()):
            j += 1
        if j - k >= 3 and toks[kept[k]] in "ABCDEFGH":
            for q in kept[k:j]:
                keep[q] = False
            k = j
            continue
        k += 1
    return keep


def _drop_margin_letters(line, scanned=True):
    toks = line.split()
    return " ".join(t for t, k in zip(toks, _margin_keep(toks, scanned)) if k)


# ------------------------------------------------------------------ words broken at the end of a line

# "X- Y" where the hyphen belongs to the word: joined back as "X-Y", not "XY"
HYPHEN_PREFIX = {"self": None, "cross": None, "non": None, "quasi": None, "well": None, "so": {"called"},
                 "subject": {"matter", "matters"}, "far": {"reaching", "fetched"}, "time": {"barred", "bound"},
                 "ex": {"parte", "gratia", "officio", "post", "facto", "cadre", "serviceman", "servicemen",
                        "employee", "employees", "president", "chairman", "wife", "husband"},
                 "vice": {"versa", "president", "chancellor", "chairman", "principal"},
                 "co": {"accused", "owner", "owners", "sharer", "sharers", "operative", "operatives", "ordinate",
                        "ordinated", "convict", "convicts", "defendant", "defendants", "worker", "workers",
                        "parcener", "parceners", "operation", "extensive", "existence", "exist", "ordination"},
                 "sub": {"section", "sections", "clause", "clauses", "rule", "rules", "para", "paragraph",
                         "paragraphs", "regulation", "regulations", "judice", "inspector", "registrar",
                         "divisional", "division", "tenant", "tenants", "lease", "letting", "contractor",
                         "contract", "bailee", "item", "items", "head", "heads", "plot", "plots"},
                 "pre": {"emption", "empt", "empted", "existing", "condition", "conditions", "deposit",
                         "independence", "constitution", "arrest", "requisite", "trial", "determined", "decided",
                         "mature", "measurement", "planned", "meditated", "meditation", "dated", "requisites"},
                 "re": {"examination", "examine", "examined", "trial", "hearing", "heard", "employment",
                        "employed", "appointment", "appointed", "assessment", "assessed", "determination",
                        "entry", "instated", "instatement", "investigation", "fixation", "organisation",
                        "organization", "allocation", "imposition", "evaluation", "valuation", "transfer",
                        "transferred", "export", "framed", "auction", "tender", "survey"},
                 "ill": {"treatment", "treated", "health", "will", "gotten", "effects", "advised", "founded"}}
PARTIES = set("plaintiff plaintiffs appellant appellants respondent respondents defendant defendants petitioner "
              "petitioners accused applicant applicants complainant claimant claimants assessee landlord tenant "
              "society company employer employee workman workmen owner purchaser vendor".split())
# a word that never ends a broken half: "change- in", "was- not" are scanned dashes, not broken words
NOT_SECOND_HALF = set("and or nor to in of not the a an said on at by for as is was be it that with from but cum "
                      "this which who are were both also only therein thereof".split())
BROKEN = re.compile(r"\b([A-Za-z]*[a-z])- ([a-z][a-z]*)")


WORDS_FILE = Path(__file__).with_name("judgment_words.txt")
_words = None


def words():
    """Lower-case words of typed (not scanned) judgments: the 2026 set in judgments_index/chunks.jsonl, each
    seen at least 3 times. Made by `python judgment_text.py words <chunks.jsonl>`. Missing file: empty set."""
    global _words
    if _words is None:
        try:
            _words = frozenset(WORDS_FILE.read_text(encoding="utf-8").split())
        except OSError:
            _words = frozenset()
    return _words


def _join(m):
    """"circum- stances" -> "circumstances"; "high- yielding" -> "high-yielding" (both halves are words and the
    joined form is not); "change- in" stays (a scanned dash, not a broken word)."""
    first, second = m.group(1), m.group(2)
    if second in NOT_SECOND_HALF:
        return m.group(0)
    low = first.casefold()
    allowed = HYPHEN_PREFIX.get(low, ())
    if allowed is None or second in (allowed or ()) or low in PARTIES:
        return f"{first}-{second}"
    known = words()
    if len(low) >= 3 and len(second) >= 3 and low + second not in known and low in known and second in known:
        return f"{first}-{second}"
    return first + second


# ------------------------------------------------------------------ the two entry points

def looks_scanned(text, title=None):
    """Signs of a scanned law report: a page header, or a lone capital B-H (never an English word)."""
    return bool(_header_spans(text or "", title)) or bool(re.search(r"(?<!\S)[B-H](?!\S)", text or ""))


def clean(text, title=None, scanned=None):
    """The passage without page headers, margin letters and line-end hyphen breaks. Every other word,
    number and punctuation mark stays. `title` (the case title) helps find where a running header starts;
    `scanned` (default: looks_scanned(text)) lets a lone "A" be taken for a margin letter."""
    if not text:
        return text or ""
    if scanned is None:
        scanned = looks_scanned(text, title)
    text = _drop_headers(text, title)
    lines = []
    for line in text.splitlines():
        line = " ".join(line.split())
        if line:
            line = _drop_margin_letters(line, scanned)
            line = BROKEN.sub(_join, line)
        lines.append(line)
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def clean_chunk(chunk):
    """A copy of a judgment passage with `text` and every segment's `text` cleaned the same way.
    Everything else (title, citation, paragraph, page, scores, kinds) is untouched; the input is not changed."""
    title = chunk.get("title")
    out = dict(chunk)
    scanned = looks_scanned(chunk.get("text") if isinstance(chunk.get("text"), str) else "", title)
    if isinstance(chunk.get("text"), str):
        out["text"] = clean(chunk["text"], title, scanned)
    segments = chunk.get("segments")
    if isinstance(segments, list):
        texts = None
        plain_pieces = all(isinstance(x, dict) and isinstance(x.get("text"), str) for x in segments)
        if isinstance(chunk.get("text"), str) and plain_pieces:
            texts = _clean_pieces(chunk["text"], title, scanned, [x["text"] for x in segments])
        if texts is None:                                   # pieces not found in the text: each cleaned alone
            texts = [clean(x["text"], title, scanned) if isinstance(x, dict) and isinstance(x.get("text"), str)
                     else None for x in segments]
        out["segments"] = [{**x, "text": t} if t is not None else x for x, t in zip(segments, texts)]
    return out


def _clean_pieces(text, title, scanned, pieces):
    """The cleaned text of each piece (segment) of a passage, with every decision taken on the WHOLE passage:
    a margin letter or a page header is judged by its real neighbours, not by where a piece happens to end, so
    each cleaned piece is the matching stretch of the cleaned passage (a word broken across two pieces is the
    one exception: it stays broken in the pieces). None if the pieces are not, in order, inside the text."""
    if "\n" in text:
        return None
    bounds, at = [], 0
    for piece in pieces:
        start = text.find(piece, at)
        if start < 0:
            return None
        bounds.append((start, start + len(piece)))
        at = start + len(piece)
    chars, last = [], 0                                     # the text as clean() sees it once headers are gone,
    for s, e in _header_spans(text, title):                 # each character with its place in the stored text
        chars += [(c, k) for k, c in enumerate(text[last:s], last)]
        chars.append((" ", -1))
        last = e
    chars += [(c, k) for k, c in enumerate(text[last:], last)]
    words, word = [], []
    for c, k in chars:
        if c.isspace():
            if word:
                words.append(word)
            word = []
        else:
            word.append((c, k))
    if word:
        words.append(word)
    keep = _margin_keep(["".join(c for c, _ in w) for w in words], scanned)
    starts = [s for s, _ in bounds]
    out = [[] for _ in pieces]
    for w, kept in zip(words, keep):
        if not kept:
            continue
        part, where = "", None
        for c, k in w:
            n = bisect.bisect_right(starts, k) - 1
            here = n if n >= 0 and k < bounds[n][1] else None
            if here != where and part:
                if where is not None:
                    out[where].append(part)
                part = ""
            part, where = part + c, here
        if part and where is not None:
            out[where].append(part)
    return [BROKEN.sub(_join, " ".join(parts)) for parts in out]


# ------------------------------------------------------------------ maintenance (python judgment_text.py ...)

def build_words(chunks_jsonl, out=WORDS_FILE, least=3):
    """Write judgment_words.txt from a JSONL of typed judgment passages (read only)."""
    import collections
    import json
    count = collections.Counter()
    with open(chunks_jsonl, encoding="utf-8") as f:
        for line in f:
            text = re.sub(r"[A-Za-z]+- [a-z]+", "", json.loads(line).get("text") or "")   # no halves of breaks
            count.update(re.findall(r"(?<![A-Za-z])[a-z]{2,}(?![A-Za-z])", text))
    Path(out).write_text("\n".join(sorted(w for w, n in count.items() if n >= least)) + "\n", encoding="utf-8")


LIBRARY = Path(__file__).resolve().parents[2] / "library" / "judgments" / "judgments.db"
SAMPLE_SEED, SAMPLE_SIZE = 20261201, 300
# what the measurement counts (the same patterns the tests use)
MEASURES = {
    "margin letters": re.compile(r"(?<=[a-z,;]) [A-H] (?=[a-z(]|[A-Z][a-z])"),
    "page headers": re.compile(r"SUPREM\S{0,2}\s*\S?[CcG][-oO0U]{1,3}U?RT\s+REPO|\[[A-Z][A-Z.' ]{2,40},\s?C?JI?\.?\]"),
    "broken hyphens": re.compile(r"[a-z]- [a-z]"),
}


def sample_chunks(db=LIBRARY, n=SAMPLE_SIZE, seed=SAMPLE_SEED):
    """n passages of the judgment library picked at random with a fixed seed, opened READ-ONLY."""
    import json
    import random
    import sqlite3
    con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    try:
        top = con.execute("SELECT max(id) FROM chunks").fetchone()[0]
        picked = []
        for i in sorted(random.Random(seed).sample(range(top + 1), n)):
            row = con.execute("SELECT data FROM chunks WHERE id = ?", (i,)).fetchone()
            if row:
                picked.append({**json.loads(row[0]), "id": i})
        return picked
    finally:
        con.close()


def measure(chunks):
    """Share of passages with each kind of print furniture, before and after clean(); characters removed."""
    n = len(chunks) or 1
    report = {}
    cleaned = [clean(c.get("text") or "", c.get("title")) for c in chunks]
    for name, rx in MEASURES.items():
        report[name] = {"before": round(100 * sum(bool(rx.search(c.get("text") or "")) for c in chunks) / n, 1),
                        "after": round(100 * sum(bool(rx.search(t)) for t in cleaned) / n, 1)}
    removed = [len(c.get("text") or "") - len(t) for c, t in zip(chunks, cleaned)]
    report["average characters removed"] = round(sum(removed) / n, 1)
    report["average characters per passage"] = round(sum(len(c.get("text") or "") for c in chunks) / n, 1)
    return report


if __name__ == "__main__":
    import json
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "words":
        build_words(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "measure":
        print(json.dumps(measure(sample_chunks(sys.argv[2] if len(sys.argv) > 2 else LIBRARY)), indent=1))
    else:
        print("usage: python judgment_text.py words <chunks.jsonl> | measure [judgments.db]")

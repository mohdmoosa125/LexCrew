"""Cleaning the scanned law-report text of judgments (judgment_text.py) and where it is used.
No Ollama. The property tests read 300 passages of the judgment library READ-ONLY and are skipped when it is
not on this computer.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests -q -p no:cacheprovider
"""
import collections
import difflib
import json
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import analysis            # noqa: E402
import judgment_text       # noqa: E402

CASES = json.loads((Path(__file__).parent / "data" / "judgment_text_cases.json").read_text(encoding="utf-8"))["cases"]
DIGIT = re.compile(r"\d")


def nonspace(text):
    return len(re.sub(r"\s", "", text))


# ------------------------------------------------------------------ hand-checked excerpts of real text

@pytest.mark.parametrize("case", CASES, ids=[c["rule"][:60] for c in CASES])
def test_hand_checked_case(case):
    assert judgment_text.clean(case["input"], case["title"]) == case["expected"]


def test_the_cases_cover_every_rule():
    rules = " | ".join(c["rule"] for c in CASES)
    for needed in ("report header", "case-name header", "standing alone", "between lower-case", "after a full stop",
                   "broken word", "Schedule A", "Form B", "Exhibit C", "Group D", "A. K. Sikri", "Article 21(A)",
                   "Part III", "list marker", "starting a sentence", "name initial", "example part", "citation"):
        assert needed in rules, needed
    assert len(CASES) >= 25


def test_small_rules():
    clean = judgment_text.clean
    assert clean("the B Court held that") == "the Court held that"
    assert clean("while E considering the") == "while considering the"
    assert clean("A person who is arrested") == "A person who is arrested"
    assert clean("circum- stances") == "circumstances"
    assert clean("well-settled law - and a dash") == "well-settled law - and a dash"
    assert clean("the change- in law") == "the change- in law"            # a scanned dash, not a broken word
    assert clean("814 SUPREME COURT REPORTS [2018] 11 S.C.R. A the") == "the"
    assert clean("JOSEPH SHINE v. UNION OF INDIA [DIPAK MISRA, CJI.] 815 the", "JOSEPH SHINE v. UNION OF INDIA") == "the"
    assert clean("relied on [1989] 1 S.C.R. 621 here") == "relied on [1989] 1 S.C.R. 621 here"
    assert clean("first\n  814  \nsecond") == "first\n\nsecond"                 # a page-number line
    assert clean("") == "" and clean(None) == ""


def test_clean_chunk_cleans_text_and_segments_and_keeps_everything_else():
    chunk = {"title": "X v. Y", "citation": "2018 INSC 1", "paragraph": 7, "page_start": 814, "score": 0.5,
             "text": "the B Court held that the circum- stances matter.",
             "segments": [{"kind": "court", "text": "the B Court held that"},
                          {"kind": "quote", "text": "the circum- stances matter.", "extra": 1}]}
    before = json.dumps(chunk, sort_keys=True)
    out = judgment_text.clean_chunk(chunk)
    assert json.dumps(chunk, sort_keys=True) == before                      # the input is not changed
    assert out["text"] == "the Court held that the circumstances matter."
    assert out["segments"] == [{"kind": "court", "text": "the Court held that"},
                               {"kind": "quote", "text": "the circumstances matter.", "extra": 1}]
    assert {k: v for k, v in out.items() if k not in ("text", "segments")} == \
        {k: v for k, v in chunk.items() if k not in ("text", "segments")}
    assert judgment_text.clean_chunk({"title": "t"}) == {"title": "t"}         # no text: nothing to do


# ------------------------------------------------------------------ properties over 300 real passages

def library():
    for place in (os.environ.get("JUDGMENTS_DB"), judgment_text.LIBRARY,
                  Path("C:/agentic AI/judgments_aws/index/judgments.db")):
        if place and Path(place).is_file():
            return Path(place)
    return None


@pytest.fixture(scope="module")
def sample():
    db = library()
    if db is None:
        pytest.skip("the judgment library (judgments_aws/index/judgments.db) is not on this computer; "
                    "set JUDGMENTS_DB to its path to run these checks")
    try:
        chunks = judgment_text.sample_chunks(db)
    except Exception as error:             # locked or unreadable: say so rather than fail on someone else's file
        pytest.skip(f"the judgment library could not be read: {error!r}")
    assert len(chunks) >= 250
    return [(c, judgment_text.clean(c["text"], c.get("title"))) for c in chunks]


def test_no_digit_is_lost_except_inside_a_page_header(sample):
    for chunk, cleaned in sample:
        headers = "".join(judgment_text.headers(chunk["text"], chunk.get("title")))
        assert collections.Counter(DIGIT.findall(chunk["text"])) == \
            collections.Counter(DIGIT.findall(cleaned)) + collections.Counter(DIGIT.findall(headers)), chunk["id"]


def test_print_furniture_only_goes_down(sample):
    total = collections.Counter()
    for chunk, cleaned in sample:
        for name, rx in judgment_text.MEASURES.items():
            before, after = len(rx.findall(chunk["text"])), len(rx.findall(cleaned))
            assert after <= before, (chunk["id"], name)
            total[name, "before"] += before
            total[name, "after"] += after
    for name in judgment_text.MEASURES:                                   # and it does go down
        assert total[name, "after"] < total[name, "before"], name


def test_little_is_deleted_outside_page_headers(sample):
    # A page header is removed whole (on a short passage that alone can be 20% of it); everything else
    # removed (margin letters, the hyphen of a broken word) stays under 3% of the non-space characters.
    for chunk, cleaned in sample:
        n = nonspace(chunk["text"])
        outside = n - nonspace("".join(judgment_text.headers(chunk["text"], chunk.get("title")))) - nonspace(cleaned)
        assert outside <= max(0.03 * n, 4), (chunk["id"], outside, n)


def test_no_word_is_lost(sample):
    """Outside the headers, every token removed is a lone margin letter, and every token changed is a broken
    word joined back (the same letters with the hyphen, space and any margin letter between them gone)."""
    lone = re.compile(r"[A-Hc]")
    for chunk, cleaned in sample:
        spans = judgment_text._header_spans(chunk["text"], chunk.get("title"))
        rest, last = [], 0
        for s, e in spans:
            rest.append(chunk["text"][last:s])
            last = e
        rest.append(chunk["text"][last:])
        a, b = " ".join(rest).split(), cleaned.split()
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op == "delete":
                assert all(lone.fullmatch(t) for t in a[i1:i2]), (chunk["id"], a[i1:i2])
            elif op in ("replace", "insert"):
                old = "".join(t for t in a[i1:i2] if not lone.fullmatch(t)).replace("-", "")
                assert old == "".join(b[j1:j2]).replace("-", ""), (chunk["id"], a[i1:i2], b[j1:j2])


def test_each_cleaned_segment_is_part_of_the_cleaned_passage(sample):
    """analysis.check_claim looks for the quote inside the court / quote / headnote segments: a margin letter or
    header must be judged the same way in a segment as in the passage. Only a word broken across two
    segments stays broken in them."""
    for chunk, _ in sample:
        once = judgment_text.clean_chunk(chunk)
        for piece in once.get("segments") or []:
            assert piece["text"] in once["text"] or piece["text"].endswith("-"), (chunk["id"], piece["text"][-80:])


def test_cleaning_twice_changes_nothing(sample):
    for chunk, cleaned in sample:
        assert judgment_text.clean(cleaned, chunk.get("title")) == cleaned, chunk["id"]
        once = judgment_text.clean_chunk(chunk)
        assert judgment_text.clean_chunk(once) == once, chunk["id"]
        assert [s.get("kind") for s in once.get("segments") or []] == [s.get("kind") for s in chunk.get("segments") or []]


# ------------------------------------------------------------------ where it is used: CaseTrace, then CiteProof

# chunk 861777 of the library (Danamma v. Amar, 2018): margin letters D and E inside the court's sentences
DANAMMA = ("23. The law relating to a joint Hindu family governed by the Mitakshara law has undergone unprecedented "
           "changes. The said D changes have been brought forward to address the growing need to merit equal treatment "
           "to the nearest female relatives, namely daughters of a coparcener. The section stipulates that a daughter "
           "would be a coparcener from her birth, and would have the same rights and liabilities as that of a son. The "
           "daughter would hold property to which she is E entitled as a coparcenary property, which would be "
           "construed as property being capable of being disposed of by her either by a will or any other "
           "testamentary disposition.")
QUOTE = "The daughter would hold property to which she is entitled as a coparcenary property"


def library_hit():
    return {"score": 0.72, "title": "DANAMMA @ SUMAN SURPUR & ANR. v. AMAR AND ORS.", "citation": "[2018] 1 S.C.R. 1",
            "date": "2018-02-01", "paragraph": 23, "page_start": 12, "source_file": "danamma.pdf", "text": DANAMMA,
            "quoted_share": 0.0, "looks_like_argument": False, "paragraph_reliable": True,
            "segments": [{"kind": "court", "text": DANAMMA}]}


@pytest.fixture
def case_researcher(monkeypatch):
    researchers = pytest.importorskip("researchers")       # needs legal_rag from C:\RAG System (no model is loaded)
    seen = []
    real_roles = researchers.passage_roles

    def roles(hit):
        seen.append(hit["text"])
        return real_roles(hit)

    monkeypatch.setattr(researchers, "passage_roles", roles)
    r = object.__new__(researchers.Researchers)            # no models: only the case search is used
    r.judgments = type("Library", (), {"search": lambda self, question, k: [library_hit()]})()
    return researchers, r, seen


def test_case_researcher_cleans_each_passage_when_it_is_read(case_researcher):
    researchers, r, seen = case_researcher
    hits, notes = r._search_cases("daughter coparcenary", "daughter coparcenary")
    assert notes == [] and len(hits) == 1
    assert " D changes" not in hits[0]["text"] and "said changes" in hits[0]["text"]
    assert QUOTE in hits[0]["text"] and QUOTE in hits[0]["segments"][0]["text"]
    assert seen == [hits[0]["text"]]                       # the passage roles were found on the cleaned text
    assert hits[0]["title"] == library_hit()["title"] and hits[0]["paragraph"] == 23


def fake_model(system, user, schema, **kw):
    if schema is analysis.SUPPORT_SCHEMA:
        return {"verdict": "supported", "missing": "", "misleading_without_it": False, "reason": "ok"}
    if schema is analysis.HOLDING_SCHEMA:
        return {"kind": "rule", "answers": True, "reason": "ok"}
    if schema is analysis.ANSWERS_SCHEMA:
        return {"question_asks": "", "point_tells": "", "answers": "yes"}
    return {"applies": True, "answers": True, "reason": "ok"}


def evidence_from(hits):
    state = {"case_file": {"question": "q"}, "legal_result": {"hits": []}, "case_result": {"hits": hits}}
    return analysis.evidence_of(state)


def test_a_tidied_quote_passes_against_the_cleaned_passage_and_fails_against_the_raw_one(case_researcher, monkeypatch):
    researchers, r, _ = case_researcher
    monkeypatch.setattr(analysis, "ask_model", fake_model)
    claim = {"id": "P1", "source": "C1", "quote": QUOTE,
             "point": "A daughter holds the property she is entitled to as coparcenary property and may dispose of it by will."}

    cleaned, _ = r._search_cases("q", "q")
    verified, why = analysis.check_claim(claim, evidence_from(cleaned), question="")
    assert why == "" and verified["source"] == "C1"
    assert verified["voice"] == ""                         # found in the court's own words (segments cleaned too)

    monkeypatch.setattr(researchers.judgment_text, "clean_chunk", lambda h: h)     # as it was before
    raw, _ = r._search_cases("q", "q")
    verified, why = analysis.check_claim(claim, evidence_from(raw), question="")
    assert verified is None and why == "the quote is not in the source word for word"

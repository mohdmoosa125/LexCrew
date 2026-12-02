"""core/judgment_standing.py: which judgments the chatbot must never rely on, or must use with a caution.

Offline: a tiny judgment database and list files are built in a temporary folder. No Ollama, no real library.
"""
import json
import sqlite3

import pytest

import judgment_standing as js

# --- the tiny library -------------------------------------------------------------------------------------------

CASES = {   # case_id: (title, year)
    "sc:2017_9_529_543_EN": ("RAJESH SHARMA AND OTHERS v. STATE OF U.P. AND ANOTHER", 2017),
    "sc:2018_12_19_50_EN": ("SOCIAL ACTION FORUM FOR MANAV ADHIKAR AND ANOTHER v. UNION OF INDIA", 2018),
    "sc:2019_1_1_9_EN": ("A v. B", 2019),
    "sc:2005_1_1_9_EN": ("OLD CASE LTD. v. STATE OF X", 2005),
    "sc:2014_1_1_9_EN": ("LATER ONE v. STATE", 2014),
    "sc:2016_1_1_9_EN": ("LATER TWO v. STATE", 2016),
    "sc:2001_1_1_9_EN": ("EARLIER ONE v. STATE", 2001),
    "sc:1973_1_1_9_EN": ("KESAVA v. KERALA", 1973),
    "sc:1967_1_1_9_EN": ("GOLAK v. PUNJAB", 1967),
    "sc:2011_1_1_9_EN": ("SAYER A v. STATE", 2011),
    "sc:2012_1_1_9_EN": ("SAYER B v. STATE", 2012),
    "sc:1990_1_1_9_EN": ("AGENT CASE v. STATE", 1990),
    "sc:1980_1_1_9_EN": ("MAYBE CASE v. STATE", 1980),
    "sc:2010_1_1_9_EN": ("OVERRULED LIST CASE v. STATE", 2010),
    "sc:1995_1_1_9_EN": ("PERSON CASE v. STATE", 1995),
    "sc:1996_1_1_9_EN": ("PARTLY CASE v. STATE", 1996),
    "sc:1999_1_1_9_EN": ("CURATED PLAIN v. STATE", 1999),
}
PIECES = {
    # Old Case (2005) 3 SCC 100 is overruled, said in the court's words by two later judgments
    1: "In view of the later Constitution Bench, the decision in Old Case Ltd. (2005) 3 SCC 100 was overruled by "
       "this larger Bench and cannot be followed.",
    2: "We note that Old Case Ltd., (2005) 3 SCC 100 stands overruled. The appeal is therefore allowed.",
    # a law-report headnote list
    3: "Case Law Reference: (2005) 3 SCC 100 - overruled. Para 12",
    # the overruling judgment is credited (Agent Case is the one that overruled Golak)
    4: "In Agent Case, (1990) 2 SCC 50, which overruled the principle in Golak, this Court held that the power exists.",
    5: "The principle in Golak was overruled by Agent Case, (1990) 2 SCC 50, and that settled the matter.",
    # only a suggestion that it might be overruled
    6: "It was faintly suggested that Maybe Case, (1980) 1 SCC 10 was unsound and fit to be overruled, but no attempt "
       "was made to substantiate the plea.",
    7: "The decision in Maybe Case, (1980) 1 SCC 10 can be overruled only by a larger Bench.",
    # Rajesh Sharma's directions modified (court's words plus the headnote)
    8: "Directions issued in Rajesh Sharma v. State of U.P., [2017] 9 SCR 529 - Modification in - Held: directions modified.",
    9: "Direction No. 19(iii) of Rajesh Sharma, [2017] 9 SCR 529 is modified to the extent that a settlement may be "
       "placed before the High Court.",
}
PIECE_CASE = {8: "sc:2018_12_19_50_EN", 9: "sc:2018_12_19_50_EN"}     # one judgment's two passages, in one run
OLD = "case|scc|2005|3||100|OLD CASE~STATE X"
AGENT = "case|scc|1990|2||50|AGENT CASE~STATE"
MAYBE = "case|scc|1980|1||10|MAYBE CASE~STATE"
RAJESH = "case|scr|2017|9||529|RAJESH SHARMA~STATE UP"
CURATED_PLAIN = "case|scc|1999|1||5|CURATED PLAIN~STATE"
FORMS = {OLD: ("Old Case Ltd. (2005) 3 SCC 100", "a:old", "sc:2005_1_1_9_EN"),
         AGENT: ("Agent Case, (1990) 2 SCC 50", "a:agent", "sc:1990_1_1_9_EN"),
         MAYBE: ("Maybe Case, (1980) 1 SCC 10", "a:maybe", "sc:1980_1_1_9_EN"),
         RAJESH: ("[2017] 9 SCR 529", "a:rajesh", "sc:2017_9_529_543_EN"),
         CURATED_PLAIN: ("(1999) 1 SCC 5", "a:plain", "sc:1999_1_1_9_EN")}


def treatments(extra=()):
    return [
        ("sc:2014_1_1_9_EN", OLD, "overruled", 1, "piece 1, para 7, page 3"),
        ("sc:2016_1_1_9_EN", OLD, "overruled", 1, "piece 2, para 9, page 4"),
        ("sc:2011_1_1_9_EN", AGENT, "overruled", 1, "piece 4, para 3, page 2"),
        ("sc:2012_1_1_9_EN", AGENT, "overruled", 1, "piece 5, para 3, page 2"),
        ("sc:2011_1_1_9_EN", MAYBE, "overruled", 1, "piece 6, para 3, page 2"),
        ("sc:2012_1_1_9_EN", MAYBE, "overruled", 1, "piece 7, para 3, page 2"),
        ("sc:2018_12_19_50_EN", RAJESH, "modified", 1, "piece 8, para None, page 1, headnote"),
        *extra]


def build(tmp_path, rows=None, person=(), overruled=None, curated=None):
    db_path = tmp_path / "judgments.db"
    db = sqlite3.connect(db_path)
    db.executescript("""
        CREATE TABLE cases (case_id TEXT PRIMARY KEY, court_level TEXT, year INT, data TEXT);
        CREATE TABLE chunks (id INTEGER PRIMARY KEY, case_id TEXT, court_text INT, data TEXT);
        CREATE TABLE lexsentinel_docs(doc_id TEXT PRIMARY KEY, store TEXT, kind TEXT, year INTEGER);
        CREATE TABLE lexsentinel_forms(form_key TEXT PRIMARY KEY, kind TEXT, raw TEXT, authority_id TEXT);
        CREATE TABLE lexsentinel_authorities(authority_id TEXT PRIMARY KEY, kind TEXT, title TEXT, year INTEGER,
            library_doc TEXT);
        CREATE TABLE lexsentinel_treatments(doc_id TEXT, form_key TEXT, treatment TEXT, count INTEGER, location TEXT,
            PRIMARY KEY(doc_id, form_key, treatment));
        CREATE TABLE lexsentinel_precedent_status(authority_id TEXT PRIMARY KEY, status TEXT NOT NULL,
            decided_by TEXT NOT NULL, decided_at TEXT NOT NULL, effective_from TEXT, note TEXT);
    """)
    for case_id, (title, year) in CASES.items():
        db.execute("INSERT INTO cases VALUES (?,?,?,?)", (case_id, "Supreme Court", year,
                                                          json.dumps({"title": title, "date": f"{year}-05-01"})))
        db.execute("INSERT INTO lexsentinel_docs VALUES (?,?,?,?)", (case_id, "judgments", "judgment", year))
    for i, text in PIECES.items():
        db.execute("INSERT INTO chunks VALUES (?,?,?,?)", (i, PIECE_CASE.get(i, "x"), 1, json.dumps({"text": text})))
    for form_key, (raw, authority, library_doc) in FORMS.items():
        db.execute("INSERT INTO lexsentinel_forms VALUES (?,?,?,?)", (form_key, "case", raw, authority))
        db.execute("INSERT INTO lexsentinel_authorities VALUES (?,?,?,?,?)",
                   (authority, "case", None, CASES[library_doc][1], library_doc))
    for extra_authority, library_doc in (("a:person", "sc:1995_1_1_9_EN"), ("a:partly", "sc:1996_1_1_9_EN"),
                                         ("a:listed", "sc:2010_1_1_9_EN")):
        db.execute("INSERT INTO lexsentinel_authorities VALUES (?,?,?,?,?)",
                   (extra_authority, "case", None, CASES[library_doc][1], library_doc))
    db.executemany("INSERT INTO lexsentinel_treatments VALUES (?,?,?,?,?)", treatments() if rows is None else rows)
    db.executemany("INSERT INTO lexsentinel_precedent_status VALUES (?,?,?,?,?,?)", person)
    db.commit()
    db.close()
    (tmp_path / "overruled.json").write_text(json.dumps(overruled if overruled is not None else {
        "sc:2010_1_1_9_EN": {"title": "OVERRULED LIST CASE v. STATE", "date": "2010-01-01", "said_by": 1,
                             "evidence": ["LATER TWO v. STATE (2016-02-02): ... - overruled"]}}), encoding="utf-8")
    rows_curated = curated if curated is not None else [
        {"case_id": "sc:1973_1_1_9_EN", "case_name": "Kesavananda Bharati v. State of Kerala", "year": 1973,
         "status_note": ""},
        {"case_id": "sc:1967_1_1_9_EN", "case_name": "I.C. Golak Nath v. State of Punjab", "year": 1967,
         "status_note": "Overruled by Kesavananda Bharati (1973) on the amending-power point."},
        {"case_id": "sc:1999_1_1_9_EN", "case_name": "Curated Plain v. State", "year": 1999,
         "status_note": "New codes from 01-07-2024: IPC s.302 -> BNS s.103."},
        {"case_id": "", "case_name": "Not In Library", "year": 1990, "status_note": "Overruled by Someone (1999)."}]
    (tmp_path / "leading.jsonl").write_text("\n".join(json.dumps(r) for r in rows_curated), encoding="utf-8")
    return db_path


@pytest.fixture
def library(tmp_path, monkeypatch):
    def make(**kw):
        db_path = build(tmp_path, **kw)
        monkeypatch.setattr(js, "DB", db_path)
        monkeypatch.setattr(js, "OVERRULED", tmp_path / "overruled.json")
        monkeypatch.setattr(js, "CURATED", tmp_path / "leading.jsonl")
        js.reset()
        return db_path
    yield make
    js.reset()


# --- case ids --------------------------------------------------------------------------------------------------

def test_case_id_of():
    assert js.case_id_of("2017_9_529_543_EN.pdf") == "sc:2017_9_529_543_EN"
    assert js.case_id_of("S_1973_1_1_1002_EN.pdf") == "sc:S_1973_1_1_1002_EN"
    assert js.case_id_of(r"C:\lib\pdfs\2020_2_1_131_EN.pdf") == "sc:2020_2_1_131_EN"
    assert js.case_id_of("judgment_2026.pdf") is None
    assert js.case_id_of(None) is None and js.case_id_of("") is None


# --- hide / caution / cleared -----------------------------------------------------------------------------------

def test_overruled_list_hides(library):
    library()
    s = js.standing_of("sc:2010_1_1_9_EN")
    assert s["action"] == "hide" and s["source"] == "overruled list" and s["said"] == "overruled"
    assert s["by"] == [{"title": "Later Two v. State", "year": 2016}]
    assert s["note"].startswith("Overruled List Case v. State (2010): a later Supreme Court judgment overruled it")
    assert "sc:2010_1_1_9_EN" in js.hidden()


def test_later_judgments_caution_with_two_court_sentences(library):
    library()
    s = js.standing_of("sc:2005_1_1_9_EN")
    assert s["action"] == "caution" and s["source"] == "later judgments" and s["said"] == "overruled"
    assert [b["year"] for b in s["by"]] == [2014, 2016]
    assert s["note"].startswith("Old Case Ltd. v. State of X (2005): later Supreme Court judgments say it was overruled")
    assert "sc:2005_1_1_9_EN" not in js.hidden()                   # this source never hides


def test_had_partly_overruled_credits_nobody(library):
    library()
    text = "the 3-Judge Bench in Agent Case, (1990) 2 SCC 50 had only partly overruled Golak in terms below"
    s, e = js._mentions(text, AGENT, "")[0]
    assert js._patient(text, s, e) is None


def test_court_words_plus_headnote_is_enough_and_modified_is_read(library):
    """One row only (LexSentinel keeps one place per judgment); the same judgment says it again in its own words."""
    library()
    s = js.standing_of("sc:2017_9_529_543_EN")
    assert s["action"] == "caution" and s["said"] == "modified"
    assert s["note"] == ("Rajesh Sharma v. State of U.P. (2017): a later Supreme Court judgment says it was modified "
                         "(Social Action Forum for Manav Adhikar v. Union of India, 2018).")


def test_person_decisions(library):
    library(person=[("a:person", "overruled", "owner", "2026-12-02", None, "checked by hand"),
                    ("a:partly", "partly_overruled", "sme", "2026-12-02", None, None),
                    ("a:listed", "not_overruled", "sme", "2026-12-02", None, None),
                    ("a:old", "not_overruled", "sme", "2026-12-02", None, None)])
    s = js.standing_of("sc:1995_1_1_9_EN")
    assert s["action"] == "hide" and s["source"] == "person" and "checked by hand" in s["note"]
    assert js.standing_of("sc:1996_1_1_9_EN")["action"] == "caution"
    assert js.standing_of("sc:2010_1_1_9_EN") is None              # a person cleared it: beats the overruled list
    assert js.standing_of("sc:2005_1_1_9_EN") is None              # ... and the later-judgment alerts
    assert js.hidden() == {"sc:1995_1_1_9_EN"}


def test_person_decision_takes_effect_without_restart(library, monkeypatch):
    db_path = library()
    assert js.standing_of("sc:1995_1_1_9_EN") is None
    db = sqlite3.connect(db_path)
    db.execute("INSERT INTO lexsentinel_precedent_status VALUES ('a:person','reversed','owner','2026-12-02',NULL,NULL)")
    db.commit()
    db.close()
    assert js.standing_of("sc:1995_1_1_9_EN") is None              # still within the minute
    monkeypatch.setattr(js, "PERSON_REFRESH", 0)
    assert js.standing_of("sc:1995_1_1_9_EN")["action"] == "hide"
    assert "sc:1995_1_1_9_EN" in js.hidden()


# --- the guards on LexSentinel's alerts ---------------------------------------------------------------------------

def test_the_overruling_judgment_is_not_credited(library):
    library()
    assert js.standing_of("sc:1990_1_1_9_EN") is None


def test_only_might_be_overruled_is_not_enough(library):
    library()
    assert js.standing_of("sc:1980_1_1_9_EN") is None


def test_by_name_rows_are_never_used(library):
    library(rows=[("sc:2014_1_1_9_EN", OLD, "overruled", 1, "by name 'OLD CASE': piece 1, para 7, page 3"),
                  ("sc:2016_1_1_9_EN", OLD, "overruled", 1, "by name 'OLD CASE': piece 2, para 9, page 4")])
    assert js.standing_of("sc:2005_1_1_9_EN") is None


def test_a_judgment_saying_it_about_itself_is_not_used(library):
    library(rows=[("sc:2005_1_1_9_EN", OLD, "overruled", 1, "piece 1, para 7, page 3"),
                  ("sc:2016_1_1_9_EN", OLD, "overruled", 1, "piece 2, para 9, page 4")])
    assert js.standing_of("sc:2005_1_1_9_EN") is None


def test_only_later_judgments_count(library):
    library(rows=[("sc:2001_1_1_9_EN", OLD, "overruled", 1, "piece 1, para 7, page 3"),
                  ("sc:2016_1_1_9_EN", OLD, "overruled", 1, "piece 2, para 9, page 4")])
    assert js.standing_of("sc:2005_1_1_9_EN") is None


def test_one_judgment_alone_is_not_enough(library):
    library(rows=[("sc:2014_1_1_9_EN", OLD, "overruled", 1, "piece 1, para 7, page 3")])
    assert js.standing_of("sc:2005_1_1_9_EN") is None


def test_other_treatments_are_ignored(library):
    library(rows=[("sc:2014_1_1_9_EN", OLD, "followed", 1, "piece 1, para 7, page 3"),
                  ("sc:2016_1_1_9_EN", OLD, "distinguished", 1, "piece 2, para 9, page 4")])
    assert js.standing_of("sc:2005_1_1_9_EN") is None


def test_a_case_on_the_checked_list_without_a_change_note_is_skipped(library):
    rows = [("sc:2014_1_1_9_EN", CURATED_PLAIN, "overruled", 1, "piece 1, para 7, page 3"),
            ("sc:2016_1_1_9_EN", CURATED_PLAIN, "overruled", 1, "piece 2, para 9, page 4")]
    library(rows=rows)
    assert js.standing_of("sc:1999_1_1_9_EN") is None


def test_checked_list_note_cautions(library):
    library()
    s = js.standing_of("sc:1967_1_1_9_EN")
    assert s["action"] == "caution" and s["source"] == "checked list" and s["said"] == "overruled"
    assert s["by"] == [{"title": "Kesavananda Bharati", "year": 1973}]
    assert s["note"] == ("I.C. Golak Nath v. State of Punjab (1967): Overruled by Kesavananda Bharati (1973) on the "
                         "amending-power point.")
    assert js.standing_of("sc:1973_1_1_9_EN") is None


# --- never raise --------------------------------------------------------------------------------------------------

def test_missing_files_say_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(js, "DB", tmp_path / "nothing.db")
    monkeypatch.setattr(js, "OVERRULED", tmp_path / "nothing.json")
    monkeypatch.setattr(js, "CURATED", tmp_path / "nothing.jsonl")
    js.reset()
    try:
        assert js.standing_of("sc:2005_1_1_9_EN") is None
        assert js.hidden() == set()
    finally:
        js.reset()


def test_broken_files_say_nothing(tmp_path, monkeypatch):
    (tmp_path / "broken.db").write_bytes(b"this is not a database" * 50)
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "broken.jsonl").write_text("{not json\n", encoding="utf-8")
    monkeypatch.setattr(js, "DB", tmp_path / "broken.db")
    monkeypatch.setattr(js, "OVERRULED", tmp_path / "broken.json")
    monkeypatch.setattr(js, "CURATED", tmp_path / "broken.jsonl")
    js.reset()
    try:
        assert js.standing_of("sc:2005_1_1_9_EN") is None and js.hidden() == set()
    finally:
        js.reset()


def test_tables_missing_still_reads_the_lists(tmp_path, monkeypatch):
    build(tmp_path)
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    monkeypatch.setattr(js, "DB", empty)
    monkeypatch.setattr(js, "OVERRULED", tmp_path / "overruled.json")
    monkeypatch.setattr(js, "CURATED", tmp_path / "leading.jsonl")
    js.reset()
    try:
        assert js.hidden() == {"sc:2010_1_1_9_EN"}
        assert js.standing_of("sc:1967_1_1_9_EN")["source"] == "checked list"
        assert js.standing_of("sc:2005_1_1_9_EN") is None
    finally:
        js.reset()


# --- the checked list's notes ------------------------------------------------------------------------------------

@pytest.mark.parametrize("part, said", [
    ("Overruled by Kesavananda Bharati (1973) on the amending-power point.", "overruled"),
    ("s.124A kept in abeyance by S.G. Vombatkere v. UoI (2022); validity of Kedar Nath referred to a larger bench "
     "(2023); IPC replaced by BNS 2023 (s.152 is a different offence).", "changed"),
    ("Holding on electronic evidence overruled by Anvar P.V. (2014).", "overruled"),
    ("Partly changed by statute: BNSS 2023 s.173(3) (from 01-07-2024) allows a 14-day preliminary enquiry.", "changed"),
    ("Legislatively reversed by the Muslim Women (Protection of Rights on Divorce) Act 1986.", "changed"),
    ("Partly overruled by Pramati Educational & Cultural Trust v. Union of India (2014).", "partly overruled"),
    ("Watertight-compartment view rejected by R.C. Cooper (1970) and Maneka Gandhi (1978).", "not good law"),
    ("Correctness referred to a larger bench by Bar of Indian Lawyers (2024).", "doubted"),
    ("Doubted: its categories were criticised in Santosh Bariyar (2009). Not overruled.", "doubted"),
    ("Unverified and not in the DB: reportedly recalled by a 3-judge bench in Nov 2025. Name shared with another "
     "2025 judgment, so times_cited may over-count.", "doubted"),
    # no caution
    ("New codes from 01-07-2024: IPC s.302 -> BNS s.103.", None),
    ("New codes from 01-07-2024: IPC s.377 not re-enacted in BNS.", None),
    ("times_cited counts the name pattern, shared by 2 rows here (cannot tell which decision is cited)", None),
    ("several Supreme Court judgments share this party name, so times_cited_in_db over-counts", None),
    ("Followed in Mohd. Abdul Samad v. State of Telangana (2024).", None),
    ("Not overruled. Correctness of Nabam Rebia referred to a 7-judge bench in Subhash Desai (2023).", None),
    ("Overruled the time-limit line (e.g. Salauddin) and partly Siddharam Satlingappa Mhetre.", None),
    ("Doubted in Jit Ram Shiv Kumar (1980); that doubt was disapproved in Godfrey Philips (1985). Remains good law.", None),
    ("Evidence Act ss.25-27 are now BSA s.23.", None),
    ("Also referred the correctness of V.P. Shantha to a larger bench.", None),
    ("overruled.json: listed as overruled (said by: Navtej Singh Johar)", None),
])
def test_status_note_parts(part, said):
    assert js.classify_part(part) == said


def test_plain_note():
    text = js.plain_note("s.124A kept in abeyance by S.G. Vombatkere v. UoI (2022), sc:2022_1_1_9_EN; ss.41, 41A")
    assert text == "section 124A kept in abeyance by S.G. Vombatkere v. Union of India (2022); sections 41, 41A"


def test_kedar_nath_style_note(library):
    library(curated=[{"case_id": "sc:1962_2_769_812_EN", "case_name": "Kedar Nath Singh v. State of Bihar", "year": 1962,
                      "status_note": "s.124A kept in abeyance by S.G. Vombatkere v. UoI (2022); validity referred to a "
                                     "larger bench (2023). | New codes from 01-07-2024: IPC s.124A -> BNS s.152."}])
    s = js.standing_of("sc:1962_2_769_812_EN")
    assert s["note"] == ("Kedar Nath Singh v. State of Bihar (1962): section 124A kept in abeyance by S.G. Vombatkere "
                         "v. Union of India (2022); validity referred to a larger bench (2023).")
    assert s["by"] == [{"title": "S.G. Vombatkere v. Union of India", "year": 2022}]


def test_pretty_titles():
    assert js.pretty("RAJESH SHARMA AND OTHERS v. STATE OF U.P. AND ANOTHER") == "Rajesh Sharma v. State of U.P."
    assert js.pretty("Already Nice v. State") == "Already Nice v. State"


# --- analysis.py uses it --------------------------------------------------------------------------------------------

STANDING = {"case_id": "sc:2017_9_529_543_EN", "title": "Rajesh Sharma v. State of U.P.", "year": 2017,
            "action": "caution", "source": "later judgments", "said": "modified", "by": [],
            "note": "Rajesh Sharma v. State of U.P. (2017): a later Supreme Court judgment modified its directions."}
NOW_420 = {"old_act": "Indian Penal Code, 1860", "old_short": "IPC", "old_section": "420",
           "new_act": "Bharatiya Nyaya Sanhita, 2023", "new_short": "BNS", "new_section": "318",
           "relation": "close", "confidence": 0.9,
           "note": "Section 420 of the Indian Penal Code, 1860 is now Section 318 of the Bharatiya Nyaya Sanhita, 2023 "
                   "(IPC–BNS comparison table: close match)."}
NOW_498A = dict(NOW_420, old_section="498A", new_section="85",
                note="Section 498A of the Indian Penal Code, 1860 is now Section 85 of the Bharatiya Nyaya Sanhita, 2023.")
NOW_406 = dict(NOW_420, old_section="406", new_section="316", note="Section 406 ... is now Section 316 of the BNS.")
WEAK_376D = dict(NOW_420, old_section="376D", new_section="68", relation="related", confidence=0.3,
                 note="Section 376D of the Indian Penal Code, 1860 is now Section 68 of the BNS.")    # wrong: 70(1)


class FakeSectionMap:
    STRONG = ("near-identical", "close")

    @staticmethod
    def now_is(act, section):
        if "Penal" in act and str(section) == "376D":
            return WEAK_376D
        return NOW_420 if ("Penal" in act and str(section) == "420") else None

    @staticmethod
    def mapped_in(text):
        return [m for key, m in (("376D", WEAK_376D), ("498A", NOW_498A), ("420", NOW_420), ("406", NOW_406))
                if key in text]


def analysis_state(standing_by_file):
    law = {"act": "Indian Penal Code, 1860", "section": "420", "heading": "Cheating", "page": 120, "score": 0.8,
           "text": "Whoever cheats and thereby dishonestly induces the person deceived to deliver any property shall be "
                   "punished with imprisonment of either description for a term which may extend to seven years.",
           "replaced": True}
    case_text = ("The directions in paragraph 19 regarding section 498A and section 420 and section 406 of the Penal "
                 "Code shall be followed by every police officer before arrest in such cases.")
    cases = [{"title": "RAJESH SHARMA v. STATE OF U.P.", "citation": "[2017] 9 S.C.R. 529", "paragraph": 19,
              "page_start": 5, "source_file": "2017_9_529_543_EN.pdf", "text": case_text, "paragraph_reliable": True,
              "date": "2017-07-27"},
             {"title": "HIDDEN v. STATE", "citation": None, "paragraph": 3, "page_start": 2,
              "source_file": "2010_1_1_9_EN.pdf", "text": "Hidden text of an overruled judgment.",
              "paragraph_reliable": True}]
    return {"case_file": {"question": "cheating and dowry"}, "legal_result": {"hits": [law]},
            "case_result": {"hits": cases}}, standing_by_file


@pytest.fixture
def analysis_mod(monkeypatch):
    analysis = pytest.importorskip("analysis")
    standings = {"2017_9_529_543_EN.pdf": STANDING,
                 "2010_1_1_9_EN.pdf": dict(STANDING, action="hide", note="Hidden v. State (2010): overruled.")}
    monkeypatch.setattr(analysis, "standing", lambda source_file: standings.get(source_file))
    monkeypatch.setattr(analysis, "_section_map", FakeSectionMap)
    return analysis


def test_evidence_and_source_blocks(analysis_mod):
    analysis = analysis_mod
    state, _ = analysis_state(None)
    evidence = analysis.evidence_of(state)
    assert set(evidence) == {"L1", "C1"}                           # the hidden judgment is never given to Insight
    assert evidence["C1"]["standing"] == STANDING and evidence["L1"]["now"] == NOW_420
    left_out = analysis.sources_left_out(state)
    assert len(left_out) == 1 and left_out[0]["why"].startswith("marked overruled: Hidden v. State")
    blocks = analysis.source_blocks(evidence)
    assert ("[REPEALED: replaced on 1 July 2024 by the new criminal codes; the same rule is now BNS section 318; "
            "say so if you use it]") in blocks[0]
    assert (f" [LATER JUDGMENTS: {STANDING['note']} Do not present this judgment's rule as current law.]") in blocks[1]


def test_view_notes(analysis_mod):
    analysis = analysis_mod
    state, _ = analysis_state(None)
    evidence = analysis.evidence_of(state)
    law_quote = "Whoever cheats and thereby dishonestly induces the person deceived to deliver any property"
    case_quote = "The directions in paragraph 19 regarding section 498A and section 420 and section 406"
    state.update({"draft": {"evidence": evidence, "not_answered": ""},
                  "verification": {"passed": [{"source": "L1", "quote": law_quote, "point": "Cheating is punished."},
                                              {"source": "C1", "quote": case_quote, "point": "Police must follow it."}],
                                   "rejected": []},
                  "opposing": {"objections": {}, "conditions": [], "figures": []}})
    points = analysis.view(state)["points"]
    law_notes, case_notes = points[0]["notes"], points[1]["notes"]
    assert "NOW: " + NOW_420["note"] in law_notes
    assert "LATER JUDGMENTS: " + STANDING["note"] in case_notes
    now_notes = [n for n in case_notes if n.startswith("NOW: ")]
    assert now_notes == ["NOW: " + NOW_498A["note"], "NOW: " + NOW_420["note"]]     # at most 2 per point


def test_weak_section_rows_are_never_told(analysis_mod):
    analysis = analysis_mod
    assert analysis.now_is("Indian Penal Code, 1860", "376D") is None
    assert analysis.mapped_in("gang rape under section 376D IPC") == []
    assert [m["old_section"] for m in analysis.mapped_in("sections 376D and 498A IPC")] == ["498A"]
    state, _ = analysis_state(None)
    state["legal_result"]["hits"][0]["section"] = "376D"                 # a replaced section with only a weak row
    state["case_result"]["hits"][0]["text"] += " The gang rape under section 376D IPC was proved."
    evidence = analysis.evidence_of(state)
    assert evidence["L1"]["now"] is None
    blocks = analysis.source_blocks(evidence)
    assert "the same rule is now" not in blocks[0] and "Section 68" not in " ".join(blocks)
    quote = "The gang rape under section 376D IPC was proved."
    state.update({"draft": {"evidence": evidence, "not_answered": ""},
                  "verification": {"passed": [{"source": "C1", "quote": quote, "point": "Gang rape was proved."}],
                                   "rejected": []},
                  "opposing": {"objections": {}, "conditions": [], "figures": []}})
    notes = analysis.view(state)["points"][0]["notes"]
    assert not any("Section 68" in n for n in notes)


def test_treatments_are_read_again_after_a_failure(library, monkeypatch):
    library()
    real = js._read_treatments
    monkeypatch.setattr(js, "_read_treatments", lambda curated: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    assert js.standing_of("sc:2005_1_1_9_EN") is None                    # the database was locked at start
    assert js.standing_of("sc:2010_1_1_9_EN")["action"] == "hide"        # the other sources still work
    monkeypatch.setattr(js, "_read_treatments", real)
    assert js.standing_of("sc:2005_1_1_9_EN") is None                    # not before RETRY_AFTER
    monkeypatch.setattr(js, "RETRY_AFTER", 0)
    assert js.standing_of("sc:2005_1_1_9_EN")["source"] == "later judgments"


def test_analysis_works_without_the_helpers(analysis_mod, monkeypatch):
    analysis = analysis_mod

    class Broken:
        @staticmethod
        def now_is(*a):
            raise RuntimeError("boom")

        @staticmethod
        def mapped_in(*a):
            raise RuntimeError("boom")

    monkeypatch.setattr(analysis, "_section_map", Broken)
    assert analysis.now_is("Indian Penal Code, 1860", "420") is None and analysis.mapped_in("section 420 IPC") == []


def test_standing_helper_never_raises(monkeypatch):
    analysis = pytest.importorskip("analysis")
    monkeypatch.setattr(analysis, "judgment_standing", None)
    assert analysis.standing("2017_9_529_543_EN.pdf") is None

    class Broken:
        @staticmethod
        def case_id_of(*a):
            raise RuntimeError("boom")

    monkeypatch.setattr(analysis, "judgment_standing", Broken)
    assert analysis.standing("2017_9_529_543_EN.pdf") is None

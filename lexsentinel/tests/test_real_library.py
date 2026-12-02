"""Regression set: examples checked by hand against the real library (2026-12-01).

Each row was looked up by a person; the expected result is what is TRUE, not what the code happened to say.
A row marked `known_weakness` documents an error the rules cannot fix yet: it must not silently change.

Runs only against the real library, read-only, after `python -m lexsentinel run`:
    set LEXSENTINEL_REAL=1
    "C:/RAG System/.venv/Scripts/python.exe" -B -m pytest lexsentinel/tests/test_real_library.py -q -p no:cacheprovider
"""
import os
import sqlite3

import pytest

from lexsentinel import config

pytestmark = pytest.mark.skipif(os.environ.get("LEXSENTINEL_REAL") != "1", reason="needs the real library: set LEXSENTINEL_REAL=1")

# (what, form key pattern, expected status, expected library document or None, note)
CASES = [
    # judgments the library holds, matched by hand-checked citations
    ("Tehal Singh (2002) 2 SCC 7", "case|scc|2002|2||7|%", "available", "sc:2002_1_27_36_EN", ""),
    ("LIC v. Anuradha", "case|scr|2004|3|629|%", "available", "sc:2004_3_629_639_EN", ""),
    ("K. Prabhakaran v. P. Jayarajan, AIR 2005 SC 688", "case|air|2005|SC|688|%", "available", "sc:2005_1_296_333_EN", ""),
    ("Bollepanda P. Poonacha, 2008 (4) SCR 1011", "case|scr|2008|4|1011|%", "available", "sc:2008_4_1011_1019_EN", ""),
    ("Anmol v. Union of India, 2025 INSC 256 (citation shared with another judgment)", "case|insc|2025|256|%ANMOL%",
     "available", "sc:2025_2_1142_1173_EN", "fixed 2026-12-01: neutral citation shared by two judgments"),
    ("Rayavarapu Punnayya (1976) 4 SCC 382", "case|scc|1976|4||382|%", "available", "sc:1977_1_601_615_EN",
     "fixed 2026-12-01: garbled first spelling"),
    # judgments the library really does not hold (searched by hand)
    ("Virendra Pal Singh (1980) 4 SCC 109", "case|scc|1980|4||109|%", "potentially_missing", None, ""),
    ("Subhra Mukherjee 2000 (3) SCC 312", "case|scc|2000|3||312|%", "potentially_missing", None, ""),
    ("CIT v. Surya Herbal (2011) 15 SCC 482", "case|scc|2011|15||482|%", "potentially_missing", None, ""),
    ("Kerala SRTC v. Susamma Thomas (1994) 2 SCC 176", "case|scc|1994|2||176|%", "potentially_missing", None, ""),
    # held, but reported years after the decision: a person must confirm, never "missing"
    ("Rain Calcining (2021) 13 SCC 674", "case|scc|2021|13||674|%", "ambiguous", None, "fixed 2026-12-01"),
    # Acts
    ("Bombay Re-organisation Act, 1960", "act|bombay re organisation act|1960", "available", None, "fixed 2026-12-01: hyphen"),
    ("Industrial Disputes Act, 1947", "act|industrial disputes act|1947", "potentially_missing", None, "a real gap"),
    ("Indian Evidence Act, 1872", "act|indian evidence act|1872", "potentially_missing", None, "a real gap: repealed 2024"),
    ("Indian Penal Code, 1860", "act|indian penal code|1860", "available", None, "added 2026-12-01"),
    ("Section 302 IPC", "sec|indian penal code|1860|302", "available", None, ""),
    ("Section 34 IPC", "sec|indian penal code|1860|34", "available", None, "fixed 2026-12-01: parser footnote mark"),
]


@pytest.fixture(scope="module")
def db():
    connection = sqlite3.connect(f"{config.Paths().judgments_db.resolve().as_uri()}?mode=ro", uri=True)
    yield connection
    connection.close()


@pytest.mark.parametrize("what,like,status,doc,note", CASES, ids=[c[0][:40] for c in CASES])
def test_verified_example(db, what, like, status, doc, note):
    rows = db.execute("SELECT m.status, a.library_doc FROM lexsentinel_mentions m LEFT JOIN lexsentinel_authorities a "
                      "USING(authority_id) WHERE m.form_key LIKE ? AND m.status != 'self'", (like,)).fetchall()
    assert rows, f"{what}: no such reference found in the library any more"
    statuses = {r[0] for r in rows}
    assert statuses == {status}, f"{what}: expected {status}, got {statuses}"
    if doc:
        assert {r[1] for r in rows} == {doc}


# point-in-time law (milestone 4): (law, section, date) -> (act that applied, its section)
LAW_AT = [
    ("IPC", "302", "2020-03-15", "The Indian Penal Code, 1860", "302"),
    ("IPC", "302", "2025-01-10", "The Bharatiya Nyaya Sanhita, 2023", "103"),
    ("CrPC", "438", "2023-05-01", "The Code of Criminal Procedure, 1973", "438"),
    ("CrPC", "438", "2024-08-01", "The Bharatiya Nagarik Suraksha Sanhita, 2023", "482"),
    ("Indian Evidence Act", "65B", "2025-02-01", "The Bharatiya Sakshya Adhiniyam, 2023", "63"),
    # milestone 5: the repeal list in s.104 of the Industrial Relations Code and its commencement footnote (S.O. 5320(E))
    ("Industrial Disputes Act, 1947", None, "2025-12-01", "The Industrial Relations Code, 2020", None),
    ("Industrial Disputes Act, 1947", "2A", "2024-12-01", "Industrial Disputes Act, 1947", "2A"),
]


@pytest.mark.parametrize("law,section,day,act,applies", LAW_AT, ids=[f"{c[0]} {c[1]} {c[2]}" for c in LAW_AT])
def test_which_law_applied(law, section, day, act, applies):
    from lexsentinel import timemachine
    found = timemachine.law_at(law, section, day)
    assert found["applies"]["act"] == act and found["applies"]["section"] == applies


# well-known overrulings that must raise an alert (a person still decides)
@pytest.mark.parametrize("case_id", ["sc:1967_2_762_948_EN", "sc:2014_1_783_795_EN", "sc:2010_15_201_274_EN",
                                     "sc:S_1976_1_172_477_EN", "sc:S_1985_1_741_749_EN"],
                         ids=["Golak Nath", "Pune Municipal Corpn v Harakchand", "Siddharam Mhetre",
                              "ADM Jabalpur (missed until milestone 5)", "Sowmithri Vishnu (Supp. SCR)"])
def test_known_overrulings_are_alerted(db, case_id):
    from lexsentinel import immune, store
    connection = store.open_db(config.Paths())
    try:
        alerted = {a["library_doc"]: a for a in immune.alerts(connection, top=100_000)}
    finally:
        connection.close()
    assert alerted[case_id]["level"] in ("strong", "single judgment") and alerted[case_id]["decision"] is None


def test_every_known_overruled_judgment_raises_an_alert(db):
    """All 46 judgments in judgments_aws/index/overruled.json (43 before milestone 5)."""
    import json
    from lexsentinel import immune, store
    known = json.loads(config.Paths().judgments_db.with_name("overruled.json").read_text(encoding="utf-8"))
    connection = store.open_db(config.Paths())
    try:
        found = immune.check_against(connection, list(known))
    finally:
        connection.close()
    assert found["alerted"] == found["known"] == len(known), found.get("missed")


# dated texts of an Act (milestone 5): the Disaster Management Act, 2005 as on 2023-10-31 and as on 2026-05-15
@pytest.mark.parametrize("section,day,as_on,present,contains", [
    ("2", "2024-06-01", "2023-10-31", True, None),
    ("2", "2025-04-08", "2023-10-31", True, None),                  # the day before Act 10 of 2025 took effect
    ("2", "2025-06-01", "2026-05-15", True, "disaster database"),
    ("8A", "2024-06-01", "2023-10-31", False, None),                # inserted with effect from 2025-04-09
    ("8A", "2025-06-01", "2026-05-15", True, "National Crisis Management Committee"),
], ids=["s.2 in 2024", "s.2 the day before", "s.2 after", "s.8A before it existed", "s.8A after"])
def test_a_sections_words_on_a_date(section, day, as_on, present, contains):
    from lexsentinel import versions
    found = versions.text_at("The Disaster Management Act, 2005", section, day)
    assert found["exact_on_date"] and found["applies"]["text_as_on"] == as_on
    assert bool(found["applies"]["section"]) is present
    if contains:
        assert contains in found["applies"]["section"]["text"]
    elif present:
        assert "disaster database" not in found["applies"]["section"]["text"]     # the 2023 words, not the 2025 ones

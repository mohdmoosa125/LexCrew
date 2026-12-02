"""Dated versions of an Act's text (the Time Machine): official copies only, printed dates only, never replaced, and a
section's words are given for a date only when no amendment took effect in between."""
import csv
import json
import sqlite3

import pytest

from lexsentinel import collection, store, versions
from lexsentinel.collection import NotAllowed

from .test_safety import make_pdf

OFFICIAL = "https://legislative.gov.in/static/uploads/2023/flood-relief-act.pdf"
TITLE = "The Flood Relief Act, 2005"

OLD = """THE FLOOD RELIEF ACT, 2005
(No. 53 of 2005)
(As on 31st October, 2023)
[23rd December, 2005.]
An Act to provide for relief from floods.
BE it enacted by Parliament in the Fifty-sixth Year of the Republic of India as follows:-
CHAPTER I
PRELIMINARY
Short title.
1. This Act may be called the Flood Relief Act, 2005.
Definitions.
2. In this Act,
(a) "flood" means an overflow of water;
(b) "relief" means help given after a flood.
CHAPTER II
THE AUTHORITY
Constitution of
the Authority
3. There shall be a Flood Relief Authority.
"""

NEW = """The Flood Relief Act, 2005
ACT NO. 53 OF 2005
[As on the 15th May, 2026]
BE it enacted by Parliament in the Fifty-sixth Year of the Republic of India as follows:-
1. Short title.-This Act may be called the Flood Relief Act, 2005.
2. Definitions.-In this Act, (a) "flood" means an overflow of water; 1[(aa) "flood database" means a record of floods;]
(b) "relief" means 2[help and recovery] given after a flood.
3. Constitution of the Authority.-There shall be a Flood Relief Authority.
3[3A. Flood Committee.-There shall be a Flood Committee.]
1. Ins. by Act 10 of 2025, s. 2 (w.e.f. 9-4-2025).
2. Subs. by Act 37 of 2025, s. 3, for "help" (w.e.f. 20-12-2025).
3. Ins. by Act 10 of 2025, s. 3 (w.e.f. 9-4-2025).
"""


@pytest.fixture
def flood(paths, tmp_path):
    """The library holds the 2026 copy (India Code style, with amendment footnotes); an archive holds the 2023 copy."""
    library_copy = make_pdf(paths.corpus_dir / "The_Flood_Relief_Act,_2005_EN.pdf", NEW)
    digest = collection.sha256(library_copy)
    with open(paths.acts_dir / "documents" / "documents.jsonl", "a", encoding="utf-8") as docs:
        docs.write(json.dumps({"source_file": library_copy.name, "sha256": digest, "document_type": "act", "act_title": TITLE,
                               "act_year": 2005, "status": "ok", "classification_evidence": {"as_on": "2026-05-15"}}) + "\n")
    (paths.acts_dir / "provisions").mkdir()
    sections = [("1", "Short title", "1. Short title.-This Act may be called the Flood Relief Act, 2005."),
                ("2", "Definitions", '2. Definitions.-In this Act, (a) "flood" means an overflow of water; [(aa) "flood database" '
                                     'means a record of floods;] (b) "relief" means [help and recovery] given after a flood.'),
                ("3", "Constitution of the Authority", "3. Constitution of the Authority.-There shall be a Flood Relief Authority."),
                ("3A", "Flood Committee", "[3A. Flood Committee.-There shall be a Flood Committee.]")]
    with open(paths.acts_dir / "provisions" / "provisions.jsonl", "w", encoding="utf-8") as out:
        for number, heading, text in sections:
            out.write(json.dumps({"source_file": library_copy.name, "section_no": number, "section_heading": heading,
                                  "page_start": 1, "page_end": 1, "text": text}) + "\n")
    archive = tmp_path / "archive"
    (archive / "2 Central Acts").mkdir(parents=True)
    old_copy = make_pdf(archive / "2 Central Acts" / "the-flood-relief-act-2005__1.pdf", OLD)
    with open(archive / "INDEX.csv", "w", encoding="utf-8", newline="") as index:
        w = csv.writer(index)
        w.writerow(["field", "title", "act_year", "source", "pdf_url", "file", "sha256"])
        w.writerow(["2 Central Acts", TITLE, "2005", "legislative.gov.in", OFFICIAL, "2 Central Acts\\the-flood-relief-act-2005__1.pdf",
                    collection.sha256(old_copy)])
    return paths, library_copy, old_copy


def test_the_margin_layout_is_read_section_by_section():
    pages = [(1, "BE it enacted by Parliament as follows:-\nCHAPTER I\nPRELIMINARY\nShort title, extent\nand\ncommencement.\n1.\n"
                 "(1) This Act may be called the X Act.\nDefinitions.\n2. In this Act,\n(a) \"x\" means y;\nCHAPTER II\nTHE BOARD\n"
                 "Constitution of\nsub-committees\n3.\n(1) The Board may form committees.\nTHE FIRST SCHEDULE\n1. Items.")]
    one, two, three = (versions.find_section(pages, n) for n in ("1", "2", "3"))
    assert one["heading"] == "Short title, extent and commencement." and "called the X Act" in one["text"]
    assert two["heading"] == "Definitions." and two["text"].endswith('(a) "x" means y;')       # no chapter title, no next heading
    assert three["heading"] == "Constitution of sub-committees" and "SCHEDULE" not in three["text"]
    assert versions.find_section(pages, "3A") is None


def test_a_version_needs_a_printed_date_an_official_source_and_a_person(flood, tmp_path):
    paths, library_copy, old_copy = flood
    undated = make_pdf(tmp_path / "undated.pdf", OLD.replace("(As on 31st October, 2023)\n", ""))
    with pytest.raises(NotAllowed, match="does not guess"):
        versions.register(paths, undated, TITLE, "Asha", OFFICIAL)
    with pytest.raises(NotAllowed, match="not on the official list"):
        versions.register(paths, old_copy, TITLE, "Asha", "https://www.indiankanoon.org/doc/1/")
    with pytest.raises(NotAllowed, match="does not identify itself"):
        versions.register(paths, old_copy, "The Drought Relief Act, 2005", "Asha", OFFICIAL)
    other = make_pdf(tmp_path / "archive" / "2 Central Acts" / "the-flood-relief-act-2005__1.pdf", OLD + "\nchanged")
    with pytest.raises(NotAllowed, match="different sha256"):                                 # not the file that was downloaded
        versions.register(paths, other, TITLE, "Asha", OFFICIAL)


def test_versions_are_kept_exactly_as_registered(flood):
    paths, library_copy, old_copy = flood
    done = versions.register(paths, library_copy, TITLE, "lexsentinel")                       # the library's own copy
    assert done["source_class"] == "library" and done["text_as_on"] == "2026-05-15" and done["amendment_events_added"] == 3
    with pytest.raises(sqlite3.DatabaseError, match="already registered"):
        versions.register(paths, library_copy, TITLE, "lexsentinel")
    db = store.open_db(paths)
    for change in ("UPDATE lexsentinel_act_versions SET text_as_on='1999-01-01'", "DELETE FROM lexsentinel_act_versions",
                   "DROP TABLE lexsentinel_act_versions", "DROP TRIGGER lexsentinel_act_versions_no_update",
                   "INSERT OR REPLACE INTO lexsentinel_act_versions SELECT * FROM lexsentinel_act_versions"):
        with pytest.raises(sqlite3.DatabaseError):
            db.execute(change)
    amended = db.execute("SELECT on_date, other_title FROM lexsentinel_law_events WHERE event='amended' ORDER BY on_date").fetchall()
    assert [tuple(r) for r in amended][0] == ("2025-04-09", "Act 10 of 2025") and amended[-1][0] == "2025-12-20"
    db.close()


def test_a_sections_words_on_a_date_come_from_the_version_that_is_exact_then(flood):
    paths, library_copy, old_copy = flood
    versions.register(paths, old_copy, TITLE, "Asha", OFFICIAL)
    versions.register(paths, library_copy, TITLE, "lexsentinel")
    before = versions.text_at(TITLE, "2", "2024-06-01", paths)
    assert before["exact_on_date"] and before["applies"]["text_as_on"] == "2023-10-31"
    assert before["applies"]["confirmed_by_person"] is None and any("not yet been confirmed" in n for n in before["notes"])
    with pytest.raises(NotAllowed, match="must be done by a person"):                         # a model cannot confirm it
        versions.confirm(paths, before["applies"]["version"], "ai:qwen2.5")
    versions.confirm(paths, before["applies"]["version"], "Asha", "compared with the printed edition")
    assert versions.text_at(TITLE, "2", "2024-06-01", paths)["applies"]["confirmed_by_person"] == "Asha"
    assert "flood database" not in before["applies"]["section"]["text"] and before["applies"]["source"] == OFFICIAL
    after = versions.text_at(TITLE, "2", "2026-01-01", paths)
    assert after["exact_on_date"] and after["applies"]["text_as_on"] == "2026-05-15"
    assert "flood database" in after["applies"]["section"]["text"]
    between = versions.text_at(TITLE, "2", "2025-06-01", paths)                               # one change in, one not yet
    assert not between["exact_on_date"] and between["applies"] is None
    assert "does not assemble" in between["notes"][0]
    missing = versions.text_at(TITLE, "3A", "2024-06-01", paths)
    assert missing["exact_on_date"] and missing["applies"]["section"] is None
    assert "inserted by Act 10 of 2025 with effect from 2025-04-09" in missing["notes"][-1]
    # every amendment printed on a section's pages counts (cautious: here the whole Act is one page, so the December
    # 2025 change also holds back s.3A in June 2025); after both changes the 2026 copy is exact
    assert versions.text_at(TITLE, "3A", "2025-06-01", paths)["applies"] is None
    assert versions.text_at(TITLE, "3A", "2026-01-01", paths)["applies"]["section"]["heading"] == "Flood Committee"


def test_a_changed_file_is_never_shown_as_that_version(flood):
    paths, library_copy, old_copy = flood
    versions.register(paths, old_copy, TITLE, "Asha", OFFICIAL)
    versions.register(paths, library_copy, TITLE, "lexsentinel")
    make_pdf(old_copy, OLD.replace("an overflow of water", "a flood"))                       # the file is replaced later
    answer = versions.text_at(TITLE, "2", "2024-06-01", paths)
    old = [v for v in answer["other_versions"] if v["text_as_on"] == "2023-10-31"][0]
    assert old["available"] is False and not answer["exact_on_date"]                          # nothing else is substituted

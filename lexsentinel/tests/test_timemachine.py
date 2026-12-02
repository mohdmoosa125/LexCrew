"""The Time Machine: events from the library's own text; which law applied on a date; nothing overwritten."""
import json
import sqlite3

import pytest
from legal_rag.shared.models import Chunk

from lexsentinel import store, timemachine

from .conftest import HASH


@pytest.fixture
def codes(paths, tmp_path, monkeypatch):
    """Add the IPC and the BNS (with its real commencement and repeal wording) to the tiny library."""
    listing = paths.acts_dir / "documents" / "documents.jsonl"
    chunks = paths.acts_dir / "chunks" / HASH / "chunks.jsonl"
    acts = [("IPC.pdf", "The Indian Penal Code, 1860", 1860, [("1", "1. Title and extent of operation of the Code."),
                                                              ("302", "302. Punishment for murder.")]),
            ("BNS.pdf", "The Bharatiya Nyaya Sanhita, 2023", 2023,
             [("1", "1. Short title, commencement and application.—(2) It shall come into force on such date as the Central "
                    "Government may, by notification in the Official Gazette, appoint."),
              ("103", "103. Punishment for murder."),
              ("358", "358. Repeal and savings.—(1) The Indian Penal Code (45 of 1860) is hereby repealed. (2) Notwithstanding "
                      "such repeal, it shall not affect anything done under the Code so repealed.")])]
    with open(listing, "a", encoding="utf-8") as docs, open(chunks, "a", encoding="utf-8") as out:
        for file, title, year, sections in acts:
            docs.write(json.dumps({"source_file": file, "sha256": f"sha-{file}", "document_type": "act", "act_title": title,
                                   "act_year": year, "status": "ok"}) + "\n")
            for n, (section, text) in enumerate(sections):
                out.write(Chunk(chunk_id=f"{file}::{n}", source_file=file, document_type="act", act_title=title, act_year=year,
                                section_no=section, provision_path=f"{title} > S. {section}", page_start=1, page_end=1,
                                heading_context=title, schema_version="1.0.0", chunker_hash=HASH, text=text).model_dump_json() + "\n")
    mapping = tmp_path / "mapping.csv"
    mapping.write_text("pair,from_act,from_section,from_heading,to_act,to_section,to_heading,relation,confidence_score,from_url,to_url\n"
                       "ipc-bns,ipc,302,Punishment for murder,bns,103,Punishment for murder,near-identical,0.9,,\n", encoding="utf-8")
    monkeypatch.setattr(timemachine, "MAPPING", mapping)
    return paths


def test_events_come_from_the_library_text_and_recorded_facts(codes):
    counts = timemachine.build(codes)
    assert counts["repealed_by"] == 1 and counts["section_map"] == 1
    db = store.open_db(codes)
    repeal = db.execute("SELECT act_title, other_title, as_printed, evidence, source FROM lexsentinel_law_events "
                        "WHERE event='repealed_by'").fetchone()
    assert repeal[0] == "Indian Penal Code, 1860" and repeal[1] == "The Bharatiya Nyaya Sanhita, 2023"
    assert "hereby repealed" in repeal[2] and json.loads(repeal[3])["savings_clause"] is True and repeal[4].endswith("s.358")
    by_notification = db.execute("SELECT on_date, as_printed FROM lexsentinel_law_events WHERE event='commenced' AND source LIKE 'library:%'").fetchone()
    assert by_notification[0] is None and "by notification" in by_notification[1]        # never guessed
    fact = db.execute("SELECT on_date, source FROM lexsentinel_law_events WHERE event='commenced' AND source LIKE 'fact:%' "
                      "AND act_title LIKE '%Nyaya%'").fetchone()
    assert fact[0] == "2024-07-01" and "to be confirmed" in fact[1]
    db.close()


def test_which_law_applied_on_a_date(codes):
    timemachine.build(codes)
    before = timemachine.law_at("IPC", "302", "2020-03-15", codes)
    assert before["applies"] == {"act": "The Indian Penal Code, 1860", "held_by_library": True, "section": "302"}
    assert any("only from 2024-07-01" in n for n in before["notes"])
    after = timemachine.law_at("Indian Penal Code", "302", "2025-01-10", codes)
    assert after["applies"] == {"act": "The Bharatiya Nyaya Sanhita, 2023", "held_by_library": True, "section": "103"}
    assert after["section_map"]["relation"] == "near-identical"
    assert any("savings clause" in n for n in after["notes"])                   # old matters may still be under the IPC


def test_history_of_the_law_is_never_overwritten(codes):
    timemachine.build(codes)
    again = timemachine.build(codes)                                            # nothing new: nothing added
    assert sum(v for k, v in again.items()) == 0
    db = store.open_db(codes)
    for change in ("UPDATE lexsentinel_law_events SET on_date='1999-01-01'", "DELETE FROM lexsentinel_law_events",
                   "DROP TABLE lexsentinel_law_events", "DROP TRIGGER lexsentinel_law_events_no_delete"):
        with pytest.raises(sqlite3.DatabaseError):
            db.execute(change)
    db.close()

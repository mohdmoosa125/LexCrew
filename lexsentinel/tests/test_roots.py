"""The Roots MVP end to end on a tiny library: read, decide, queue, report. And the promises about storage."""
import hashlib
import json
import sqlite3

import pytest

from lexsentinel import corpus, report, resolve, scan, store, team

from .conftest import BACHAN, CITING, OLD_DOC, PUNNAYYA, UDE, add_case


def run(paths, **options):
    return team.run(paths, workers=1, **options)


def mention(db, doc, like):
    rows = db.execute("SELECT status, authority_id FROM lexsentinel_mentions WHERE doc_id=? AND form_key LIKE ?",
                      (doc, like if "%" in like else like + "%")).fetchall()
    assert len(rows) == 1, f"{len(rows)} references like {like} in {doc}"
    return rows[0]["status"], rows[0]["authority_id"]


def library_content(paths):
    """A fingerprint of every table the library owned before LexSentinel came along."""
    db = sqlite3.connect(paths.judgments_db)
    digest = hashlib.sha256()
    for table in ("cases", "chunks", "bundles"):
        for row in db.execute(f"SELECT * FROM {table} ORDER BY 1"):
            digest.update(repr(row).encode())
    digest.update(repr(db.execute("SELECT name, sql FROM sqlite_master WHERE tbl_name NOT LIKE 'lexsentinel_%' ORDER BY name").fetchall()).encode())
    db.close()
    return digest.hexdigest()


def test_reader_lists_the_library_by_its_own_ids_and_survives_damage(paths):
    acts, judgments, old = corpus.stores(paths)
    assert {d.doc_id for d in acts.documents()} == {"act:Limitation_Act_1963_EN.pdf", "act:Companies_Act_2013_EN.pdf",
                                                       "act:Commercial_Courts_Act_2015_EN.pdf",
                                                       "act:The_Motor_Vehicles_Act,_1988_EN.pdf",
                                                       "act:The_Bankers'_Books_Evidence_Act,_1891_EN.pdf"}
    assert CITING in {d.doc_id for d in judgments.documents()}
    assert [d.doc_id for d in old.documents()] == ["2019 INSC 800", "2026 INSC 7"]        # the damaged line is skipped ...
    assert old.problems and "damaged" in old.problems[0][2]                              # ... and reported
    assert acts.sections()["The Limitation Act, 1963"] == {"3", "5"}
    with pytest.raises(sqlite3.OperationalError):                                         # the reader cannot write
        judgments.connect().execute("DELETE FROM cases")


def test_every_reference_gets_the_right_result(paths):
    state = run(paths)
    db = store.open_db(paths)
    assert mention(db, CITING, "case|scc|1980|2||684") == ("available", BACHAN)           # both names + year
    assert mention(db, CITING, "case|scc|2019|17||301") == ("available", UDE)             # report in a footnote
    assert mention(db, CITING, "case|scc|2004|7||528")[0] == "potentially_missing"
    assert mention(db, CITING, "case|air|1967|ALL|334")[0] == "unsupported"               # High Court: outside by choice
    assert mention(db, CITING, "case|scc|1999|5||77")[0] == "unresolved"                  # a report with no names
    assert mention(db, CITING, "case|scc|1995|3||10")[0] == "ambiguous"                   # two library judgments fit
    assert mention(db, CITING, "case|scc|1996|2||384")[0] == "ambiguous"                  # Gurmeet / Gurmit: looks like
    assert mention(db, CITING, "sec|limitation act|1963|5")[0] == "available"
    status, authority = mention(db, CITING, "sec|limitation act|1963|99")
    assert status == "potentially_missing" and authority.startswith("prov|")
    status, penal_code = mention(db, CITING, "sec|indian penal code%302")                 # the Act itself is not held
    assert status == "potentially_missing"
    assert mention(db, UDE, "sec|ipc%306") == ("potentially_missing", penal_code)         # "IPC" is the same Act, not a second one
    # one garbled spelling does not decide the matter: another document spells the same report properly
    assert mention(db, CITING, "case|scc|1976|4||382") == ("available", PUNNAYYA)
    assert mention(db, UDE, "case|scc|1976|4||382") == ("available", PUNNAYYA)
    # the library gives two different judgments the neutral citation 2025 INSC 256: the names pick the right one
    assert mention(db, CITING, "case|insc|2025|256") == ("available", "sc:2025_2_1142_1173_EN")
    # a report printed two years after the decision is a near match for a person to confirm, never "missing"
    assert mention(db, CITING, "case|scc|2021|13||674")[0] == "ambiguous"
    assert mention(db, CITING, "case|scc|2001|3||99")[0] == "unresolved"
    # an Act cited by its former long title is the renamed Act the library holds
    assert mention(db, CITING, "sec|commercial courts commercial division%|12A")[0] == "available"                  # only a damaged name: cannot be checked
    # a law named by one document only, and the cut-off tail of a longer name, are not called missing
    assert mention(db, CITING, "act|kerala fisheries act|1955")[0] == "unresolved"
    assert mention(db, CITING, "act|disputes act|1947")[0] == "unresolved"
    assert mention(db, CITING, "act|industrial disputes act|1947")[0] == "potentially_missing"
    assert mention(db, CITING, "art|21") == ("potentially_missing", "const|india")
    assert mention(db, CITING, "rule|central civil services%")[0] == "potentially_missing"
    assert mention(db, CITING, "notif|so|1234|2019")[0] == "potentially_missing"
    assert mention(db, BACHAN, "case|ny|%")[0] == "self"                                  # its own title is not a citation
    assert mention(db, "2026 INSC 7", "case|insc|2019|800") == ("available", UDE)         # neutral citation, first copy
    # an Act cannot be cited before it was passed: "the Companies Act" in 1970 is not the 2013 Act the library holds
    status, authority = mention(db, OLD_DOC, "sec|companies act||10")
    assert status == "potentially_missing" and "2013" not in authority.replace("before 2013", "")
    held = {r[0] for r in db.execute("SELECT library_doc FROM lexsentinel_authorities WHERE library_doc IS NOT NULL")}
    assert held <= {r[0] for r in db.execute("SELECT doc_id FROM lexsentinel_docs")}      # resolution uses existing ids
    text = report.text(state["summary"])
    assert "The Constitution of India" in text and "Kalyan Chandra Sarkar" in text
    assert db.execute("SELECT COUNT(*) FROM lexsentinel_docs WHERE duplicate_of IS NOT NULL").fetchone()[0] == 1
    db.close()


def test_the_queue_holds_gaps_with_evidence_and_only_real_gaps_are_collectable(paths):
    run(paths)
    db = store.open_db(paths)
    gap = db.execute("SELECT * FROM lexsentinel_gaps WHERE authority_id='scc|2004|7||528'").fetchone()
    assert gap["status"] == "potentially_missing" and gap["stage"] == "discovered" and gap["first_doc"] == CITING
    assert gap["original_citation"].startswith("Kalyan Chandra Sarkar") and gap["first_location"].startswith("piece ")
    assert json.loads(gap["evidence"])["examples"][0]["doc"] == CITING
    assert db.execute("SELECT stage FROM lexsentinel_gaps WHERE status='unsupported'").fetchone()[0] is None   # counted, not queued
    detail = report.gap_detail(db, gap["gap_id"], corpus.Lookup(paths))
    assert "Kalyan Chandra Sarkar" in detail["evidence"]["examples"][0]["text"]            # read from the library when asked
    assert detail["cited_by"][0]["title"].startswith("A LTD. v. B LTD.")
    tree = report.graph(db, CITING, lookup=corpus.Lookup(paths))
    assert any(n["id"] == BACHAN and n["status"] == "available" for n in tree["cites"])
    assert [r["doc_id"] for r in report.cited_by(db, UDE)] == ["2026 INSC 7", CITING]
    db.close()


def test_running_again_changes_nothing(paths):
    def snapshot():
        db = store.open_db(paths)
        rows = {t: db.execute(f"SELECT * FROM lexsentinel_{t} ORDER BY 1, 2").fetchall() for t in ("mentions", "forms", "authorities")}
        rows["gaps"] = db.execute("SELECT gap_id, status, state, stage, citing_docs FROM lexsentinel_gaps ORDER BY 1").fetchall()
        rows["history"] = db.execute("SELECT COUNT(*) FROM lexsentinel_history").fetchall()
        db.close()
        return {t: [tuple(r) for r in v] for t, v in rows.items()}

    run(paths)
    first = snapshot()
    again = run(paths)
    assert again["read"].get("read", 0) == 0                                              # nothing new to read
    assert snapshot() == first
    run(paths, force=True)                                                                # even when everything is read again
    forced = snapshot()
    assert forced["mentions"] == first["mentions"] and forced["gaps"] == first["gaps"] and forced["history"] == first["history"]


def test_library_is_left_exactly_as_it_was_and_no_other_store_appears(paths, tmp_path):
    before, files = library_content(paths), {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()}
    run(paths)
    run(paths, force=True)
    assert library_content(paths) == before                                               # cases, chunks, bundles untouched
    new = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()} - files
    new = {f for f in new if not f.startswith("data_v2/.lock")}                 # the library's own single-writer lock file
    assert new <= {"lexsentinel.log"}                                                     # no second database, no copies
    db = store.open_db(paths)
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'lexsentinel_%'").fetchall():
        columns = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        assert not columns & {"text", "context", "content", "body", "passage", "embedding", "vector"}, table
    assert db.execute("SELECT COUNT(*) FROM lexsentinel_authorities WHERE library_doc IS NOT NULL AND title IS NOT NULL").fetchone()[0] == 0
    for forbidden in ("UPDATE chunks SET data='x'", "DELETE FROM cases", "DROP TABLE chunks", "CREATE TABLE other(x)",
                      "ALTER TABLE cases ADD COLUMN x", "ATTACH DATABASE ':memory:' AS other", "PRAGMA journal_mode=DELETE",
                      "CREATE TRIGGER lexsentinel_t AFTER INSERT ON cases BEGIN SELECT 1; END",
                      "CREATE TRIGGER evil AFTER INSERT ON lexsentinel_gaps BEGIN DELETE FROM cases; END",
                      "CREATE TEMP TRIGGER evil2 AFTER INSERT ON lexsentinel_gaps BEGIN DELETE FROM cases; END",
                      "CREATE INDEX lexsentinel_i ON cases(case_id)", "DROP INDEX sqlite_autoindex_cases_1",
                      "ANALYZE", "REINDEX", "VACUUM", "CREATE VIEW v AS SELECT * FROM cases",
                      # found by the independent audit, 2026-12-01
                      "PRAGMA temp.writable_schema=ON", "PRAGMA writable_schema=ON",
                      "INSERT INTO sqlite_master VALUES('trigger','x','cases',0,'CREATE TRIGGER x AFTER INSERT ON cases BEGIN DELETE FROM cases; END')",
                      "UPDATE sqlite_master SET sql='x' WHERE name='cases'",
                      "CREATE TRIGGER lexsentinel_t AFTER INSERT ON lexsentinel_gaps BEGIN SELECT 1; END",
                      "DROP TRIGGER lexsentinel_history_no_delete", "DROP TABLE lexsentinel_history",
                      "ALTER TABLE lexsentinel_gaps RENAME TO not_ours",
                      "INSERT OR REPLACE INTO lexsentinel_history(id, at, entity, entity_id) VALUES(1, 'x', 'gap', 'x')",
                      "REPLACE INTO lexsentinel_history(id, at, entity, entity_id) VALUES(1, 'x', 'gap', 'x')"):
        with pytest.raises(sqlite3.DatabaseError):                                        # the connection itself refuses
            db.execute(forbidden)
    db.close()


def test_a_gap_closes_when_the_library_gets_the_document_and_history_is_kept(paths):
    run(paths)
    db = store.open_db(paths)
    gap = db.execute("SELECT gap_id FROM lexsentinel_gaps WHERE authority_id='scc|2004|7||528'").fetchone()[0]
    db.close()
    library = sqlite3.connect(paths.judgments_db)                                         # the library's own ingestion adds it
    add_case(library, "sc:2004_3_1_40_EN", "KALYAN CHANDRA SARKAR v. RAJESH RANJAN ALIAS PAPPU YADAV AND ANR.", "2004-03-12",
             None, "2004 INSC 150", ["Bail was refused."])
    library.commit()
    library.close()
    run(paths)
    db = store.open_db(paths)
    row = db.execute("SELECT state, closed_reason FROM lexsentinel_gaps WHERE gap_id=?", (gap,)).fetchone()
    assert row["state"] == "closed" and row["closed_reason"].startswith("now in the library (sc:2004_3_1_40_EN)")
    history = db.execute("SELECT field, old, new FROM lexsentinel_history WHERE entity='gap' AND entity_id=? ORDER BY id", (gap,)).fetchall()
    assert [tuple(h) for h in history] == [("status", None, "potentially_missing"), ("state", "open", "closed")]
    for change in ("UPDATE lexsentinel_history SET note='x'", "DELETE FROM lexsentinel_history"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            db.execute(change)
    db.close()


def test_an_unreadable_store_is_reported_and_nothing_is_called_missing_because_of_it(paths, tmp_path):
    run(paths)
    db = store.open_db(paths)
    before = db.execute("SELECT form_key, status FROM lexsentinel_mentions WHERE relation IN ('refers_to','cites_provision') ORDER BY 1").fetchall()
    db.close()
    (paths.acts_dir / "documents" / "documents.jsonl").rename(tmp_path / "moved.jsonl")       # the Acts store goes away
    counts = resolve.resolve(paths)
    assert counts["not_decided"] == ["acts"]
    db = store.open_db(paths)
    assert db.execute("SELECT form_key, status FROM lexsentinel_mentions WHERE relation IN ('refers_to','cites_provision') ORDER BY 1").fetchall() == before
    assert db.execute("SELECT COUNT(*) FROM lexsentinel_problems WHERE doc_id='acts'").fetchone()[0] == 1
    assert db.execute("SELECT state FROM lexsentinel_gaps WHERE authority_id='const|india'").fetchone()[0] == "open"
    db.close()
    paths.judgments_db.rename(tmp_path / "gone.db")
    with pytest.raises(store.NoLibrary):                                                  # it never creates a database
        scan.scan(paths, workers=1)
    assert not paths.judgments_db.exists()

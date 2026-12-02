"""The operations engine: a recorded, repeatable cycle that never overlaps, never loops, and never takes a human decision."""
import copy
import json

import pytest

from lexsentinel import collection, config, ops, store

from .test_egazette import AMENDING
from .test_safety import make_pdf

SOURCES = {"indiacode": {"hosts": ["indiacode.gov.in"], "automated_access_permitted": False, "why": "terms forbid automated access"},
           "wire": {"hosts": ["example.gov.in"], "automated_access_permitted": True, "scan_every_days": 0}}


@pytest.fixture
def engine(paths, tmp_path, monkeypatch):
    """The tiny library, one blocked source, one permitted source (its scan is scripted), one folder of Gazette PDFs."""
    folder = tmp_path / "gazettes"
    folder.mkdir()
    make_pdf(folder / "mv-amendment-2025.pdf", AMENDING)
    real = config.policy()
    monkeypatch.setattr(config, "policy", lambda: {**real, "sources": SOURCES})
    policy = copy.deepcopy(config.ops_policy())
    policy["local_gazette_folders"] = [str(folder)]
    policy["circuit_breaker"] = {"failures_to_open": 2, "cool_off_days": 7}
    e = ops.Engine(paths, policy, in_process=True)
    e.calls, e.wire_fails = [], False
    inner = e._command

    def command(args, timeout=None):
        e.calls.append(list(args))
        if args[:4] == ["eye", "scan", "--source", "wire"]:                 # no network in tests: the scan is scripted
            db = store.open_db(paths)
            with db:
                db.execute("INSERT INTO lexsentinel_source_scans(source, mode, started, finished, done_pages, outcome, counts) "
                           "VALUES('wire','live',?,?,?,?,?)", (store.now(), store.now(), '{"p": "1"}',
                                                               "refused" if e.wire_fails else "finished", '{"observed": 1}'))
            db.close()
            return (3, "the source did not answer") if e.wire_fails else (0, "ok")
        return inner(args, timeout)
    e._command = command
    return e


def rows(paths, sql, args=()):
    db = store.open_db(paths)
    try:
        return [tuple(r) for r in db.execute(sql, args)]
    finally:
        db.close()


def test_a_cycle_is_recorded_step_by_step_with_what_each_source_showed(engine):
    done = engine.run("maintain")
    assert done["outcome"] == "finished" and done["failed_steps"] == []
    steps = rows(engine.paths, "SELECT name, outcome FROM lexsentinel_ops_steps WHERE cycle_id=? ORDER BY step_id", (done["cycle"],))
    assert steps == [("library", "finished"), ("sources", "finished"), ("timeline", "finished"), ("findings", "finished")]
    seen = dict(rows(engine.paths, "SELECT source, change FROM lexsentinel_observations WHERE cycle_id=?", (done["cycle"],)))
    assert seen["indiacode"] == "blocked" and seen["wire"] == "first" and seen["library:acts"] == "first"
    assert [c for c in engine.calls if "indiacode" in c] == []                     # a blocked source is never fetched
    gazette = [s for s in seen if s.startswith("egazette:")][0]
    assert seen[gazette] == "first"
    fingerprint, provenance, ref = rows(engine.paths, "SELECT fingerprint, provenance, scan_ref FROM lexsentinel_observations "
                                                       "WHERE source=?", (gazette,))[0]
    assert len(fingerprint) == 64 and "1 PDF files" in provenance and ref                 # reproducible: which scan, which files
    found = dict(rows(engine.paths, "SELECT kind, COUNT(*) FROM lexsentinel_findings WHERE resolved_at IS NULL GROUP BY kind"))
    assert found.get("potential_amendment") == 1 and found.get("missing_law", 0) >= 1
    assert done["summary"]["new_findings"] == sum(found.values()) and done["summary"]["pending_decisions"] >= 1


def test_looking_again_changes_nothing(engine):
    first = engine.run("maintain")
    before = rows(engine.paths, "SELECT kind, key, first_seen, priority FROM lexsentinel_findings ORDER BY kind, key")
    scans = rows(engine.paths, "SELECT COUNT(*) FROM lexsentinel_source_scans WHERE source='egazette'")
    engine.calls.clear()
    second = engine.run("maintain")
    assert second["summary"]["new_findings"] == 0 and second["summary"]["resolved_findings"] == 0
    assert second["summary"]["open_findings"] == first["summary"]["open_findings"]
    assert rows(engine.paths, "SELECT kind, key, first_seen, priority FROM lexsentinel_findings ORDER BY kind, key") == before
    assert rows(engine.paths, "SELECT COUNT(*) FROM lexsentinel_source_scans WHERE source='egazette'") == scans   # folder unchanged: not re-read
    changes = dict(rows(engine.paths, "SELECT source, change FROM lexsentinel_observations WHERE cycle_id=?", (second["cycle"],)))
    assert changes["library:acts"] == "unchanged" and changes["library:judgments"] == "unchanged"
    assert all(v in ("unchanged", "blocked") for v in changes.values()), changes


def test_a_finding_that_a_person_settles_is_resolved_at_the_next_look(engine):
    engine.run("maintain")
    db = store.open_db(engine.paths)
    with db:
        db.execute("UPDATE lexsentinel_source_items SET review='confirmed' WHERE source='egazette'")
    db.close()
    again = engine.run("maintain")
    assert again["summary"]["resolved_findings"] == 1
    assert rows(engine.paths, "SELECT COUNT(*) FROM lexsentinel_findings WHERE kind='potential_amendment' AND resolved_at IS NOT NULL") == [(1,)]


def test_two_cycles_never_overlap(engine):
    with ops.OpsLock(engine.paths, "another cycle"):
        with pytest.raises(store.Busy, match="already running"):
            engine.run("maintain")
        assert ops.tick(engine.paths, engine.policy, in_process=True)["did"] == "nothing"
    assert engine.run("maintain")["outcome"] == "finished"                         # the lock is free again


def test_a_source_that_keeps_failing_is_switched_off_and_reported(engine):
    engine.wire_fails = True
    engine.run("observe")
    engine.run("observe")                                                          # second failure in a row: switched off
    assert rows(engine.paths, "SELECT state, failures FROM lexsentinel_circuit WHERE name='source:wire'") == [("open", 2)]
    engine.calls.clear()
    third = engine.run("maintain")
    assert [c for c in engine.calls if "wire" in c] == []                           # not tried again during the cool-off
    assert "switched off" in third["steps"]["sources"]["wire"]
    assert rows(engine.paths, "SELECT needs FROM lexsentinel_findings WHERE kind='source_failure' AND resolved_at IS NULL") == \
        [("a person looks at why it keeps failing",)]
    engine.wire_fails = False                                                      # after the cool-off it is tried once more
    db = store.open_db(engine.paths)
    with db:
        db.execute("UPDATE lexsentinel_circuit SET opened_at='2020-01-01T00:00:00' WHERE name='source:wire'")
    db.close()
    engine.run("observe")
    assert rows(engine.paths, "SELECT state, failures FROM lexsentinel_circuit WHERE name='source:wire'") == [("closed", 0)]


def test_a_cycle_interrupted_by_a_restart_is_resumed_once(engine, monkeypatch):
    db = store.open_db(engine.paths)
    with db:                                                                       # a cycle that died after its first step
        cycle = db.execute("INSERT INTO lexsentinel_ops_cycles(mode, trigger, started) VALUES('maintain','schedule',?)",
                           (store.now(),)).lastrowid
        db.execute("INSERT INTO lexsentinel_ops_steps(cycle_id, name, started, finished, outcome, attempts) VALUES(?,?,?,?,?,1)",
                   (cycle, "library", store.now(), store.now(), "finished"))
        db.execute("INSERT INTO lexsentinel_ops_steps(cycle_id, name, started, attempts) VALUES(?,?,?,1)", (cycle, "sources", store.now()))
    db.close()
    monkeypatch.setattr(ops, "Engine", lambda paths=None, policy=None, in_process=False: engine)
    done = ops.tick(engine.paths, engine.policy, in_process=True)
    assert done["did"] == f"resumed cycle {cycle}" and done["steps"]["library"] == "done before the restart"
    assert ["scan"] not in engine.calls                                             # the finished step was not repeated
    assert rows(engine.paths, "SELECT outcome FROM lexsentinel_ops_cycles WHERE cycle_id=?", (cycle,)) == [("finished",)]
    db = store.open_db(engine.paths)
    with db:
        db.execute("UPDATE lexsentinel_ops_cycles SET outcome='interrupted' WHERE cycle_id=?", (cycle,))
    db.close()
    assert not ops.tick(engine.paths, engine.policy, in_process=True)["did"].startswith("resumed")   # never in a loop


def test_tick_starts_only_what_is_due(engine, monkeypatch):
    monkeypatch.setattr(ops, "Engine", lambda paths=None, policy=None, in_process=False: engine)
    ran = []
    monkeypatch.setattr(engine, "run", lambda mode, trigger="manual", resume=None, **k: ran.append(mode) or
                        {"cycle": 1, "mode": mode, "outcome": "finished", "failed_steps": [], "summary": {}, "steps": {}})
    assert ops.tick(engine.paths, engine.policy, in_process=True)["did"].startswith("cycle") and ran == ["cycle"]
    db = store.open_db(engine.paths)
    with db:
        db.execute("INSERT INTO lexsentinel_ops_cycles(mode, trigger, started, finished, outcome) VALUES('cycle','schedule',?,?,'finished')",
                   (store.now(), store.now()))
    db.close()
    assert ops.tick(engine.paths, engine.policy, in_process=True)["did"] == "nothing"   # observed and tested just now


def test_the_engine_takes_no_human_decision(engine, tmp_path):
    db = store.open_db(engine.paths)
    gap = db.execute("SELECT gap_id FROM lexsentinel_gaps LIMIT 1").fetchone()
    db.close()
    engine.run("maintain")
    db = store.open_db(engine.paths)
    gap = db.execute("SELECT gap_id FROM lexsentinel_gaps WHERE status='potentially_missing' AND state='open' LIMIT 1").fetchone()[0]
    item = collection.add_source(db, gap, "https://www.sci.gov.in/x.pdf", "Asha")
    collection.advance(db, item, "retrieved", "Asha", file=make_pdf(tmp_path / "x.pdf", "A judgment."))
    db.close()
    engine.run("maintain")
    engine.run("maintain")
    assert rows(engine.paths, "SELECT stage, verified_by, ticket_id, approved_by FROM lexsentinel_collection") == [("retrieved", None, None, None)]
    assert rows(engine.paths, "SELECT COUNT(*) FROM lexsentinel_precedent_status") == [(0,)]
    assert rows(engine.paths, "SELECT review FROM lexsentinel_source_items WHERE source='egazette'") == [("pending",)]
    waiting = rows(engine.paths, "SELECT needs FROM lexsentinel_findings WHERE kind='pending_decision' AND resolved_at IS NULL")
    assert waiting == [("A PERSON signs it as verified (after the Verifier)",)]         # reported, not done
    status = ops.status(engine.paths, engine.policy)
    assert status["pending_human_decisions"] >= 2 and status["sources"]["indiacode"] == "blocked by policy"
    assert json.dumps(status, default=str)

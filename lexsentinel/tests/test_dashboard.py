"""The "Autonomous operations" part of the Coverage page (coverage_pages.py and web/coverage.html).

The page reads the lexsentinel_* tables in read-only mode and does not import LexSentinel. Here it is pointed at the
tiny test library; the web app itself is never started (FastAPI's TestClient on a small app with the one router).
"""
import json
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta

import pytest

import coverage_pages
from lexsentinel import store

NOW = datetime.now().replace(microsecond=0)
PATCH_PROBLEM = "Citation reader misses AIR citations"
OPS_POLICY = {"observe_every_days": 7, "test_every_days": 1, "schedule": {"task_name": "LexSentinel cycle", "time": "03:30"},
              "implement": {"enabled": True}}
SOURCE_POLICY = {"sources": {
    "sc_opendata": {"automated_access_permitted": True, "permission_reference": "AWS Registry of Open Data: a public bucket for programs"},
    "indiacode": {"automated_access_permitted": False, "why": "Terms of Use forbid automated access without written permission. More words."},
    "egazette": {"automated_access_permitted": False, "why": "Not forbidden, not granted: kept off until the owner decides."}},
    "library": {"acts_obtained": "2026-11-18"}}


def ago(**how_long):
    return (NOW - timedelta(**how_long)).isoformat(timespec="seconds")


@pytest.fixture
def page(paths, tmp_path, monkeypatch):
    """coverage_pages pointed at the test library, with its one-minute memory emptied."""
    store.open_db(paths).close()                             # creates the lexsentinel_* tables, as a first run would
    policies = tmp_path / "policies"
    policies.mkdir()
    (policies / "ops_policy.json").write_text(json.dumps(OPS_POLICY), encoding="utf-8")
    (policies / "source_policy.json").write_text(json.dumps(SOURCE_POLICY), encoding="utf-8")
    monkeypatch.setattr(coverage_pages, "DB", paths.db)
    monkeypatch.setattr(coverage_pages, "ACTS", paths.acts_dir / "documents" / "documents.jsonl")
    monkeypatch.setattr(coverage_pages, "SENTINEL", policies)
    monkeypatch.setattr(coverage_pages, "_cache", {"at": 0.0, "data": None})
    return paths


def fill(paths):
    """What the engine would have recorded after a few cycles."""
    db = store.open_db(paths)
    many = lambda sql, rows: db.executemany(sql, rows)       # noqa: E731
    many('INSERT INTO lexsentinel_ops_cycles(cycle_id, mode, "trigger", started, finished, outcome, summary) VALUES(?,?,?,?,?,?,?)', [
        (1, "observe", "schedule", ago(days=10), ago(days=10), "finished", json.dumps({"new_findings": 1})),
        (2, "cycle", "schedule", ago(days=2, hours=1), ago(days=2), "finished", json.dumps({"new_findings": 3, "regressions": 1, "fixes_attempted": 1})),
        (3, "test", "manual", ago(hours=26), ago(hours=25), "failed", "{ not json"),
        (4, "test", "manual", ago(minutes=1), None, None, None)])
    many("INSERT INTO lexsentinel_ops_steps(cycle_id, name, started, finished, outcome, attempts, detail) VALUES(?,?,?,?,?,?,?)", [
        (2, "sources", ago(days=2, hours=1), ago(days=2), "finished", 1, "{}"),
        (2, "tests", ago(days=2), ago(days=2), "finished", 2, "{}"),
        (4, "tests", ago(minutes=1), None, None, 1, None)])
    many("INSERT INTO lexsentinel_observations(cycle_id, source, at, fingerprint, provenance, change, counts) VALUES(?,?,?,?,?,?,?)", [
        (1, "sc_opendata", ago(days=10), "f0", "live", "first", "{}"),
        (2, "sc_opendata", ago(days=2), "f1", "live", "changed", '{"new": 2}'),
        (2, "indiacode", ago(days=2), None, "policy", "blocked", "{}")])
    many("INSERT INTO lexsentinel_findings(kind, key, title, priority, impact, confidence, affected, evidence, needs, first_seen, last_seen, "
         "first_cycle, last_cycle, resolved_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
             ("precedent_alert", "a1", "X v. Y (1990)", 0.9, "0.9", "high", 40, "{}", "a person records its standing", ago(days=2), ago(days=2), 2, 2, None),
             ("regression", "unit", "unit: regression", 0.8, "0.9", "high", 1, "{}", None, ago(days=2), ago(days=1), 2, 3, None),
             ("patch_review", "1", f"patch for: {PATCH_PROBLEM}", 0.4, "0.6", "medium", 1, "{}", "a person reviews the patch", ago(days=2), ago(days=2), 2, 2, None),
             ("missing_law", "g1", "The Old Act, 1947", 0.6, "0.6", "medium", 12, "{}", "an official copy has to be obtained", ago(days=10), ago(days=2), 1, 2, None),
             ("pending_decision", "collection:1", "The Old Act, 1947 (at 'retrieved')", 0.7, "0.7", "high", 12, '{"stage": "retrieved"}',
              "A PERSON signs it as verified", ago(days=2), ago(days=2), 2, 2, None),
             ("missing_law", "g0", "The Found Act, 1950", 0.6, "0.6", "medium", 3, "{}", "an official copy", ago(days=10), ago(days=2), 1, 1, ago(days=1))])
    many("INSERT INTO lexsentinel_test_runs(cycle_id, suite, tier, code_root, started, finished, outcome, metrics, regressions) VALUES(?,?,?,?,?,?,?,?,?)", [
        (2, "unit", "quick", None, ago(days=2), ago(days=2), "pass", '{"passed": 65}', "[]"),
        (2, "library_invariants", "quick", None, ago(days=2), ago(days=2), "pass", '{"documents": 5, "nested": {"x": 1}}', "[]"),
        (2, "index_consistency", "quick", None, ago(days=2), ago(days=2), "not_run", "{}", "[]"),
        (3, "unit", "quick", None, ago(hours=26), ago(hours=25), "regression", '{"passed": 64}', '["test_roots.py::test_x now fails"]'),
        (3, "unit", "quick", "C:/somewhere/else/trial-copy", ago(hours=1), ago(hours=1), "pass", "{}", "[]")])     # a trial copy: not the project
    db.execute("INSERT INTO lexsentinel_baselines VALUES('unit', ?, 'owner', '{}')", (ago(days=5),))
    many("INSERT INTO lexsentinel_fixes(fix_id, problem_key, problem, status, attempts, branch, patch_path, diff_stat, created, finished, note) "
         "VALUES(?,?,?,?,?,?,?,?,?,?,?)", [
             (1, "regression:unit", PATCH_PROBLEM, "ready_for_review", 2, "lexsentinel-fix-1", "C:/patches/fix-1.patch", "1 file, 6 lines", ago(days=2), ago(days=2), None),
             (2, "regression:unit", PATCH_PROBLEM, "failed", 3, None, None, None, ago(days=3), ago(days=3), "tests still failed"),
             (3, "regression:eye", "Eye scan crash", "not_reproduced", 1, None, None, None, ago(days=3), ago(days=3), None),
             (4, "regression:immune", "Immune check slow", "working", 1, None, None, None, ago(minutes=5), None, None)])
    many("INSERT INTO lexsentinel_circuit VALUES(?,?,?,?,?,?)", [
        ("egazette", 3, "open", ago(days=1), "HTTP 503 three times in a row", ago(days=1)),
        ("sc_opendata", 0, "closed", None, None, ago(days=2))])
    many("INSERT INTO lexsentinel_gaps(gap_id, authority_id, kind, title, status, citing_docs, priority, discovered_at, updated_at, state, closed_reason) "
         "VALUES(?,?,?,?,?,?,?,?,?,?,?)", [
             ("g1", "act:old act:1947", "act", "The Old Act, 1947", "potentially_missing", 12, 5.0, ago(days=2), ago(days=2), "open", None),
             ("g2", "act:new act:1999", "act", "The New Act, 1999", "potentially_missing", 4, 2.0, ago(days=3), ago(days=1), "open", None),
             ("g0", "act:found act:1950", "act", "The Found Act, 1950", "potentially_missing", 3, 1.0, ago(days=30), ago(days=1), "closed", "now in the library"),
             ("g9", "act:stale act:1901", "act", "The Stale Act, 1901", "potentially_missing", 1, 0.5, ago(days=40), ago(days=20), "closed", "now in the library")])
    many("INSERT INTO lexsentinel_collection(item_id, gap_id, stage, created_at, updated_at) VALUES(?,?,?,?,?)", [
        (1, "g1", "retrieved", ago(days=2), ago(days=2)), (2, "g2", "staged", ago(days=1), ago(days=1)), (3, "g0", "ingested", ago(days=1), ago(days=1))])
    many("INSERT INTO lexsentinel_verifications(item_id, at, outcome, checks) VALUES(?,?,?,?)", [
        (1, ago(days=2), "fail", "{}"), (1, ago(days=1), "needs a person", "{}"), (2, ago(days=1), "pass", "{}")])
    many("INSERT INTO lexsentinel_act_versions(version_id, act_key, act_title, text_as_on, as_printed, file_path, sha256, source_class, registered_by, "
         "registered_at) VALUES(?,?,?,?,?,?,?,?,?,?)", [
             (1, "old act:1947", "The Old Act, 1947", "2023-10-31", "31st October, 2023", "a.pdf", "s1", "official", "lexsentinel", ago(days=2)),
             (2, "old act:1947", "The Old Act, 1947", "2020-01-01", "1st January, 2020", "b.pdf", "s2", "official", "lexsentinel", ago(days=20)),
             (3, "new act:1999", "The New Act, 1999", "2026-06-01", "library copy", "c.pdf", "s3", "library", "lexsentinel", ago(days=20))])
    store.record(db, "act_version", 2, "confirmed", None, "owner", actor="owner")
    many("INSERT INTO lexsentinel_law_events(act_key, act_title, event, on_date, source, recorded_at) VALUES(?,?,?,?,?,?)", [
        ("old act:1947", "The Old Act, 1947", "amended", "2023-10-31", "version 1", ago(days=2)),
        ("old act:1947", "The Old Act, 1947", "assented", "1947-03-11", "library", ago(days=20))])
    many("INSERT INTO lexsentinel_source_items(source, item_id, kind, title, classification, review, first_seen, last_changed) VALUES(?,?,?,?,?,?,?,?)", [
        ("sc_opendata", "i1", "act", "The Old (Amendment) Act, 2026", "potential_amendment", "pending", ago(days=2), ago(days=2)),
        ("sc_opendata", "i2", "act", "An Older Amendment", "potential_amendment", "pending", ago(days=30), ago(days=30))])
    db.commit()
    db.close()


def test_operations_numbers(page):
    fill(page)
    data = coverage_pages.collect()
    assert data["available"] and data["citations"]["total"] == 0          # everything the page showed before is still there
    ops = data["operations"]
    assert ops["available"] and ops["engine_has_run"]
    assert ops["policy"] == {"observe_every_days": 7, "test_every_days": 1, "schedule_task": "LexSentinel cycle", "schedule_time": "03:30",
                             "repairs_enabled": True}
    assert ops["running"] == [{"cycle_id": 4, "mode": "test", "started": ago(minutes=1)}]
    done = ops["completed"]
    # last observation: the last FINISHED cycle that observed (cycle 2); the next one is 7 days later, so not due yet
    assert done["observation"]["last"] == ago(days=2) and done["observation"]["cycle_id"] == 2
    assert done["observation"]["next_due"] == (NOW + timedelta(days=5)).isoformat(timespec="seconds") and done["observation"]["due_now"] is False
    assert done["observation"]["in_last_cycle"] == {"changed": 1, "blocked": 1}
    assert [(o["source"], o["change"]) for o in done["observation"]["latest_by_source"]] == [("indiacode", "blocked"), ("sc_opendata", "changed")]
    # tests: the latest run of each set on the project's own code; the trial copy's "pass" does not hide the regression
    tests = done["tests"]
    assert tests["last"] == ago(hours=25) and tests["next_due"] == ago(hours=1) and tests["due_now"] is True
    suites = {s["suite"]: s for s in tests["suites"]}
    assert suites["unit"]["outcome"] == "regression" and suites["unit"]["regressions"] == 1 and suites["unit"]["baseline"] is True
    assert suites["library_invariants"]["outcome"] == "pass" and suites["library_invariants"]["baseline"] is False
    assert tests["suites_run"] == 2 and tests["with_regression"] == 1 and tests["baselines"] == 1
    assert tests["outcomes"] == {"regression": 1, "pass": 1, "not_run": 1}
    health = {h["suite"]: h for h in done["health"]}
    assert health["library_invariants"]["outcome"] == "pass" and health["library_invariants"]["metrics"] == {"documents": 5}
    assert health["index_consistency"]["outcome"] == "not_run"
    # sources
    assert [s["source"] for s in ops["sources"]["monitored"]] == ["sc_opendata"]
    assert [s["source"] for s in ops["sources"]["blocked"]] == ["egazette", "indiacode"]
    assert ops["sources"]["blocked"][1]["reason"] == "Terms of Use forbid automated access without written permission"
    assert ops["sources"]["monitored"][0]["last_change"] == "changed"
    assert [(c["name"], c["failures"]) for c in ops["sources"]["open_circuit_breakers"]] == [("egazette", 3)]
    # the last 7 days
    assert done["gaps_7_days"] == {"discovered": 2, "resolved": 1, "dismissed_by_a_person": 0, "open_now": 2}
    assert done["law"]["amendment_events_7_days"] == [{"event": "amended", "n": 1}]
    assert done["law"]["versions_total"] == 3 and done["law"]["versions_registered_7_days"] == 1 and done["law"]["versions_not_confirmed"] == 1
    assert done["law"]["possible_amendments_found_7_days"] == 1 and done["law"]["possible_amendments_waiting"] == 2
    # repairs
    repairs = done["repairs"]
    assert repairs["attempts"] == 4 and repairs["defects_taken_up"] == 3 and repairs["produced_a_patch_for_review"] == 1
    assert repairs["unsuccessful"] == 2 and repairs["still_working"] == 1 and repairs["changes_applied_to_the_project"] == 0
    assert repairs["by_status"] == {"working": 1, "not_reproduced": 1, "failed": 1, "ready_for_review": 1}
    # history
    assert [c["cycle_id"] for c in done["history"]] == [4, 3, 2, 1]
    assert done["history"][0]["outcome"] == "running" and done["history"][1]["summary"] == {}          # damaged JSON reads as empty
    assert [(s["name"], s["outcome"], s["attempts"]) for s in done["history"][2]["steps"]] == [("sources", "finished", 1), ("tests", "finished", 2)]
    assert done["last_cycle"]["cycle_id"] == 3
    # recommendations
    rec = ops["recommended"]
    assert rec["open_findings"] == 5 and rec["resolved_findings_7_days"] == 1
    assert rec["new_since_last_observation"]["cycle_id"] == 2 and rec["new_since_last_observation"]["count"] == 4
    assert {r["kind"]: (r["n"], r["need_a_person"]) for r in rec["open_by_kind"]}["regression"] == (1, 0)
    assert [r["kind"] for r in rec["top"]][:2] == ["precedent_alert", "regression"] and rec["top"][0]["needs"] == "a person records its standing"
    assert [(v["item_id"], v["outcome"]) for v in rec["verification_unresolved"]] == [(1, "needs a person")]
    assert rec["possible_amendments_waiting"] == 2 and rec["precedent_alerts"] == 0


def test_a_patch_waits_for_a_person_and_is_never_shown_as_applied(page):
    fill(page)
    ops = coverage_pages.collect()["operations"]
    patches = [p for p in ops["pending_decisions"] if p.get("kind") == "patch_review"]
    assert len(patches) == 1 and patches[0]["fix_id"] == 1 and PATCH_PROBLEM in patches[0]["what"]
    assert "not applied" in patches[0]["what"] and "C:/patches/fix-1.patch" in patches[0]["items"]
    completed = json.dumps(ops["completed"])
    assert "fix-1.patch" not in completed and "lexsentinel-fix-1" not in completed          # the patch itself is not among the completed things
    assert ops["completed"]["repairs"]["changes_applied_to_the_project"] == 0
    assert all(f["status"] != "ready_for_review" for f in ops["completed"]["repairs"]["unsuccessful_list"])
    assert not any("applied" in key and key != "changes_applied_to_the_project" for key in ops["completed"]["repairs"])
    # one list, nothing twice: each kind of decision straight from its own table, the rest from the findings
    waiting = {p["what"]: p["count"] for p in ops["pending_decisions"] if p.get("kind") != "patch_review"}
    assert waiting == {"Documents waiting for verification": 1, "Documents waiting for a lawyer's approval": 1,
                       "Dated versions of Acts not yet confirmed by a person": 1, "Precedent alert": 1, "Missing law": 1}
    assert ops["pending_total"] == 6


def test_empty_tables_give_a_working_page(page):
    data = coverage_pages.collect()
    ops = data["operations"]
    assert data["available"] and ops["available"] and ops["engine_has_run"] is False
    assert ops["completed"]["observation"] == {"last": None, "next_due": None, "due_now": True, "cycle_id": None, "every_days": 7,
                                               "latest_by_source": [], "in_last_cycle": {}}
    assert ops["completed"]["tests"]["suites"] == [] and ops["completed"]["tests"]["due_now"] is True
    assert ops["completed"]["history"] == [] and ops["completed"]["last_cycle"] is None
    assert ops["completed"]["repairs"]["attempts"] == 0 and ops["recommended"]["open_findings"] == 0
    assert ops["pending_decisions"] == [] and ops["pending_total"] == 0
    assert [h["outcome"] for h in ops["completed"]["health"]] == [None, None]
    assert len(ops["sources"]["blocked"]) == 2                              # the policy file is read even before any cycle


def test_missing_tables_and_missing_policy_files(page, tmp_path, monkeypatch):
    """An older layout (no operations tables yet) and unreadable policy files: the page still works."""
    db = sqlite3.connect(page.db)
    for table in ("ops_cycles", "ops_steps", "observations", "findings", "test_runs", "baselines", "fixes", "circuit", "act_versions",
                  "verifications"):
        db.execute(f"DROP TABLE lexsentinel_{table}")
    db.commit()
    db.close()
    monkeypatch.setattr(coverage_pages, "SENTINEL", tmp_path / "nowhere")
    data = coverage_pages.collect()
    ops = data["operations"]
    assert data["available"] and ops["available"] and ops["pending_decisions"] == []
    assert ops["sources"] == {"monitored": [], "blocked": [], "open_circuit_breakers": []}
    assert ops["policy"]["observe_every_days"] == 7 and ops["policy"]["schedule_task"] is None


def test_the_page_never_writes(page):
    fill(page)
    before = page.db.read_bytes()
    coverage_pages.collect()
    assert page.db.read_bytes() == before
    assert "import lexsentinel" not in open(coverage_pages.__file__, encoding="utf-8").read()
    assert "from lexsentinel" not in open(coverage_pages.__file__, encoding="utf-8").read()


def test_coverage_page_and_numbers_over_http(page):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(coverage_pages.router)
    client = TestClient(app)
    first = client.get("/coverage")
    assert first.status_code == 200 and "Autonomous operations" in first.text and "Waiting for a person" in first.text
    empty = client.get("/api/coverage").json()
    assert empty["operations"]["pending_total"] == 0
    fill(page)
    assert client.get("/api/coverage").json()["operations"]["pending_total"] == 0        # kept for a minute, as before
    coverage_pages._cache.update(at=0.0, data=None)
    assert client.get("/api/coverage").json()["operations"]["pending_total"] == 6


HARNESS = """
const fs = require("fs");
const html = fs.readFileSync(process.argv[2], "utf8");
const data = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const out = {innerHTML: "", insertAdjacentHTML(where, more) { this.innerHTML += more; }};
global.document = {getElementById: () => out};
global.fetch = () => Promise.resolve({json: () => Promise.resolve(data)});
eval(html.match(/<script>([\\s\\S]*?)<\\/script>/)[1]);
setTimeout(() => process.stdout.write(out.innerHTML), 100);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the page's own script")
@pytest.mark.parametrize("filled", [True, False])
def test_the_page_script_renders_three_separate_groups(page, tmp_path, filled):
    if filled:
        fill(page)
    (tmp_path / "data.json").write_text(json.dumps(coverage_pages.collect()), encoding="utf-8")
    (tmp_path / "run.js").write_text(HARNESS, encoding="utf-8")
    done = subprocess.run(["node", str(tmp_path / "run.js"), str(coverage_pages.WEB / "coverage.html"), str(tmp_path / "data.json")],
                          capture_output=True, encoding="utf-8", timeout=60)
    shown = done.stdout
    assert done.returncode == 0 and not done.stderr, done.stderr
    assert "could not be shown" not in shown and "could not be loaded" not in shown and "undefined" not in shown
    assert "Law library coverage" not in shown and "citations found in them" in shown        # the earlier part is still drawn
    parts = shown.split('<section class="ops ')
    assert [p.split('"')[0] for p in parts[1:]] == ["done", "advice", "wait"]
    completed, recommended, waiting = parts[1:]
    assert "Completed" in completed and "Recommended" in recommended and "Waiting for a person" in waiting
    if filled:
        assert PATCH_PROBLEM in waiting and "not applied" in waiting and "fix-1.patch" in waiting
        assert "fix-1.patch" not in completed and "0 (never)" in completed
        assert "got worse than the baseline" in completed and "egazette" in completed and "Cycle 2" in completed
        assert "X v. Y (1990)" in recommended and "Needs: a person records its standing" in recommended
    else:
        assert "Nothing is waiting for a decision." in waiting and "No autonomous cycle has run yet" in shown

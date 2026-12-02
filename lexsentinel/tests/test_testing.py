"""The Continuous Testing Engine: the regression rules, and the engine on a tiny library and a tiny code folder."""
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from lexsentinel import config, store, team, testing

from .conftest import BACHAN, HASH

JUNIT = ('<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest">'
         '<testcase classname="pkg.tests.test_a" name="test_one" />'
         '<testcase classname="pkg.tests.test_a" name="test_two"><failure message="x">boom</failure></testcase>'
         '<testcase classname="pkg.tests.test_a" name="test_three"><skipped message="x" /></testcase>'
         '<testcase classname="pkg.tests.test_a" name="test_four"><error message="x">boom</error></testcase>'
         '</testsuite></testsuites>')
ALL_PASS = JUNIT.replace('<failure message="x">boom</failure>', "").replace('<error message="x">boom</error>', "")
HEALTHY = {"healthy": True, "ollama": {"ok": True, "model": "m"}, "gpu": {"ok": True},
           "acts": {"ok": True, "pieces": 5}, "judgments": {"ok": True, "cases": 3}, "queue": {"ok": True}}
NO_OLLAMA = {**HEALTHY, "healthy": False, "ollama": {"ok": False, "detail": "Ollama is not running"}}


@pytest.fixture(autouse=True)
def not_nested(monkeypatch):
    """These tests may themselves be running inside a pytest the engine started (the guard variable is then set).
    That is safe to lift here and only here: every test below uses a stand-in for other programs, or runs pytest on a
    tiny temporary package. None of them runs the real lexsentinel/tests or the real quick tier."""
    monkeypatch.delenv(testing.GUARD, raising=False)


def test_a_test_run_started_by_the_engine_cannot_start_the_test_suites_again(paths, monkeypatch):
    fake = FakeRunner()
    testing.run(paths, record=False, runner=fake, only=["lexsentinel_unit", "lexsentinel_real"])
    assert len(fake.calls) == 2 and all(c.env[testing.GUARD] == "1" for c in fake.calls)   # every pytest it starts is marked
    monkeypatch.setenv(testing.GUARD, "1")                                                # ... and inside such a run:
    fake = FakeRunner()
    done = testing.run(paths, record=False, runner=fake, only=["lexsentinel_unit", "lexsentinel_real", "api_health"])
    assert fake.calls and not any("pytest" in c.command for c in fake.calls)
    assert done["outcome"] == "incomplete"
    for name in ("lexsentinel_unit", "lexsentinel_real"):
        assert done["suites"][name]["outcome"] == "not_run" and done["suites"][name]["why_not_run"] == "already inside a test run"


class FakeRunner:
    """Stands in for subprocess.run: remembers every call and answers from a small script of replies."""

    def __init__(self, junit=ALL_PASS, health=HEALTHY, scripts=None, slow=()):
        self.calls, self.junit, self.health, self.scripts, self.slow = [], junit, health, scripts or {}, slow
        self.immune = {"known": 2, "alerted": 1, "missed": ["sc:x"]}

    def __call__(self, command, cwd=None, env=None, timeout=None, **_):
        self.calls.append(SimpleNamespace(command=command, cwd=cwd, env=env, timeout=timeout))
        text = " ".join(command)
        if any(word in text for word in self.slow):
            raise subprocess.TimeoutExpired(command, timeout)
        if "pytest" in command:
            Path(command[command.index("--junitxml") + 1]).write_text(self.junit, encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if any(part.endswith("health.py") for part in command):
            return SimpleNamespace(returncode=0 if self.health.get("healthy") else 1, stdout=json.dumps(self.health), stderr="")
        if "-c" in command:
            return SimpleNamespace(returncode=0, stdout=json.dumps(self.immune), stderr="")
        code, out = self.scripts.get(command[-1], (0, ""))
        return SimpleNamespace(returncode=code, stdout=out, stderr="")

    def env_of(self, word):
        return next(c for c in self.calls if word in " ".join(c.command)).env


def set_baseline(paths, suite, metrics, by="tester"):
    db = store.open_db(paths)
    with db:
        db.execute("INSERT OR REPLACE INTO lexsentinel_baselines VALUES(?,?,?,?)", (suite, store.now(), by, json.dumps(metrics)))
    db.close()


# ------------------------------------------------------------------ the rules

def test_a_test_that_passed_and_now_fails_errors_or_vanishes_is_a_regression():
    base = {"tests": {"a": "passed", "b": "passed", "c": "passed", "d": "failed", "e": "skipped", "g": "passed"}}
    now = {"tests": {"a": "failed", "b": "error", "d": "failed", "e": "failed", "f": "failed", "g": "skipped", "h": "passed"}}
    found = testing.compare("lexsentinel_unit", base, now)
    assert len(found) == 6
    text = "\n".join(found)
    assert "a passed in the baseline and now fails" in text and "b passed in the baseline and now ends in an error" in text
    assert "c passed in the baseline and is no longer there" in text and "g passed in the baseline and is now skipped" in text
    assert "f (a new test) fails" in text and "e (a test that was skipped in the baseline) fails" in text
    assert ": d " not in text                                              # failed before, fails now: not NEW (the suite still fails)


def test_new_passing_tests_and_unchanged_results_are_not_regressions():
    base = {"tests": {"a": "passed", "d": "failed"}}
    assert testing.compare("lexsentinel_real", base, {"tests": {"a": "passed", "d": "failed", "new": "passed"}}) == []
    assert testing.compare("lexsentinel_real", base, {"tests": {"a": "passed", "d": "passed"}}) == []


def test_immune_recall_may_not_fall():
    base = {"known": 30, "alerted": 20, "missed": ["x"]}
    assert testing.compare("immune_benchmark", base, {"known": 30, "alerted": 20, "missed": ["x"]}) == []
    assert testing.compare("immune_benchmark", base, {"known": 31, "alerted": 22, "missed": []}) == []
    found = testing.compare("immune_benchmark", base, {"known": 30, "alerted": 18, "missed": ["x", "y", "z"]})
    assert len(found) == 1 and "18 of 30" in found[0] and "20 of 30" in found[0] and "y, z" in found[0]


def test_coverage_may_wobble_half_a_point_but_not_more():
    base = {"coverage_percent": 57.5, "coverage_of_checkable_percent": 78.9}
    assert testing.compare("roots_coverage", base, {"coverage_percent": 57.0, "coverage_of_checkable_percent": 78.4}) == []
    assert testing.compare("roots_coverage", base, {"coverage_percent": 60.0, "coverage_of_checkable_percent": 80.0}) == []
    found = testing.compare("roots_coverage", base, {"coverage_percent": 56.9, "coverage_of_checkable_percent": 78.9})
    assert len(found) == 1 and "57.5% to 56.9%" in found[0] and "all citations" in found[0]
    assert len(testing.compare("roots_coverage", base, {"coverage_percent": 50.0, "coverage_of_checkable_percent": 70.0})) == 2


def test_any_change_in_the_library_is_named_and_points_to_an_approved_ingestion():
    base = {"cases_rows": 10, "chunks_rows": 99, "acts_documents_sha256": "a" * 64, "chunks_fingerprint": "f" * 64}
    assert testing.compare("library_invariants", base, {"cases_rows": 10, "chunks_rows": 99, "acts_documents_sha256": "a" * 64}) == []
    found = testing.compare("library_invariants", base, {"cases_rows": 11, "chunks_rows": 99, "acts_documents_sha256": "b" * 64,
                                                         "chunks_fingerprint": "f" * 64})
    assert len(found) == 2
    assert any("the number of judgments" in f and "baseline 10, now 11" in f for f in found)
    assert any("the list of Acts" in f for f in found)
    assert all("approved ingestion" in f and "re-records the baseline" in f for f in found)
    assert len(testing.compare("library_invariants", base, {**base, "chunks_fingerprint": "0" * 64})) == 1
    gone = testing.compare("library_invariants", base, {"chunks_rows": 99, "acts_documents_sha256": "a" * 64})
    assert len(gone) == 1 and "could not be read" in gone[0]               # a quick run without fingerprints is not a change


def test_model_figures_one_off_is_a_warning_and_more_is_a_regression():
    suite = "chatbot:test_answer_writer.py"
    base = {"exit_code": 0, "wrong sentences accepted": [0, 10], "sound sentences kept": [6, 7], "points removed": [8, 8],
            "references worded correctly": [3, 3], "something else": [4, 4]}
    assert testing.compare(suite, base, dict(base)) == []
    better = {**base, "sound sentences kept": [7, 7], "something else": [0, 4]}
    assert testing.compare(suite, base, better) == []                      # better, and a figure with no known direction
    one = testing.compare(suite, base, {**base, "sound sentences kept": [5, 7], "wrong sentences accepted": [1, 10]})
    assert len(one) == 2 and all(f.startswith(testing.POSSIBLE) and not testing.firm(f) for f in one)
    two = testing.compare(suite, base, {**base, "points removed": [6, 8], "wrong sentences accepted": [2, 10],
                                        "references worded correctly": [1, 3]})
    assert len(two) == 3 and all(testing.firm(f) for f in two)
    assert "'points removed' was 8 of 8 in the baseline and is now 6 of 8" in "\n".join(two)
    crashed = testing.compare(suite, base, {"exit_code": 1})
    assert any("exit code 1" in f for f in crashed) and sum("no longer printed" in f for f in crashed) == 4
    assert testing.compare("api_health", {"healthy": True}, {"healthy": False}) == []      # judged on its own result
    assert testing.compare("index_consistency", {"pieces": 1}, {"pieces": 2}) == []


def test_figures_are_read_with_their_labels():
    text = ("some line without numbers\n"
            "references: 3 of 3 worded correctly, widened rewrites rejected\n"
            "wrong sentences accepted: 0 of 10 | sound sentences kept: 6 of 7\n"
            "first set: sound points kept 2 of 4 | planted errors removed 8 of 8\n"
            "second set: sound points kept 3 of 3 | planted errors removed 5 of 6\n"
            "relevance step: off-question points removed 5 of 5 | answering points kept 5 of 5\n")
    assert testing.figures(text) == {
        "references worded correctly": [3, 3], "wrong sentences accepted": [0, 10], "sound sentences kept": [6, 7],
        "first set: sound points kept": [2, 4], "first set: planted errors removed": [8, 8],
        "second set: sound points kept": [3, 3], "second set: planted errors removed": [5, 6],
        "relevance step: off-question points removed": [5, 5], "relevance step: answering points kept": [5, 5]}
    assert all(testing.direction(label) for label in testing.figures(text))
    assert testing.direction("wrong sentences accepted") == "up" and testing.direction("sound points kept") == "down"


# ------------------------------------------------------------------ the engine with a stand-in for other programs

def test_other_programs_get_the_read_only_flag_and_the_real_library_when_the_code_is_a_copy(paths, tmp_path):
    code = tmp_path / "copy"
    (code / "lexsentinel" / "tests").mkdir(parents=True)
    (code / "lexsentinel" / "tests" / "test_real_library.py").write_text("", encoding="utf-8")
    paths.judgments_db.with_name("overruled.json").write_text(json.dumps({BACHAN: {}}), encoding="utf-8")
    fake = FakeRunner()
    done = testing.run(paths, code_root=code, record=False, runner=fake,
                       only=["lexsentinel_unit", "lexsentinel_real", "immune_benchmark", "api_health"])
    assert done["outcome"] == "pass" and done["code_root"] == str(code)
    real, immune, health, unit = fake.env_of("test_real_library.py"), fake.env_of("-c"), fake.env_of("health.py"), fake.calls[0]
    for env in (real, immune, health):
        assert env["LEXSENTINEL_READONLY"] == "1"
    for env in (real, immune):
        assert env["LEXSENTINEL_LIBRARY_ROOT"] == str(config.LIBRARY_ROOT)
    assert real["LEXSENTINEL_REAL"] == "1" and "LEXSENTINEL_REAL" not in immune
    # the unit tests write to their own temp library, so they cannot be read-only: they are kept away from the real one
    assert unit.command[-6] == "lexsentinel/tests" and "LEXSENTINEL_READONLY" not in unit.env and "LEXSENTINEL_REAL" not in unit.env
    assert unit.env["LEXSENTINEL_LIBRARY_ROOT"] == str(code)
    assert all(c.cwd == str(code) for c in fake.calls if "health.py" not in " ".join(c.command))
    assert all(c.timeout and c.timeout > 0 for c in fake.calls)
    assert done["suites"]["lexsentinel_real"]["metrics"]["passed"] == 3
    assert done["suites"]["immune_benchmark"]["metrics"] == {"known": 2, "alerted": 1, "missed": ["sc:x"]}
    assert all(s["note"] == testing.NO_BASELINE for s in done["suites"].values())


def test_a_program_that_hangs_fails_its_suite_and_the_others_still_run(paths):
    fake = FakeRunner(slow=("pytest",))
    done = testing.run(paths, record=False, runner=fake, only=["lexsentinel_unit", "lexsentinel_real", "api_health"])
    assert done["outcome"] == "fail"
    assert done["suites"]["lexsentinel_unit"]["outcome"] == "fail" and "timed out after" in done["suites"]["lexsentinel_unit"]["note"]
    assert done["suites"]["lexsentinel_real"]["outcome"] == "fail"
    assert done["suites"]["api_health"]["outcome"] == "pass"
    assert list(done["suites"]) == ["lexsentinel_unit", "lexsentinel_real", "api_health"]


def test_failing_tests_fail_the_suite_and_a_baseline_turns_new_failures_into_regressions(paths):
    done = testing.run(paths, record=False, runner=FakeRunner(junit=JUNIT), only=["lexsentinel_unit"])
    unit = done["suites"]["lexsentinel_unit"]
    assert done["outcome"] == "fail" and unit["outcome"] == "fail" and unit["regressions"] == []
    assert (unit["metrics"]["passed"], unit["metrics"]["failed"], unit["metrics"]["errors"], unit["metrics"]["skipped"]) == (1, 1, 1, 1)
    assert unit["metrics"]["tests"]["pkg.tests.test_a::test_two"] == "failed" and testing.NO_BASELINE in unit["note"]
    set_baseline(paths, "lexsentinel_unit", {"tests": {"pkg.tests.test_a::test_one": "passed", "pkg.tests.test_a::test_two": "passed",
                                                       "pkg.tests.test_a::test_four": "error"}})
    done = testing.run(paths, record=False, runner=FakeRunner(junit=JUNIT), only=["lexsentinel_unit"])
    assert done["outcome"] == "regression" and len(done["regressions"]) == 1 and "test_two passed in the baseline" in done["regressions"][0]
    assert "by tester" in done["suites"]["lexsentinel_unit"]["note"]


def test_ollama_being_down_is_not_a_failure_and_the_model_tests_wait(paths, tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    for name in ("core/health.py", "test_answer_writer.py", "test_relevance.py"):
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text("", encoding="utf-8")
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps({"timeouts_seconds": {"chatbot_test": 7, "pytest": 9, "step": 11},
                                  "testing": {"chatbot_scripts": ["test_answer_writer.py", "test_relevance.py", "test_gone.py"]}}),
                      encoding="utf-8")
    monkeypatch.setattr(config, "OPS_POLICY_FILE", policy)
    monkeypatch.setattr(config, "LIBRARY_ROOT", project)
    names = ["api_health", "chatbot", "retrieval"]
    down = testing.run(paths, tier="full", record=False, runner=FakeRunner(health=NO_OLLAMA), only=names)
    assert down["outcome"] == "incomplete" and {s["outcome"] for s in down["suites"].values()} == {"not_run"}
    assert "Ollama is not running" in down["suites"]["api_health"]["why_not_run"]
    assert "Ollama is not running" in down["suites"]["chatbot:test_relevance.py"]["why_not_run"]
    assert "no retrieval figures" in down["suites"]["retrieval"]["why_not_run"]
    broken = testing.run(paths, record=False, only=["api_health"],
                         runner=FakeRunner(health={**NO_OLLAMA, "judgments": {"ok": False, "detail": "unable to open"}}))
    assert broken["outcome"] == "fail" and "unable to open" in broken["suites"]["api_health"]["note"]

    scripts = {"test_answer_writer.py": (0, "wrong sentences accepted: 0 of 10 | sound sentences kept: 6 of 7\n"),
               "test_relevance.py": (1, "relevance step: off-question points removed 3 of 5 | answering points kept 4 of 5\n")}
    set_baseline(paths, "chatbot:test_answer_writer.py", {"exit_code": 0, "wrong sentences accepted": [0, 10], "sound sentences kept": [7, 7]})
    fake = FakeRunner(scripts=scripts)
    up = testing.run(paths, tier="full", record=False, runner=fake, only=names)
    writer, relevance = up["suites"]["chatbot:test_answer_writer.py"], up["suites"]["chatbot:test_relevance.py"]
    assert writer["metrics"] == {"exit_code": 0, "wrong sentences accepted": [0, 10], "sound sentences kept": [6, 7]}
    assert writer["outcome"] == "pass" and len(writer["regressions"]) == 1 and writer["regressions"][0].startswith(testing.POSSIBLE)
    assert relevance["outcome"] == "fail" and relevance["metrics"]["exit_code"] == 1       # no baseline: judged on its own
    assert up["suites"]["chatbot:test_gone.py"]["outcome"] == "not_run"
    assert up["outcome"] == "fail" and up["regressions"] == writer["regressions"]
    call = next(c for c in fake.calls if c.command[-1] == "test_relevance.py")
    assert call.timeout == 7 and call.cwd == str(project) and call.env["LEXSENTINEL_READONLY"] == "1"
    assert sum("health.py" in " ".join(c.command) for c in fake.calls) == 1                           # asked once per run

    set_baseline(paths, "chatbot:test_relevance.py", {"exit_code": 0, "relevance step: off-question points removed": [5, 5],
                                                      "relevance step: answering points kept": [5, 5]})
    worse = testing.run(paths, tier="full", record=False, runner=FakeRunner(scripts=scripts), only=["chatbot:test_relevance.py"])
    assert worse["outcome"] == "regression" and len(worse["regressions"]) == 3              # exit code, two fewer, one fewer
    assert sum(testing.firm(r) for r in worse["regressions"]) == 2


def test_unknown_suites_tiers_and_nameless_baselines_are_refused(paths):
    with pytest.raises(ValueError):
        testing.run(paths, only=["no_such_suite"], record=False, runner=FakeRunner())
    with pytest.raises(ValueError):
        testing.run(paths, only=["retrieval"], record=False, runner=FakeRunner())          # a full-tier suite in the quick tier
    with pytest.raises(ValueError):
        testing.run(paths, tier="everything", record=False, runner=FakeRunner())
    with pytest.raises(ValueError):
        testing.record_baseline(paths, by="  ")


# ------------------------------------------------------------------ the engine on the tiny library itself

def make_indexes(paths, pieces_sha=None):
    """What the library's own indexing leaves behind: the Acts index's note of what it was built from, and one
    vector per judgment piece."""
    chunks = paths.acts_dir / "chunks" / HASH / "chunks.jsonl"
    meta = paths.acts_dir / "indexes" / "full" / "index_meta.json"
    meta.parent.mkdir(parents=True, exist_ok=True)
    meta.write_text(json.dumps({"chunker_hash": HASH, "chunks_sha256": pieces_sha or hashlib.sha256(chunks.read_bytes()).hexdigest()}),
                    encoding="utf-8")
    db = sqlite3.connect(paths.judgments_db)
    pieces = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    db.close()
    dim, width = testing.index_constants(SimpleNamespace(code_root=config.ROOT, project=config.ROOT))
    paths.judgments_db.with_name("vectors.f16").write_bytes(b"\0" * (pieces * dim * width))
    return pieces


def library_bytes(paths):
    db = sqlite3.connect(paths.judgments_db)
    rows = repr([db.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in ("cases", "chunks", "bundles")])
    db.close()
    return hashlib.sha256(rows.encode()).hexdigest()


DATA_SUITES = ["roots_coverage", "library_invariants", "index_consistency"]


def test_baseline_then_a_change_in_the_library_is_reported_and_every_run_is_recorded(paths):
    team.run(paths, workers=1)
    pieces = make_indexes(paths)
    before = library_bytes(paths)
    first = testing.run(paths, record=False, only=DATA_SUITES, runner=FakeRunner())
    assert first["outcome"] == "pass" and first["recorded"] is False
    assert first["suites"]["library_invariants"]["metrics"]["cases_rows"] == 12
    assert first["suites"]["index_consistency"]["metrics"]["pieces"] == pieces
    assert first["suites"]["index_consistency"]["metrics"]["acts_documents_with_pieces"] == 5
    coverage = first["suites"]["roots_coverage"]["metrics"]
    assert 0 < coverage["coverage_percent"] <= coverage["coverage_of_checkable_percent"] <= 100
    assert "cases_fingerprint" not in first["suites"]["library_invariants"]["metrics"]      # full tier only
    db = store.open_db(paths)
    assert db.execute("SELECT COUNT(*) FROM lexsentinel_test_runs").fetchone()[0] == 0     # record=False wrote nothing
    db.close()

    told = testing.record_baseline(paths, by="Asha (lawyer)", suites=DATA_SUITES)
    assert sorted(told["recorded"]) == sorted(DATA_SUITES) and told["by"] == "Asha (lawyer)" and told["skipped"] == {}
    again = testing.run(paths, cycle_id=7, only=DATA_SUITES, runner=FakeRunner())
    assert again["outcome"] == "pass" and again["regressions"] == [] and again["recorded"] is True
    assert "by Asha (lawyer)" in again["suites"]["library_invariants"]["note"]

    # the library changes without anyone recording a new baseline: a judgment piece is added behind LexSentinel's back
    db = sqlite3.connect(paths.judgments_db)
    db.execute("INSERT INTO chunks(case_id, court_text, data) VALUES(?,1,'{}')", (BACHAN,))
    db.execute("UPDATE lexsentinel_mentions SET status='potentially_missing' WHERE status='available'")
    db.commit()
    db.close()
    with open(paths.acts_dir / "documents" / "documents.jsonl", "a", encoding="utf-8") as out:
        out.write(json.dumps({"source_file": "New_Act_2026_EN.pdf", "sha256": "x", "status": "ok"}) + "\n")
    changed = testing.run(paths, cycle_id=8, only=DATA_SUITES, runner=FakeRunner())
    assert changed["outcome"] == "regression"
    text = "\n".join(changed["regressions"])
    assert "the number of judgment pieces (table chunks) changed" in text and f"baseline {pieces}, now {pieces + 1}" in text
    assert "the list of Acts" in text and "approved ingestion" in text
    assert "citation coverage (all citations) fell" in text
    assert changed["suites"]["library_invariants"]["outcome"] == "regression"
    consistency = changed["suites"]["index_consistency"]
    assert consistency["outcome"] == "fail" and "out of step" in consistency["note"] and "New_Act_2026_EN.pdf" in consistency["note"]

    db = store.open_db(paths)
    rows = db.execute("SELECT cycle_id, suite, tier, outcome, metrics, regressions, started, finished, code_root "
                      "FROM lexsentinel_test_runs ORDER BY test_id").fetchall()
    assert [(r["cycle_id"], r["suite"]) for r in rows] == [(c, s) for c in (7, 8) for s in DATA_SUITES]
    assert all(r["tier"] == "quick" and r["started"] and r["finished"] and r["code_root"] == str(config.ROOT) for r in rows)
    assert json.loads(rows[4]["regressions"]) == changed["suites"]["library_invariants"]["regressions"]
    assert json.loads(rows[1]["metrics"])["chunks_rows"] == pieces
    newest = {r["suite"]: r for r in testing.latest(db)}
    assert set(newest) == set(DATA_SUITES) and all(r["cycle_id"] == 8 for r in newest.values())
    assert newest["library_invariants"]["outcome"] == "regression" and newest["library_invariants"]["metrics"]["chunks_rows"] == pieces + 1
    assert newest["index_consistency"]["outcome"] == "fail" and isinstance(newest["roots_coverage"]["regressions"], list)
    history = db.execute("SELECT actor, entity_id FROM lexsentinel_history WHERE entity='baseline'").fetchall()
    assert {(h[0], h[1]) for h in history} == {("Asha (lawyer)", s) for s in DATA_SUITES}
    db.close()

    # a person looks, approves, and records the new state: the same library is then clean again
    testing.record_baseline(paths, by="Asha (lawyer)", suites=["library_invariants", "roots_coverage"])
    after = testing.run(paths, record=False, only=["library_invariants", "roots_coverage"], runner=FakeRunner())
    assert after["outcome"] == "pass" and after["regressions"] == []


def test_the_engine_never_changes_the_library_and_the_full_tier_fingerprints_its_content(paths, monkeypatch):
    team.run(paths, workers=1)
    make_indexes(paths)
    before = library_bytes(paths)
    files = {p: p.stat().st_size for p in paths.acts_dir.rglob("*") if p.is_file() and p.name != ".lock"}
    full = testing.run(paths, tier="full", only=["library_invariants"], runner=FakeRunner())
    marks = full["suites"]["library_invariants"]["metrics"]
    assert all(len(marks[f"{t}_fingerprint"]) == 64 for t in ("cases", "chunks", "bundles"))
    testing.record_baseline(paths, by="tester", suites=["library_invariants"], tier="full")
    db = sqlite3.connect(paths.judgments_db)
    db.execute("UPDATE chunks SET data='{\"text\": \"altered\"}' WHERE id=1")          # same row counts, different content
    db.commit()
    db.close()
    quick = testing.run(paths, record=False, only=["library_invariants"], runner=FakeRunner())
    assert quick["outcome"] == "pass"                                                  # the quick tier cannot see it
    deep = testing.run(paths, tier="full", record=False, only=["library_invariants"], runner=FakeRunner())
    assert deep["outcome"] == "regression" and len(deep["regressions"]) == 1
    assert "the content of the judgment pieces table (chunks) changed" in deep["regressions"][0]
    db = sqlite3.connect(paths.judgments_db)
    db.execute("UPDATE chunks SET data=(SELECT data FROM chunks WHERE id=2) WHERE id=1")
    db.commit()
    db.close()
    assert before != library_bytes(paths)                                              # (only this test altered it)
    assert files == {p: p.stat().st_size for p in paths.acts_dir.rglob("*") if p.is_file() and p.name != ".lock"}
    # an index built from an older pieces file fails on its own, baseline or not
    make_indexes(paths, pieces_sha="0" * 64)
    stale = testing.run(paths, record=False, only=["library_invariants"], runner=FakeRunner())
    assert stale["suites"]["library_invariants"]["outcome"] in ("fail", "regression")
    assert "not built from the current pieces file" in stale["suites"]["library_invariants"]["note"]
    # a read-only run records nothing and still reports
    monkeypatch.setenv("LEXSENTINEL_READONLY", "1")
    rows = lambda: sqlite3.connect(paths.judgments_db).execute("SELECT COUNT(*) FROM lexsentinel_test_runs").fetchone()[0]   # noqa: E731
    have = rows()
    seen = testing.run(paths, only=["roots_coverage"], runner=FakeRunner())
    assert seen["recorded"] is False and seen["suites"]["roots_coverage"]["outcome"] == "pass" and rows() == have
    with pytest.raises(store.ReadOnly):
        testing.record_baseline(paths, by="tester")


def test_the_immune_benchmark_runs_the_real_check_read_only(paths):
    team.run(paths, workers=1)
    before = library_bytes(paths)
    paths.judgments_db.with_name("overruled.json").write_text(json.dumps({BACHAN: {}, "sc:not_held": {}}), encoding="utf-8")
    done = testing.run(paths, record=False, only=["immune_benchmark"])                 # a real child process
    got = done["suites"]["immune_benchmark"]
    assert got["outcome"] == "pass", got
    assert got["metrics"]["known"] == 2 and got["metrics"]["alerted"] + len(got["metrics"]["missed"]) == 2
    assert library_bytes(paths) == before
    set_baseline(paths, "immune_benchmark", {"known": 2, "alerted": got["metrics"]["alerted"] + 1, "missed": []})
    worse = testing.run(paths, record=False, only=["immune_benchmark"])
    assert worse["outcome"] == "regression" and "known overruled judgments raise an alert" in worse["regressions"][0]
    paths.judgments_db.with_name("overruled.json").unlink()
    none = testing.run(paths, record=False, only=["immune_benchmark"])
    assert none["outcome"] == "incomplete" and "overruled.json" in none["suites"]["immune_benchmark"]["why_not_run"]


# ------------------------------------------------------------------ a real pytest run on a tiny code folder

def tiny_code(folder, answer="a + b", extra_test=""):
    package = folder / "lexsentinel"
    (package / "tests").mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (package / "calc.py").write_text(f"def add(a, b):\n    return {answer}\n", encoding="utf-8")
    (package / "tests" / "test_calc.py").write_text(
        "from lexsentinel import calc\n\n\ndef test_adds():\n    assert calc.add(2, 3) == 5\n\n\n"
        "def test_zero():\n    assert calc.add(0, 0) == 0\n" + extra_test, encoding="utf-8")


def test_real_pytest_run_baseline_then_broken_code_is_a_regression_and_a_new_passing_test_is_not(paths, tmp_path):
    code = tmp_path / "worktree"
    tiny_code(code)
    good = testing.run(paths, code_root=code, record=False, only=["lexsentinel_unit"])
    unit = good["suites"]["lexsentinel_unit"]
    assert good["outcome"] == "pass", unit
    assert unit["metrics"]["passed"] == 2 and unit["metrics"]["failed"] == 0 and unit["seconds"] > 0
    assert unit["metrics"]["tests"] == {"lexsentinel.tests.test_calc::test_adds": "passed",
                                        "lexsentinel.tests.test_calc::test_zero": "passed"}
    set_baseline(paths, "lexsentinel_unit", unit["metrics"])

    tiny_code(code, answer="a - b")                                        # the code is broken on purpose
    bad = testing.run(paths, code_root=code, cycle_id=3, only=["lexsentinel_unit"])
    assert bad["outcome"] == "regression" and bad["suites"]["lexsentinel_unit"]["outcome"] == "regression"
    assert bad["regressions"] == ["lexsentinel_unit: lexsentinel.tests.test_calc::test_adds passed in the baseline and now fails"]
    assert bad["suites"]["lexsentinel_unit"]["metrics"]["failed"] == 1

    tiny_code(code, extra_test="\n\ndef test_new():\n    assert calc.add(1, 1) == 2\n")       # mended, and one more test
    more = testing.run(paths, code_root=code, cycle_id=4, only=["lexsentinel_unit"])
    assert more["outcome"] == "pass" and more["regressions"] == []
    assert more["suites"]["lexsentinel_unit"]["metrics"]["passed"] == 3

    tiny_code(code, extra_test="\n\ndef test_new():\n    assert calc.add(1, 1) == 3\n")       # a new test that fails
    new = testing.run(paths, code_root=code, record=False, only=["lexsentinel_unit"])
    assert new["outcome"] == "regression" and "test_new (a new test) fails" in new["regressions"][0]

    absent = testing.run(paths, code_root=code, record=False, only=["lexsentinel_real"])
    assert absent["outcome"] == "incomplete" and "is not in" in absent["suites"]["lexsentinel_real"]["why_not_run"]

    db = store.open_db(paths)
    newest = testing.latest(db)
    db.close()
    assert len(newest) == 1 and newest[0]["cycle_id"] == 4 and newest[0]["outcome"] == "pass"
    assert newest[0]["code_root"] == str(code) and newest[0]["metrics"]["passed"] == 3 and sys.executable

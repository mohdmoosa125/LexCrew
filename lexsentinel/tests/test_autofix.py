"""The repair engine works only in a separate workspace, obeys its guards, and never tries the same thing twice.

Every test builds its own small git repository in a temp folder: a tiny package with a deliberate bug, some files
committed and some never committed (as lexsentinel/ is in the real project), plus uncommitted and staged changes
that must survive untouched.
"""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from lexsentinel import autofix, store

ADD = "tinypkg/tests/test_calc.py::test_add"
SUB = "tinypkg/tests/test_calc.py::test_sub"
BUGGY = "def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n"
RIGHT = {"root_cause": "add subtracts instead of adding", "confidence": "high",
         "edits": [{"file": "tinypkg/calc.py", "find": "def add(a, b):\n    return a - b", "replace": "def add(a, b):\n    return a + b"}]}
WRONG = {"root_cause": "a guess", "confidence": "low",
         "edits": [{"file": "tinypkg/calc.py", "find": "def add(a, b):\n    return a - b", "replace": "def add(a, b):\n    return a * b"}]}


def git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=Tester", "-c", "user.email=tester@localhost",
                           "-c", "core.autocrlf=false", *args], capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return done.stdout.decode("utf-8", "replace")


def snapshot(repo):
    """Everything that must not change in the main folder: every file's bytes, the index, the branch, the commit."""
    files = {p.relative_to(repo).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(repo.rglob("*")) if p.is_file() and ".git" not in p.relative_to(repo).parts}
    return {"files": files, "status": git(repo, "status", "--porcelain", "--untracked-files=all"),
            "index": git(repo, "ls-files", "-s"), "branch": git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
            "head": git(repo, "rev-parse", "HEAD"), "stash": git(repo, "stash", "list")}


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "tinypkg" / "tests").mkdir(parents=True)
    (root / "README.md").write_bytes(b"committed\n")
    (root / "other.py").write_bytes(b"VALUE = 1\n")
    (root / "staged.py").write_bytes(b"STAGED = 1\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "README.md", "other.py", "staged.py")
    git(root, "commit", "-q", "-m", "first")
    (root / "other.py").write_bytes(b"VALUE = 2  # somebody's uncommitted work\n")
    (root / "staged.py").write_bytes(b"STAGED = 2\n")
    git(root, "add", "staged.py")                                   # a change waiting in the index
    (root / "tinypkg" / "__init__.py").write_bytes(b"")              # the package was never committed
    (root / "tinypkg" / "calc.py").write_bytes(BUGGY.encode())
    (root / "tinypkg" / "settings.json").write_bytes(b'{"limit": 1}\n')
    (root / "tinypkg" / "run.log").write_bytes(b"noise\n")
    (root / "tinypkg" / "tests" / "__init__.py").write_bytes(b"")
    (root / "tinypkg" / "tests" / "test_calc.py").write_bytes(
        b"from tinypkg import calc\n\n\ndef test_add():\n    assert calc.add(2, 3) == 5\n\n\n"
        b"def test_sub():\n    assert calc.sub(5, 3) == 2\n")
    return root


@pytest.fixture
def policy(tmp_path):
    return {"enabled": True, "developer": "ollama", "max_attempts": 3, "may_edit": ["tinypkg/*.py"],
            "may_add": ["tinypkg/tests/test_*.py"], "max_changed_lines": 10, "work_dir": str(tmp_path / "work"),
            "overlay": ["tinypkg"], "suite": "tinypkg/tests", "timeouts_seconds": {"pytest": 120, "developer": 30, "git": 60}}


def problem(evidence="assert calc.add(2, 3) == 5\nAssertionError: assert -1 == 5", tests=(ADD,)):
    return {"key": f"test:{ADD}", "title": "1 failing test in tinypkg/tests/test_calc.py", "evidence": evidence,
            "tests": list(tests), "files": []}


def quick_tests(worktree, node_ids, timeout):
    """Stands in for pytest on the tiny package (the real pytest run is used once, in the first test)."""
    space, tests = {}, {}
    try:
        exec((Path(worktree) / "tinypkg" / "calc.py").read_text(encoding="utf-8"), space)
        tests[ADD] = "passed" if space["add"](2, 3) == 5 else "failed"
        tests[SUB] = "passed" if space["sub"](5, 3) == 2 else "failed"
    except Exception:
        tests = {ADD: "error", SUB: "error"}
    if node_ids:
        tests = {n: o for n, o in tests.items() if n in node_ids}
    failed = [n for n, o in tests.items() if o != "passed"]
    return {"passed": not failed, "failed": failed, "output": "FAILED " + " ".join(failed), "tests": tests}


def scripted(*answers):
    """A developer that gives the listed answers in turn, and remembers what it was told."""
    calls = []

    def developer(problem, worktree, feedback, policy):
        calls.append(feedback)
        return answers[min(len(calls), len(answers)) - 1]
    developer.calls = calls
    return developer


def branches(repo):
    return [b.strip("* \n+") for b in git(repo, "branch", "--list", "lexsentinel/auto/*").splitlines()]


def history(paths, fix_id):
    db = store.open_db(paths)
    try:
        return [tuple(r) for r in db.execute("SELECT field, old, new FROM lexsentinel_history WHERE entity='fix' AND entity_id=? "
                                             "ORDER BY id", (str(fix_id),))]
    finally:
        db.close()


def test_a_right_edit_becomes_a_patch_for_review_and_the_main_folder_is_untouched(paths, repo, policy, tmp_path):
    before = snapshot(repo)
    developer = scripted(RIGHT)
    fix = autofix.attempt(paths, problem(), developer=developer, repo=repo, policy=policy)     # real pytest, as in production
    assert fix["status"] == "ready_for_review", fix["note"]
    assert snapshot(repo) == before                           # files, index, branch, commit: all exactly as they were
    assert "AssertionError" in developer.calls[0] or "assert" in developer.calls[0]            # it was shown the real failure

    worktree = Path(fix["worktree"])
    assert worktree == tmp_path / "work" / str(fix["fix_id"]) and repo not in worktree.parents
    assert fix["branch"].startswith("lexsentinel/auto/") and branches(repo) == [fix["branch"]]
    assert git(repo, "rev-list", "--count", f"HEAD..{fix['branch']}").strip() == "2"
    subjects = git(repo, "log", "--format=%s|%an|%ae", f"HEAD..{fix['branch']}").splitlines()
    assert subjects[1] == "baseline: working tree snapshot, not for merge|LexSentinel autofix|lexsentinel@localhost"
    assert subjects[0].startswith(f"autofix {fix['fix_id']}:")
    assert fix["base_commit"] == before["head"].strip()
    tracked = git(repo, "ls-tree", "-r", "--name-only", fix["branch"]).splitlines()
    assert "tinypkg/calc.py" in tracked and "tinypkg/settings.json" in tracked and "tinypkg/run.log" not in tracked
    assert (worktree / "other.py").read_text().strip() == "VALUE = 1"   # uncommitted work elsewhere is not carried along

    patch = Path(fix["patch_path"])
    assert patch == tmp_path / "work" / "patches" / f"fix-{fix['fix_id']}.patch"
    text = patch.read_text(encoding="utf-8")
    assert "+    return a + b" in text and "tinypkg/calc.py" in text and "test_calc" not in text
    assert "calc.py" in fix["diff_stat"] and fix["confidence"] == "high" and fix["root_cause"] == RIGHT["root_cause"]
    assert fix["attempts"] == 1 and fix["attempt_log"][-1]["outcome"] == "passed"
    assert json.loads(fix["tests_before"])["problem"]["failed"] == [ADD]
    after = json.loads(fix["tests_after"])
    assert after["suite"]["passed"] and after["suite"]["counts"] == {"passed": 2}

    git(repo, "apply", "--check", str(patch))                 # a person could apply it to the main folder as it is
    assert snapshot(repo) == before
    copy = tmp_path / "copy"
    shutil.copytree(repo, copy, ignore=shutil.ignore_patterns(".git"))
    git(copy, "init", "-q")
    git(copy, "apply", str(patch))
    assert (copy / "tinypkg" / "calc.py").read_text() == BUGGY.replace("a - b", "a + b", 1)

    assert history(paths, fix["fix_id"]) == [("status", None, "working"), ("attempt", "1", "passed"),
                                             ("status", "working", "ready_for_review")]
    db = store.open_db(paths)
    assert [f["fix_id"] for f in autofix.fixes(db, "ready_for_review")] == [fix["fix_id"]] and autofix.fixes(db, "failed") == []
    db.close()


def test_b_an_edit_that_does_not_fix_it_fails_after_the_attempt_limit(paths, repo, policy):
    before = snapshot(repo)
    developer = scripted(WRONG)
    fix = autofix.attempt(paths, problem(), developer=developer, repo=repo, policy=policy, run_tests=quick_tests)
    assert fix["status"] == "failed" and fix["attempts"] == 3 and len(developer.calls) == 3
    assert [e["outcome"] for e in fix["attempt_log"]] == ["tests_failed"] * 3
    assert "did NOT work" in developer.calls[1] and "a * b" in developer.calls[1]      # told what was tried and why it failed
    assert fix["patch_path"] is None and fix["tests_after"] is None and fix["diff_stat"] is None
    assert not (Path(policy["work_dir"]) / "patches").exists()
    assert fix["evidence"] == problem()["evidence"] and "3 attempt" in fix["note"] and fix["finished"]
    worktree = Path(fix["worktree"])
    assert worktree.is_dir() and (worktree / "tinypkg" / "calc.py").read_text() == BUGGY       # kept, with each try undone
    assert git(repo, "rev-list", "--count", f"HEAD..{fix['branch']}").strip() == "1"           # the baseline only
    assert snapshot(repo) == before


REFUSED = {
    "a test file": {"edits": [{"file": "tinypkg/tests/test_calc.py", "find": "== 5", "replace": "== -1"}]},
    "outside the allowed files": {"edits": [{"file": "other.py", "find": "VALUE = 1", "replace": "VALUE = 3"}]},
    "above the folder": {"edits": [{"file": "../repo/tinypkg/calc.py", "find": "return a - b", "replace": "return a + b"}]},
    "a policy file": {"edits": [{"file": "tinypkg/settings.json", "find": "1", "replace": "9"}]},
    "too large": {"edits": [{"file": "tinypkg/calc.py", "find": "def add(a, b):\n    return a - b",
                             "replace": "def add(a, b):\n" + "".join(f"    x{n} = {n}\n" for n in range(12)) + "    return a + b"}]},
    "a new file that is not a test": {"edits": [], "new_files": [{"file": "tinypkg/extra.py", "content": "X = 1\n"}]},
    "replacing a test": {"edits": [], "new_files": [{"file": "tinypkg/tests/test_calc.py", "content": "def test_add():\n    pass\n"}]},
    "the private settings": {"edits": [], "new_files": [{"file": "tinypkg/tests/.env", "content": "A=1\n"}]},
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_c_edits_outside_the_rules_are_refused_and_counted(paths, repo, policy, case):
    before = snapshot(repo)
    ran = []

    def counting(worktree, node_ids, timeout):
        ran.append(node_ids)
        return quick_tests(worktree, node_ids, timeout)
    proposal = {"root_cause": "x", "confidence": "high", **REFUSED[case]}
    fix = autofix.attempt(paths, problem(), developer=scripted(proposal), repo=repo, policy={**policy, "max_attempts": 2},
                          run_tests=counting)
    assert fix["status"] == "failed" and fix["attempts"] == 2
    assert [e["outcome"] for e in fix["attempt_log"]] == ["guard_refused", "guard_refused"]
    assert len(ran) == 2                                      # the two baseline runs only: a refused edit is never run
    worktree = Path(fix["worktree"])
    assert (worktree / "tinypkg" / "calc.py").read_text() == BUGGY and (worktree / "other.py").read_text().strip() == "VALUE = 1"
    assert not (worktree / "tinypkg" / "extra.py").exists() and not (worktree / "tinypkg" / "tests" / ".env").exists()
    assert "== 5" in (worktree / "tinypkg" / "tests" / "test_calc.py").read_text()
    assert fix["patch_path"] is None and snapshot(repo) == before


def test_c_an_edit_whose_text_is_not_found_once_is_a_failed_attempt(paths, repo, policy):
    twice = {"root_cause": "x", "confidence": "low", "edits": [{"file": "tinypkg/calc.py", "find": "return a - b", "replace": "return a + b"}]}
    absent = {"root_cause": "x", "confidence": "low", "edits": [{"file": "tinypkg/calc.py", "find": "return a / b", "replace": "return a + b"}]}
    developer = scripted(twice, absent, RIGHT)
    fix = autofix.attempt(paths, problem(), developer=developer, repo=repo, policy=policy, run_tests=quick_tests)
    assert [e["outcome"] for e in fix["attempt_log"]] == ["edit_failed", "edit_failed", "passed"]
    assert "occurs 2 times" in developer.calls[1] and "occurs 0 times" in developer.calls[2]
    assert fix["status"] == "ready_for_review" and fix["attempts"] == 3


def test_c_a_change_that_breaks_another_test_is_undone(paths, repo, policy):
    breaks_sub = {"root_cause": "x", "confidence": "low", "edits": [
        {"file": "tinypkg/calc.py", "find": "def add(a, b):\n    return a - b", "replace": "def add(a, b):\n    return a + b"},
        {"file": "tinypkg/calc.py", "find": "def sub(a, b):\n    return a - b", "replace": "def sub(a, b):\n    return b - a"}]}
    fix = autofix.attempt(paths, problem(), developer=scripted(breaks_sub), repo=repo, policy={**policy, "max_attempts": 1},
                          run_tests=quick_tests)
    assert fix["status"] == "failed" and fix["attempt_log"][0]["outcome"] == "regression" and SUB in fix["note"]
    assert (Path(fix["worktree"]) / "tinypkg" / "calc.py").read_text() == BUGGY


def test_d_the_same_problem_is_not_attempted_twice_unless_its_evidence_changed(paths, repo, policy):
    first = autofix.attempt(paths, problem(), developer=scripted(WRONG), repo=repo, policy={**policy, "max_attempts": 1},
                            run_tests=quick_tests)
    assert first["status"] == "failed"
    work = Path(policy["work_dir"])
    folders, made = sorted(p.name for p in work.iterdir()), branches(repo)
    developer = scripted(RIGHT)

    again = autofix.attempt(paths, problem(), developer=developer, repo=repo, policy=policy, run_tests=quick_tests)
    assert again["status"] == "refused" and "not tried again" in again["note"] and again["worktree"] is None
    assert developer.calls == [] and sorted(p.name for p in work.iterdir()) == folders and branches(repo) == made
    once_more = autofix.attempt(paths, problem(), developer=developer, repo=repo, policy=policy, run_tests=quick_tests)
    assert once_more["fix_id"] == again["fix_id"]              # asking again adds no new record either
    assert autofix.evidence_hash("x\n1 failed in 0.52s at 0x7f3a") == autofix.evidence_hash("x\n1 failed in 3.10s at 0x11bc")
    assert history(paths, again["fix_id"]) == [("status", None, "refused")]

    db = store.open_db(paths)
    try:
        assert autofix.should_attempt(db, "never seen") and not autofix.should_attempt(db, first["problem_key"])
        assert [f["status"] for f in autofix.fixes(db)] == ["refused", "failed"]
    finally:
        db.close()


def test_d_changed_evidence_allows_a_new_attempt(paths, repo, policy):
    first = autofix.attempt(paths, problem(), developer=scripted(WRONG), repo=repo, policy={**policy, "max_attempts": 1},
                            run_tests=quick_tests)
    db = store.open_db(paths)
    assert not autofix.should_attempt(db, first["problem_key"], problem()["evidence"])
    assert not autofix.should_attempt(db, first["problem_key"], problem()["evidence"].replace("-1 == 5", "-1  ==  5"))
    assert autofix.should_attempt(db, first["problem_key"], "TypeError: a different failure")
    db.close()
    second = autofix.attempt(paths, problem("TypeError: a different failure"), developer=scripted(RIGHT), repo=repo,
                             policy=policy, run_tests=quick_tests)
    assert second["status"] == "ready_for_review" and second["fix_id"] != first["fix_id"]
    assert len(branches(repo)) == 2
    third = autofix.attempt(paths, problem("TypeError: a different failure"), developer=scripted(RIGHT), repo=repo,
                            policy=policy, run_tests=quick_tests)
    assert third["status"] == "refused" and len(branches(repo)) == 2          # waiting for review: not attempted again


def test_e_a_problem_that_does_not_show_in_the_workspace_is_not_reproduced(paths, repo, policy):
    developer = scripted(RIGHT)
    fix = autofix.attempt(paths, problem(tests=(SUB,)), developer=developer, repo=repo, policy=policy, run_tests=quick_tests)
    assert fix["status"] == "not_reproduced" and fix["attempts"] == 0 and developer.calls == [] and fix["patch_path"] is None
    assert json.loads(fix["tests_before"])["problem"]["passed"] is True
    db = store.open_db(paths)
    assert autofix.should_attempt(db, fix["problem_key"], problem()["evidence"])      # it may be looked at again later
    db.close()


def test_f_no_answer_from_the_developer_ends_the_attempts(paths, repo, policy):
    developer = scripted(None)
    fix = autofix.attempt(paths, problem(), developer=developer, repo=repo, policy=policy, run_tests=quick_tests)
    assert fix["status"] == "failed" and "the local model could not be used" in fix["note"]
    assert len(developer.calls) == 1 and fix["attempts"] == 1 and fix["attempt_log"][0]["outcome"] == "no_proposal"


def test_f_a_developer_that_crashes_is_a_failed_attempt_not_a_crash(paths, repo, policy):
    def broken(problem, worktree, feedback, policy):
        raise RuntimeError("boom")
    fix = autofix.attempt(paths, problem(), developer=broken, repo=repo, policy={**policy, "max_attempts": 2}, run_tests=quick_tests)
    assert fix["status"] == "failed" and [e["outcome"] for e in fix["attempt_log"]] == ["developer_error"] * 2


def test_problems_that_are_not_eligible_are_refused_without_a_workspace(paths, repo, policy):
    developer = scripted(RIGHT)
    off = autofix.attempt(paths, problem(), developer=developer, repo=repo, policy={**policy, "enabled": False})
    no_tests = autofix.attempt(paths, {**problem(), "tests": []}, developer=developer, repo=repo, policy=policy)
    unknown = autofix.attempt(paths, problem(), developer="nobody", repo=repo, policy=policy)
    assert [f["status"] for f in (off, no_tests, unknown)] == ["refused"] * 3
    assert not Path(policy["work_dir"]).exists() and branches(repo) == [] and developer.calls == []


def test_a_work_folder_inside_the_project_is_refused(paths, repo, policy):
    before = snapshot(repo)
    fix = autofix.attempt(paths, problem(), developer=scripted(RIGHT), repo=repo,
                          policy={**policy, "work_dir": str(repo / "work")}, run_tests=quick_tests)
    assert fix["status"] == "failed" and "inside the project" in fix["note"] and snapshot(repo) == before and branches(repo) == []


def test_only_a_few_git_commands_can_run_and_only_in_a_workspace(repo, tmp_path):
    for command in (("reset", "--hard"), ("clean", "-fd"), ("checkout", "-f"), ("merge", "x"), ("push",), ("branch", "-D", "x"),
                    ("worktree", "remove", "x"), ("stash",), ("config", "user.name", "x")):
        with pytest.raises(autofix.GitError):
            autofix._git(repo, *command)
        with pytest.raises(autofix.GitError):
            autofix._git(repo, *command, new_worktree=True)
    with pytest.raises(autofix.GitError, match="not an isolated workspace"):
        autofix._git(repo, "add", "-A")                       # an allowed command, but never in the project folder itself
    assert "staged.py" in git(repo, "status", "--porcelain")


def test_g_problems_from_a_test_run():
    result = {"suites": {"lexsentinel_unit": {
        "metrics": {"tests": {"lexsentinel/tests/test_a.py::test_one": "passed", "lexsentinel/tests/test_a.py::test_two": "failed",
                              "lexsentinel/tests/test_a.py::test_three": "error", "lexsentinel/tests/test_b.py::test_x": "failed",
                              "lexsentinel/tests/test_c.py::test_ok": "passed", "lexsentinel/tests/test_c.py::test_skip": "skipped"}},
        "regressions": ["lexsentinel/tests/test_b.py::test_x"]}, "chatbot": {"metrics": {"tests": {"x.py::t": "failed"}}}}}
    problems = autofix.problems_from_tests(result)
    assert [p["key"] for p in problems] == ["test:lexsentinel/tests/test_a.py::test_two", "test:lexsentinel/tests/test_b.py::test_x"]
    assert problems[0]["tests"] == ["lexsentinel/tests/test_a.py::test_two", "lexsentinel/tests/test_a.py::test_three"]
    assert "2 failing tests in lexsentinel/tests/test_a.py" == problems[0]["title"]
    assert "baseline" in problems[1]["evidence"] and "baseline" not in problems[0]["evidence"]
    assert autofix.problems_from_tests(result) == problems     # the same run gives the same keys and evidence
    assert autofix.problems_from_tests({}) == [] and autofix.problems_from_tests({"suites": {"lexsentinel_unit": {}}}) == []


def test_the_local_model_is_shown_the_failure_the_test_and_the_source_and_none_means_none(repo, policy, monkeypatch):
    seen = []

    def ask(agent, system, user, schema):
        seen.append((agent, system, user, schema))
        return None if len(seen) == 1 else {"root_cause": "wrong sign", "confidence": "medium", "edits": RIGHT["edits"]}
    monkeypatch.setattr(autofix, "_ask", lambda: ask)
    output = "tinypkg\\calc.py:2: in add\n    return a - b\nE   assert -1 == 5"
    assert autofix.ollama_developer(problem(), repo, output, policy) is None            # the model could not be used
    answer = autofix.ollama_developer(problem(), repo, None, policy)                    # no traceback: found through the test's imports
    assert answer == {"root_cause": "wrong sign", "confidence": "medium", "edits": RIGHT["edits"], "new_files": []}
    for agent, system, user, schema in seen:
        assert agent == "SENTINEL" and schema["required"] == ["root_cause", "confidence", "rewrites"] and "edits" not in schema["properties"]
        assert "=== tinypkg/calc.py ===" in user and "def add(a, b):\n    return a - b" in user
        assert "def test_add():" in user and "def test_sub" not in user and "settings.json" not in user
    assert "E   assert -1 == 5" in seen[0][2]
    assert autofix.plan_change(repo, answer, policy)["changed_lines"] == 2


def test_a_large_source_file_is_sent_as_the_function_around_the_failing_line():
    text = "".join(f"def f{n}(x):\n    y = x + {n}\n    return y\n\n\n" for n in range(600))
    piece = autofix._excerpt(text, lines=[1502], cap=2000)
    assert piece == "# ---- lines 1501 to 1503 ----\ndef f300(x):\n    y = x + 300\n    return y"
    named = autofix._excerpt(text, names={"f7"}, cap=2000)
    assert "def f7(x):" in named and "def f8(" not in named and len(named) < 200


def test_a_whole_corrected_function_becomes_one_exact_replacement(tmp_path):
    """The local model answers with the whole corrected function; the engine turns it into the exact edit (found on the
    real drill, 2026-12-01: quoting a text that occurs exactly once was too fiddly for a small model)."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "calc.py").write_text("def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n", encoding="utf-8")
    edit = autofix._rewrite_as_edit(tmp_path, {"file": "pkg/calc.py", "function": "add", "new_code": "def add(a, b):\n    return a + b"})
    assert edit == {"file": "pkg/calc.py", "find": "def add(a, b):\n    return a - b", "replace": "def add(a, b):\n    return a + b"}
    assert autofix._rewrite_as_edit(tmp_path, {"file": "pkg/calc.py", "function": "missing", "new_code": "def missing(): pass"}) is None


def test_test_names_from_the_report_become_names_pytest_can_run():
    """Found on the real drill: the report says 'pkg.tests.test_x::test_a', pytest needs 'pkg/tests/test_x.py::test_a'."""
    result = {"suites": {"lexsentinel_unit": {"metrics": {"tests": {"pkg.tests.test_x::test_a": "failed", "pkg.tests.test_x::test_b": "passed"}},
                                              "regressions": []}}}
    assert autofix.problems_from_tests(result)[0]["tests"] == ["pkg/tests/test_x.py::test_a"]

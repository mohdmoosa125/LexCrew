"""The library's single-writer lock (judgments_aws/library_lock.py), tried with real, separate programs.

The index builder (judgments_aws/index.py) and LexSentinel (store.run_lock) must never work at the same time.
Every test here uses a lock file in a temp folder; the real library's lock is never touched.
"""
import os
import signal
import subprocess
import sys
import types
from pathlib import Path

import pytest

from lexsentinel import config, ingest, store

AWS = config.ROOT / "judgments_aws"
INDEX_PY = AWS / "index.py"
library_lock = store.library_lock_module()

HOLD = """
import os, sys
sys.path.insert(0, sys.argv[1])
import library_lock
try:
    lock = library_lock.LibraryLock(sys.argv[2], "test holder").acquire()
except library_lock.LibraryBusy as busy:
    print("refused:", busy, flush=True)
    raise SystemExit(7)
print("held", os.getpid(), "inherited" if lock.inherited else "own", flush=True)
sys.stdin.readline()            # keep it until the test closes the pipe (or kills this program)
lock.release()
"""


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in (library_lock.ENV_PID, library_lock.ENV_FILE)}
    return {**env, "PYTHONUTF8": "1", **extra}


def start_holder(lock_file, **extra):
    """Start a separate program that takes the lock. Returns (process, its first line of output)."""
    process = subprocess.Popen([sys.executable, "-B", "-c", HOLD, str(AWS), str(lock_file)], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, text=True, env=clean_env(**extra))
    return process, process.stdout.readline().strip()


def finish(process):
    try:
        process.stdin.close()
        return process.wait(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
        process.stdout.close()


def check_lock(lock_file, seconds=None, wait=True):
    """Run the index builder's own `check-lock` command against a temp lock file."""
    command = [sys.executable, "-B", str(INDEX_PY), "check-lock"] + ([str(seconds)] if seconds is not None else [])
    env = clean_env(**{library_lock.ENV_FILE: str(lock_file)})
    if wait:
        return subprocess.run(command, capture_output=True, text=True, env=env, timeout=120)
    return subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)


@pytest.fixture
def no_scan(monkeypatch):
    """Switch off LexSentinel's look at the list of running programs, so that only the lock itself is being tried."""
    monkeypatch.setattr(store.run_lock, "library_writer_running", classmethod(lambda cls: None))


def test_a_second_program_is_refused_until_the_first_ends(tmp_path):
    lock_file = tmp_path / "library.lock"
    first, said = start_holder(lock_file)
    try:
        assert said.startswith("held ") and said.endswith(" own")
        second, refused = start_holder(lock_file)
        assert finish(second) == 7
        assert refused.startswith("refused:") and "test holder pid " + said.split()[1] in refused   # it names the holder
    finally:
        assert finish(first) == 0
    third, said = start_holder(lock_file)                                    # free again
    assert said.startswith("held ") and finish(third) == 0


def test_a_holder_that_is_killed_lets_go_of_the_lock(tmp_path):
    lock_file = tmp_path / "library.lock"
    first, said = start_holder(lock_file)
    try:
        refused = start_holder(lock_file)
        assert finish(refused[0]) == 7
        os.kill(int(said.split()[1]), signal.SIGTERM)                        # no chance to clean up
        first.wait(timeout=30)
    finally:
        if first.poll() is None:
            first.kill()
        first.stdin.close()
        first.stdout.close()
    assert lock_file.exists()                                                # the file stays; the lock on it is gone
    second, said = start_holder(lock_file)
    assert said.startswith("held ") and finish(second) == 0
    with library_lock.LibraryLock(lock_file, "this test"):                   # and from this program too
        pass


def test_the_index_builder_is_refused_while_lexsentinel_runs(paths, no_scan):
    lock_file = Path(paths.db).with_name("library.lock")
    with store.run_lock(paths, "scan"):
        done = check_lock(lock_file)
        assert done.returncode != 0 and "lock acquired" not in done.stdout
        assert "Not now" in done.stderr and "lexsentinel scan pid %d" % os.getpid() in done.stderr
    done = check_lock(lock_file)                                             # LexSentinel has finished
    assert done.returncode == 0 and done.stdout.strip() == "lock acquired"


def test_lexsentinel_is_refused_while_the_index_builder_holds_the_lock(paths, no_scan):
    lock_file = Path(paths.db).with_name("library.lock")
    builder = check_lock(lock_file, seconds=3, wait=False)
    try:
        assert builder.stdout.readline().strip() == "lock acquired"
        with pytest.raises(store.Busy, match=r"judgments_aws/index\.py check-lock pid \d+"):
            with store.run_lock(paths, "scan"):
                pass
        assert not Path(paths.db).with_name("lexsentinel.lock").exists()     # nothing left behind by the refusal
        assert builder.wait(timeout=60) == 0
    finally:
        if builder.poll() is None:
            builder.kill()
        builder.stdout.close()
        builder.stderr.close()
    with store.run_lock(paths, "scan"):                                      # the builder has finished
        pass


def test_a_program_started_by_the_holder_goes_ahead(tmp_path):
    lock_file = tmp_path / "library.lock"
    with library_lock.LibraryLock(lock_file, "parent") as held:
        assert held.child_env() == {library_lock.ENV_PID: str(os.getpid())}
        stranger, said = start_holder(lock_file)                             # started here, but not told about the lock
        assert finish(stranger) == 7 and said.startswith("refused:")
        child, said = start_holder(lock_file, **held.child_env())
        assert said.startswith("held ") and said.endswith(" inherited")
        assert finish(child) == 0
        again, said = start_holder(lock_file)                                # the child did not let go of its parent's lock
        assert finish(again) == 7
    assert held.child_env() == {}


def test_the_holders_number_does_not_help_a_program_it_did_not_start(tmp_path):
    lock_file = tmp_path / "library.lock"
    first, said = start_holder(lock_file)
    try:
        other, refused = start_holder(lock_file, **{library_lock.ENV_PID: said.split()[1]})
        assert finish(other) == 7 and refused.startswith("refused:")
    finally:
        assert finish(first) == 0
    stale, said = start_holder(lock_file, **{library_lock.ENV_PID: str(os.getpid())})   # nobody holds it: taken properly
    assert said.endswith(" own") and finish(stale) == 0


def test_a_lexsentinel_run_holds_and_then_frees_the_library_lock(paths, no_scan):
    lock_file = Path(paths.db).with_name("library.lock")
    with store.run_lock(paths, "scan") as run:
        assert run.child_env() == {library_lock.ENV_PID: str(os.getpid())}
        with pytest.raises(library_lock.LibraryBusy, match="lexsentinel scan"):
            library_lock.LibraryLock(lock_file, "someone else").acquire()
        with pytest.raises(store.Busy):
            with store.run_lock(paths, "resolve"):
                pass
        with pytest.raises(library_lock.LibraryBusy):                        # the refused second run did not free it
            library_lock.LibraryLock(lock_file, "someone else").acquire()
    with library_lock.LibraryLock(lock_file, "someone else"):
        pass


def test_a_refused_start_leaves_the_library_lock_free(paths, monkeypatch):
    lock_file = Path(paths.db).with_name("library.lock")
    monkeypatch.setattr(store.run_lock, "library_writer_running", classmethod(lambda cls: "step2_judgments.py (process 1)"))
    with pytest.raises(store.Busy, match="step2_judgments.py"):
        with store.run_lock(paths, "scan"):
            pass
    with library_lock.LibraryLock(lock_file, "someone else"):
        pass


def test_ingestion_passes_the_lock_to_the_library_commands_it_starts(paths, no_scan, monkeypatch, tmp_path):
    from lexsentinel import collection
    file = tmp_path / "act.pdf"
    file.write_bytes(b"verified bytes")
    db = store.open_db(paths)
    with db:
        db.execute("INSERT INTO lexsentinel_gaps(gap_id, authority_id) VALUES('g1', 'a1')")
        db.execute("INSERT INTO lexsentinel_collection(item_id, gap_id, stage, sha256) VALUES(1, 'g1', 'approved', ?)",
                   (collection.sha256(file),))
    monkeypatch.setattr(ingest, "plan", lambda *a, **k: {"copy_from": str(file), "copy_to": str(file), "folder": str(tmp_path),
                                                         "commands": [["library-command"]], "environment": {"X": "1"}})
    seen = []
    ingest.run(db, 1, paths, runner=lambda command, **k: seen.append(k["env"]) or types.SimpleNamespace(returncode=0),
               running=lambda: False)
    db.close()
    assert seen and seen[0][library_lock.ENV_PID] == str(os.getpid()) and seen[0]["X"] == "1"

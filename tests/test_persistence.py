"""Chat state on disk (checkpoints.DiskSaver): a restart must not lose a chat or a pending pause.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_persistence.py -q -p no:cacheprovider

No models, no Ollama: the graph runs with its built-in stand-in agents and the `sim` key.
A "restart" is a brand-new DiskSaver and a brand-new graph over the same folder.
"""
import logging
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from langgraph.types import Command    # noqa: E402

import checkpoints                     # noqa: E402
import jallad_graph                    # noqa: E402


def start(folder, **options):
    """What a fresh process does: new saver, new graph."""
    saver = checkpoints.DiskSaver(folder, **options)
    return jallad_graph.build_graph(checkpointer=saver), saver


def config_for(thread):
    return {"configurable": {"thread_id": thread}, "recursion_limit": 80}


def step(app, payload, thread):
    """Run until the graph pauses or ends. Returns (nodes that ran, snapshot)."""
    path = []
    for update in app.stream(payload, config_for(thread), stream_mode="updates"):
        path.extend(k for k in update if k != "__interrupt__")
    return path, app.get_state(config_for(thread))


def pending(snapshot):
    return snapshot.tasks[0].interrupts[0].value


def chat_files(folder):
    return sorted(p for p in Path(folder).iterdir() if p.name.endswith(checkpoints.SUFFIX))


# ---------- 1. pause at the lawyer, restart, approve ----------
def test_lawyer_pause_survives_restart_and_resumes(tmp_path):
    app, _ = start(tmp_path)
    path, before = step(app, {"query": "q", "sim": {"high_risk": True}}, "lawyer1")
    assert before.next == ("human_review",) and "legal_researcher" in path and "case_researcher" in path
    asked = pending(before)
    assert "answer" in asked
    del app

    app2, saver2 = start(tmp_path)                       # the restart
    assert not saver2.storage                            # nothing carried over in memory
    after = app2.get_state(config_for("lawyer1"))
    assert after.next == ("human_review",)
    assert pending(after) == asked
    for key in ("query", "case_file", "plain_answer", "warnings"):
        assert after.values[key] == before.values[key], key
    assert after.values == before.values

    path2, done = step(app2, Command(resume={"approved": True}), "lawyer1")
    assert not done.next and done.values["final"]
    assert done.values["lawyer"] == {"approved": True}
    assert done.values["plain_answer"] in done.values["final"]
    assert path2[0] == "human_review" and path2[-1] == "deliver"
    ran_before = {"new_turn", "legal_researcher", "case_researcher", "legal_analysis", "opposing_counsel",
                  "citation_checker", "compliance", "explainer"}
    assert not ran_before & set(path2), path2            # work done before the restart is not repeated


def test_lawyer_rejection_after_restart(tmp_path):
    app, _ = start(tmp_path)
    step(app, {"query": "q", "sim": {"high_risk": True}}, "lawyer2")
    app2, _ = start(tmp_path)
    _, done = step(app2, Command(resume={"approved": False}), "lawyer2")
    assert "did not approve" in done.values["final"]


# ---------- 2. pause at ask_user, restart, reply ----------
def test_question_to_person_survives_restart_and_resumes(tmp_path):
    app, _ = start(tmp_path)
    path, before = step(app, {"query": "q", "sim": {"missing": ["state"]}}, "ask1")
    assert before.next == ("ask_user",) and "legal_researcher" not in path
    asked = pending(before)
    assert "question" in asked and "state" in asked["question"]

    app2, _ = start(tmp_path)
    after = app2.get_state(config_for("ask1"))
    assert after.next == ("ask_user",) and pending(after) == asked
    assert after.values == before.values and after.values["query"] == "q"

    path2, done = step(app2, Command(resume="12 March 2024"), "ask1")
    assert not done.next and done.values["final"]
    assert "12 March 2024" in done.values["case_file"]["facts"]
    assert path2[0] == "ask_user" and "new_turn" not in path2
    assert path2.count("legal_researcher") == 1 and path2.count("case_researcher") == 1


# ---------- 3. thread ids: preserved and separate ----------
def test_threads_are_kept_apart_across_restart(tmp_path):
    app, _ = start(tmp_path)
    step(app, {"query": "first chat", "sim": {"high_risk": True}}, "aaaaaa")
    _, done_b = step(app, {"query": "second chat", "sim": {}}, "bbbbbb")
    assert len(chat_files(tmp_path)) == 2

    app2, _ = start(tmp_path)
    a, b = app2.get_state(config_for("aaaaaa")), app2.get_state(config_for("bbbbbb"))
    assert a.config["configurable"]["thread_id"] == "aaaaaa"
    assert b.config["configurable"]["thread_id"] == "bbbbbb"
    assert a.values["query"] == "first chat" and a.next == ("human_review",)
    assert b.values["query"] == "second chat" and not b.next and b.values["final"] == done_b.values["final"]
    assert not a.values.get("final")
    unknown = app2.get_state(config_for("cccccc"))
    assert not unknown.values and not unknown.next
    assert len(chat_files(tmp_path)) == 2                # looking at an unknown chat creates no file

    step(app2, Command(resume={"approved": True}), "aaaaaa")
    app3, _ = start(tmp_path)
    assert app3.get_state(config_for("aaaaaa")).values["final"]
    assert app3.get_state(config_for("bbbbbb")).values["final"] == done_b.values["final"]


def test_odd_thread_ids_get_safe_file_names(tmp_path):
    odd = "../..\\weird: id/*?\u0915"
    app, saver = start(tmp_path)
    _, done = step(app, {"query": "q", "sim": {}}, odd)
    files = chat_files(tmp_path)
    assert len(files) == 1 and files[0] == saver.path_for(odd)
    assert len(files[0].stem) == 64 and set(files[0].stem) <= set("0123456789abcdef")
    assert [p.name for p in tmp_path.parent.iterdir() if "weird" in p.name] == []
    app2, _ = start(tmp_path)
    assert app2.get_state(config_for(odd)).values["final"] == done.values["final"]


# ---------- 4. chat memory across a restart ----------
def test_second_turn_after_restart_keeps_history(tmp_path):
    app, _ = start(tmp_path)
    _, first = step(app, {"query": "q", "sim": {"case_pdf": "miss"}}, "chat")
    assert first.values["final"] and first.values["warnings"]

    app2, _ = start(tmp_path)
    path, second = step(app2, {"query": "q2", "sim": {}}, "chat")
    assert second.values["history"] == [first.values["final"]]
    assert len(second.values["past"]) == 1
    assert second.values["query"] == "q2" and not second.values["warnings"] and "legal_researcher" in path

    app3, _ = start(tmp_path)
    _, third = step(app3, {"query": "q3", "sim": {}}, "chat")
    assert third.values["history"] == [first.values["final"], second.values["final"]]


def test_old_checkpoints_are_pruned_without_breaking_resume(tmp_path):
    app, saver = start(tmp_path, keep=3)
    for turn in range(3):
        step(app, {"query": f"q{turn}", "sim": {}}, "long")
    size = chat_files(tmp_path)[0].stat().st_size
    for turn in range(3, 8):
        step(app, {"query": f"q{turn}", "sim": {}}, "long")
    assert len(saver.storage["long"][""]) == 3
    assert chat_files(tmp_path)[0].stat().st_size < size * 2          # the file stops growing
    _, before = step(app, {"query": "risky", "sim": {"high_risk": True}}, "long")
    assert before.next == ("human_review",) and len(before.values["history"]) == 8

    app2, saver2 = start(tmp_path, keep=3)
    after = app2.get_state(config_for("long"))
    assert after.values == before.values and pending(after) == pending(before)
    _, done = step(app2, Command(resume={"approved": True}), "long")
    assert done.values["final"] and len(saver2.storage["long"][""]) == 3
    assert len(list(app2.get_state_history(config_for("long")))) == 3
    _, more = step(app2, {"query": "next", "sim": {}}, "long")
    assert len(more.values["history"]) == 9


def test_chats_dropped_from_memory_are_read_again(tmp_path):
    app, saver = start(tmp_path, max_threads=2)
    finals = {}
    for name in ("t1", "t2", "t3", "t4"):
        finals[name] = step(app, {"query": name, "sim": {}}, name)[1].values["final"]
    assert len(saver.storage) <= 2 and len(chat_files(tmp_path)) == 4
    for name in ("t1", "t2", "t3", "t4"):
        state = app.get_state(config_for(name)).values
        assert state["query"] == name and state["final"] == finals[name]
    assert {t.config["configurable"]["thread_id"] for t in saver.list(None)} == set(finals)


# ---------- 5. deleting and retention ----------
def test_delete_thread_removes_the_file(tmp_path):
    app, saver = start(tmp_path)
    step(app, {"query": "q", "sim": {"high_risk": True}}, "gone")
    step(app, {"query": "q", "sim": {}}, "stays")
    assert saver.path_for("gone").exists()
    saver.delete_thread("gone")
    assert not saver.path_for("gone").exists() and saver.path_for("stays").exists()
    assert not app.get_state(config_for("gone")).values
    saver.delete_thread("never existed")                 # no file: no error

    app2, _ = start(tmp_path)
    assert not app2.get_state(config_for("gone")).values
    assert app2.get_state(config_for("stays")).values["final"]


def test_cleanup_removes_only_old_files(tmp_path):
    app, saver = start(tmp_path)
    for name in ("old", "older", "recent"):
        step(app, {"query": name, "sim": {}}, name)
    day = 86400
    for name, age in (("old", 31), ("older", 400), ("recent", 29)):
        when = time.time() - age * day
        os.utime(saver.path_for(name), (when, when))
    other = tmp_path / "notes.txt"                       # not a checkpoint file: never touched
    other.write_text("keep me")
    os.utime(other, (time.time() - 400 * day,) * 2)

    assert saver.cleanup(max_age_days=30) == 2
    assert [p for p in chat_files(tmp_path)] == [saver.path_for("recent")] and other.exists()
    assert not app.get_state(config_for("old")).values   # also gone from memory
    assert app.get_state(config_for("recent")).values["final"]
    assert saver.cleanup(max_age_days=30) == 0
    assert checkpoints.DiskSaver(tmp_path).cleanup(max_age_days=29.5) == 0
    assert checkpoints.DiskSaver(tmp_path).cleanup(max_age_days=1) == 1 and not chat_files(tmp_path)


# ---------- 6. a damaged file ----------
def test_corrupt_file_is_set_aside_and_chat_starts_fresh(tmp_path, caplog):
    app, saver = start(tmp_path)
    step(app, {"query": "q", "sim": {"high_risk": True}}, "broken")
    step(app, {"query": "q", "sim": {}}, "fine")
    path = saver.path_for("broken")
    path.write_bytes(path.read_bytes()[:200])            # cut off, as after a disk problem

    app2, saver2 = start(tmp_path)
    with caplog.at_level(logging.WARNING, logger="checkpoints"):
        state = app2.get_state(config_for("broken"))
    assert not state.values and not state.next
    assert any("unreadable" in r.getMessage() for r in caplog.records)
    assert not path.exists() and path.with_name(path.name + ".bad").exists()
    assert app2.get_state(config_for("fine")).values["final"]

    _, done = step(app2, {"query": "again", "sim": {}}, "broken")     # the chat works again
    assert done.values["final"] and not done.values.get("history")
    app3, _ = start(tmp_path)
    assert app3.get_state(config_for("broken")).values["query"] == "again"


def test_file_with_code_or_wrong_owner_is_refused(tmp_path):
    import pickle
    app, saver = start(tmp_path)
    step(app, {"query": "q", "sim": {}}, "mine")
    step(app, {"query": "other", "sim": {}}, "theirs")

    marker = tmp_path / "ran.txt"
    class Evil:                                          # a pickle that would run code when loaded normally
        def __reduce__(self):
            return (Path.write_text, (marker, "ran"))
    saver.path_for("mine").write_bytes(pickle.dumps({"format": 1, "thread_id": "mine", "storage": Evil(),
                                                     "writes": {}, "blobs": {}}))
    saver.path_for("swapped").write_bytes(saver.path_for("theirs").read_bytes())   # another chat's file

    app2, saver2 = start(tmp_path)
    assert not app2.get_state(config_for("mine")).values and not marker.exists()
    assert not app2.get_state(config_for("swapped")).values
    assert saver2.path_for("mine").with_name(saver2.path_for("mine").name + ".bad").exists()
    assert {t.config["configurable"]["thread_id"] for t in saver2.list(None)} == {"theirs"}


# ---------- 7. writing from several threads at once ----------
def test_concurrent_writes_do_not_corrupt_the_file(tmp_path):
    app, saver = start(tmp_path)
    _, before = step(app, {"query": "q", "sim": {"high_risk": True}}, "busy")
    config = dict(before.config)
    config["configurable"] = dict(before.config["configurable"])
    errors, per_worker = [], 60

    def worker(name):
        try:
            for i in range(per_worker):
                saver.put_writes(config, [(f"note_{name}", {"n": i, "pad": "x" * 500})], f"task-{name}-{i}")
                assert saver.get_tuple(config) is not None
        except Exception as error:                       # pragma: no cover
            errors.append(error)

    def reader():
        try:
            for _ in range(per_worker):
                checkpoints.DiskSaver(tmp_path).get_tuple(config_for("busy"))     # reads while others write
        except Exception as error:                       # pragma: no cover
            errors.append(error)

    workers = [threading.Thread(target=worker, args=(n,)) for n in ("a", "b")] + [threading.Thread(target=reader)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(60)
    assert not errors
    assert not [p for p in tmp_path.iterdir() if p.name.endswith((".tmp", ".bad"))]

    app2, saver2 = start(tmp_path)
    found = saver2.get_tuple(config_for("busy"))
    extra = [w for w in found.pending_writes if w[1].startswith("note_")]
    assert len(extra) == 2 * per_worker
    for name in ("a", "b"):
        assert sorted(w[2]["n"] for w in extra if w[1] == f"note_{name}") == list(range(per_worker))
    after = app2.get_state(config_for("busy"))
    assert after.values == before.values and pending(after) == pending(before)


def test_two_chats_running_at_the_same_time(tmp_path):
    app, _ = start(tmp_path)
    results, errors = {}, []

    def chat(name, turns):
        try:
            for turn in range(turns):
                results[name] = step(app, {"query": f"{name}-{turn}", "sim": {}}, name)[1].values
        except Exception as error:                       # pragma: no cover
            errors.append(error)

    workers = [threading.Thread(target=chat, args=(name, 4)) for name in ("left", "right", "third")]
    for w in workers:
        w.start()
    for w in workers:
        w.join(120)
    assert not errors and len(results) == 3

    app2, _ = start(tmp_path)
    for name in ("left", "right", "third"):
        state = app2.get_state(config_for(name)).values
        assert state == results[name]
        assert state["query"] == f"{name}-3" and len(state["history"]) == 3


# ---------- where the files go ----------
def test_default_folder_follows_state_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("NYAYA_STATE_DIR", str(tmp_path))
    assert checkpoints.DiskSaver().folder == tmp_path / "checkpoints"
    assert (tmp_path / "checkpoints").is_dir()
    monkeypatch.delenv("NYAYA_STATE_DIR")
    assert checkpoints.default_folder() == Path(checkpoints.__file__).resolve().parents[1] / "library" / "checkpoints"


# ---------- Windows: the file is briefly held by a scanner or another reader ----------
def test_file_in_use_is_retried_for_write_and_read(tmp_path, monkeypatch):
    monkeypatch.setattr(checkpoints, "WAITS", (0.001,) * 6)
    real_replace, real_read, refused = os.replace, Path.read_bytes, {"replace": 0, "read": 0}

    def busy_replace(src, dst):
        refused["replace"] += 1
        if refused["replace"] % 4:                       # three refusals, then it goes through
            raise PermissionError(13, "Permission denied")
        return real_replace(src, dst)

    def busy_read(self):
        refused["read"] += 1
        if refused["read"] % 4:
            raise PermissionError(13, "Permission denied")
        return real_read(self)

    monkeypatch.setattr(checkpoints.os, "replace", busy_replace)
    app, saver = start(tmp_path)
    _, before = step(app, {"query": "q", "sim": {"high_risk": True}}, "held")
    assert refused["replace"] > 8 and not saver._unsaved
    assert not [p for p in tmp_path.iterdir() if p.name.endswith((".tmp", ".bad"))]

    monkeypatch.setattr(Path, "read_bytes", busy_read)
    app2, _ = start(tmp_path)
    after = app2.get_state(config_for("held"))
    assert refused["read"] >= 4 and after.values == before.values and pending(after) == pending(before)
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".bad")]


def test_failed_write_keeps_the_chat_in_memory_and_is_written_later(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(checkpoints, "WAITS", (0.001,) * 3)
    app, saver = start(tmp_path, max_threads=1)
    _, first = step(app, {"query": "q", "sim": {}}, "stuck")
    on_disk = saver.path_for("stuck").read_bytes()
    real_replace = os.replace

    def locked(src, dst):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(checkpoints.os, "replace", locked)
    with caplog.at_level(logging.ERROR, logger="checkpoints"):
        _, paused = step(app, {"query": "q2", "sim": {"high_risk": True}}, "stuck")   # the run itself is unharmed
    assert paused.next == ("human_review",) and paused.values["history"] == [first.values["final"]]
    assert "stuck" in saver._unsaved and any("could not save" in r.getMessage() for r in caplog.records)
    assert saver.path_for("stuck").read_bytes() == on_disk          # the old file is whole, not half-written
    assert not [p for p in tmp_path.iterdir() if p.name.endswith((".tmp", ".bad"))]
    app.get_state(config_for("someone else"))                       # memory is full, but an unsaved chat stays
    assert app.get_state(config_for("stuck")).values == paused.values
    assert saver.flush() == 1

    monkeypatch.setattr(checkpoints.os, "replace", real_replace)    # the lock goes away
    assert saver.flush() == 0 and not saver._unsaved
    app2, _ = start(tmp_path)
    after = app2.get_state(config_for("stuck"))
    assert after.values == paused.values and pending(after) == pending(paused)
    _, done = step(app2, Command(resume={"approved": True}), "stuck")
    assert done.values["final"]

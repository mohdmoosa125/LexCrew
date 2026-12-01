"""The open parts of the web app: the 3D page's feed, ticket numbers, the question queue, the login
throttle and error messages. No models, no network, no real .env, no real graph.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_web_hardening.py -q -p no:cacheprovider
"""
import json
import logging
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import access              # noqa: E402
import activity            # noqa: E402
import jallad              # noqa: E402
import llm                 # noqa: E402
import review_queue        # noqa: E402
import saved_answers       # noqa: E402
import webapp              # noqa: E402   (imports the agents' code; loads no model)

PASSWORD = "correct horse battery"
ADMIN_PASSWORD = "another long secret"
QUESTION = "My landlord in Pune locked me out zebra-question-marker"
FOLLOW_UP = "Which city did the zebra-question-marker happen in?"
SECRET_PATH = r"C:\secret-folder\private\review_queue\x.json"


@pytest.fixture(scope="module")
def hashes():
    return {"lawyer": access.hash_password(PASSWORD), "admin": access.hash_password(ADMIN_PASSWORD)}


@pytest.fixture
def clock():
    return {"now": 1_800_000_000.0}


@pytest.fixture
def world(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("NYAYA_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(llm, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(llm, "_cache", (None, {}))
    monkeypatch.setattr(review_queue, "QUEUE", tmp_path / "review_queue")
    monkeypatch.setattr(saved_answers, "FOLDER", tmp_path / "saved_answers")
    monkeypatch.setattr(access, "_now", lambda: clock["now"])
    monkeypatch.setattr(access, "login_tries", access.Throttle())
    monkeypatch.setattr(access, "setup_tries", access.Throttle())
    monkeypatch.setattr(access, "_sessions", {})
    monkeypatch.setattr(access, "_setup", {"code": None})
    monkeypatch.setattr(activity, "EVENTS", deque(maxlen=500))
    monkeypatch.setattr(activity, "_seq", 0)
    monkeypatch.setattr(webapp, "ticket_misses", webapp.MissLimit(clock=lambda: clock["now"]))
    monkeypatch.setattr(webapp, "_line", {"count": 0})
    return tmp_path


def new_client():
    return TestClient(webapp.app, base_url="http://127.0.0.1:8765", headers={"x-nyaya": "1"})


@pytest.fixture
def client(world):
    return new_client()


@pytest.fixture
def with_password(world, hashes):
    llm.write_env({"LAWYER_PASSWORD_HASH": hashes["lawyer"]})


def log_in(client, password=PASSWORD):
    reply = client.post("/api/access/login", json={"password": password})
    assert reply.status_code == 200, reply.text
    return {"x-csrf-token": reply.json()["csrf"]}


def make_ticket():
    return review_queue.new(QUESTION, "understood: " + QUESTION,
                            {"answer": "draft", "warnings": [], "reasons": ["high risk"], "helplines": []})


# ------------------------------------------------------------------ 1. the 3D page's feed

def one_run():
    """The events a real run records, made with webapp's own helpers."""
    activity.record("user", "jallad", "question", QUESTION)
    webapp.report("jallad", "understood the question (Pune, 2 March 2024)", set())
    webapp.announce({"name": "legal_researcher", "input": {}}, set(), {})
    webapp.report("legal_researcher", "found 3 law sections", set())
    webapp.announce({"name": "human_review", "input": {}}, set(), {})
    activity.record("jallad", "user", "say", FOLLOW_UP)                     # Nexus asks something back
    activity.record("jallad", "user", "say", "A lawyer is checking your answer.")
    activity.record("lawyer", "jallad", "result", "Approved.")
    activity.record("jallad", "user", "answer", "The lawyer approved it. Here is your answer.")


def test_activity_without_login_hides_what_people_typed(client, with_password):
    one_run()
    reply = client.get("/api/activity")
    assert reply.status_code == 200
    data = reply.json()
    full = activity.since(0, full=True)["events"]
    assert data["last"] == len(full) == len(data["events"]) == 9
    for shown, real in zip(data["events"], full):               # who, to whom, what kind, when: unchanged
        assert {k: shown[k] for k in ("seq", "from", "to", "kind")} == {k: real[k] for k in ("seq", "from", "to", "kind")}
    texts = [e["text"] for e in data["events"]]
    assert texts == ["(a question)", "I have understood the question.", activity.TASKS["legal_researcher"],
                     "Found 3 law sections.", activity.TASKS["human_review"], "(a message to the person)",
                     "A lawyer is checking your answer.", "Approved.", "(an answer)"]
    for private in ("zebra", "Pune", "March", "landlord"):
        assert private not in reply.text
    assert client.get("/api/activity?after=8").json()["events"][0]["text"] == "(an answer)"


def test_activity_with_a_lawyer_login_is_full(client, with_password):
    one_run()
    log_in(client)
    events = client.get("/api/activity").json()["events"]
    assert events[0]["text"] == QUESTION and "Pune" in events[1]["text"] and events[5]["text"] == FOLLOW_UP


def test_activity_admin_only_login_still_hidden(client, world, hashes):
    llm.write_env({"LAWYER_PASSWORD_HASH": hashes["lawyer"], "ADMIN_PASSWORD_HASH": hashes["admin"]})
    one_run()
    log_in(client, ADMIN_PASSWORD)
    assert "zebra" not in client.get("/api/activity").text
    stranger = new_client()
    stranger.cookies.set("lexcrew_session", "made-up-token")
    assert "zebra" not in stranger.get("/api/activity").text


def test_activity_unknown_texts_fall_back_to_placeholders():
    event = {"seq": 1, "from": "jallad", "to": "legal_researcher", "kind": "task", "text": "Look for " + QUESTION}
    assert activity.public(event)["text"] == "(a task)"
    assert activity.public({**event, "kind": "something new"})["text"] == "(a message to the person)"
    assert activity.public({**event, "from": "user", "kind": "say"})["text"] == "(a question)"
    assert event["text"].startswith("Look for")                    # the stored event is not changed


def test_activity_poll_does_not_keep_a_login_alive(client, with_password, clock):
    log_in(client)
    for _ in range(3):
        clock["now"] += 15 * 60
        client.get("/api/activity")
    assert client.get("/api/access/status").json()["logged_in"] is False


def test_agents_page_still_loads(client):
    assert client.get("/agents").status_code == 200
    assert client.get("/agents.js").status_code == 200
    assert [a["id"] for a in client.get("/api/agents").json()][:2] == ["user", "jallad"]


# ------------------------------------------------------------------ 2. ticket numbers

def test_new_tickets_have_32_hex_characters(world):
    ticket = make_ticket()
    assert re.fullmatch(r"[0-9a-f]{32}", ticket["id"])
    assert review_queue.load(ticket["id"])["question"] == QUESTION
    assert make_ticket()["id"] != ticket["id"]


def test_old_8_character_tickets_still_open(client, with_password, world):
    review_queue.save({"id": "ab12cd34", "created": "2026-11-30T10:00:00", "status": "waiting", "question": QUESTION,
                       "understood": QUESTION, "note": "", "answer": "draft", "warnings": [], "reasons": ["x"],
                       "helplines": []})
    assert client.get("/api/ticket/ab12cd34").json() == {"id": "ab12cd34", "status": "waiting", "helplines": []}
    log_in(client)
    assert client.get("/api/lawyer/tickets/ab12cd34").json()["question"] == QUESTION
    assert [t["id"] for t in client.get("/api/lawyer/tickets").json()] == ["ab12cd34"]


@pytest.mark.parametrize("bad", ["abc1234", "a" * 65, "..%5Cllm", "ab12cd3-", "\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668"])
def test_ticket_numbers_in_the_wrong_form_are_not_found(client, world, bad):
    assert client.get(f"/api/ticket/{bad}").status_code == 404
    assert review_queue.load(bad) is None
    with pytest.raises(ValueError):
        review_queue.save({"id": bad})


def test_ticket_number_shown_and_typed_on_the_command_line(world, monkeypatch, capsys):
    ticket = make_ticket()
    try:
        monkeypatch.setattr(sys, "argv", ["jallad.py", "--ticket", ticket["id"]])
        jallad.main()
        assert f"Ticket {ticket['id']} is still waiting" in capsys.readouterr().out
        monkeypatch.setattr(sys, "argv", ["jallad.py", "--ticket", "..\\..\\llm"])
        jallad.main()                                               # used to stop with an error
        assert "No such ticket." in capsys.readouterr().out
    finally:
        logging.disable(logging.NOTSET)                             # jallad.main turns INFO logging off


def test_ticket_number_in_the_held_reply_opens(client, world):
    ticket = make_ticket()
    held = webapp.for_person(ticket)
    assert held["id"] == ticket["id"] and client.get(f"/api/ticket/{held['id']}").status_code == 200


def test_too_many_unknown_ticket_numbers_are_refused(client, world, clock):
    real = make_ticket()
    for n in range(webapp.MOST_MISSES):
        assert client.get(f"/api/ticket/{n:08x}").status_code == 404
    refused = client.get(f"/api/ticket/{real['id']}")              # even a real one, so a hit cannot be told apart
    assert refused.status_code == 429 and refused.headers["retry-after"] == "600"
    assert "10 minutes" in refused.json()["detail"] and QUESTION not in refused.text
    clock["now"] += 9 * 60
    assert client.get(f"/api/ticket/{real['id']}").status_code == 429
    clock["now"] += 60
    assert client.get(f"/api/ticket/{real['id']}").json()["status"] == "waiting"
    assert client.get("/api/ticket/00000000").status_code == 404     # the count started again


def test_old_misses_are_forgotten_and_hits_do_not_count(client, world, clock):
    real = make_ticket()
    for n in range(webapp.MOST_MISSES - 1):
        assert client.get(f"/api/ticket/{n:08x}").status_code == 404
    for _ in range(30):
        assert client.get(f"/api/ticket/{real['id']}").status_code == 200    # the person's own page asking again
    clock["now"] += 10 * 60
    assert client.get("/api/ticket/ffffffff").status_code == 404
    assert client.get(f"/api/ticket/{real['id']}").status_code == 200


def test_lawyer_lookups_are_not_counted(client, with_password, world):
    log_in(client)
    for n in range(webapp.MOST_MISSES + 5):
        assert client.get(f"/api/lawyer/tickets/{n:08x}").status_code == 404
    assert client.get(f"/api/ticket/{make_ticket()['id']}").status_code == 200


# ------------------------------------------------------------------ 3. the question queue

def wait_until(test, seconds=5):
    end = time.time() + seconds
    while not test():
        assert time.time() < end, "timed out"
        time.sleep(0.01)


def test_ask_streams_steps_then_the_answer(client, world, monkeypatch):
    def fake(chat_id, message, events):
        events.put({"type": "step", "agent": "LexScan", "text": "found 2 law sections"})
        events.put({"type": "answer", "text": f"echo {chat_id} {message}"})
    monkeypatch.setattr(webapp, "run_question", fake)
    reply = client.post("/api/ask", json={"chat_id": "abc123", "message": "  hello  "})
    assert reply.status_code == 200 and reply.headers["content-type"].startswith("application/x-ndjson")
    lines = [json.loads(line) for line in reply.text.splitlines()]
    assert [e["type"] for e in lines] == ["step", "answer"] and lines[1]["text"] == "echo abc123 hello"
    wait_until(lambda: webapp._line["count"] == 0)


def test_ask_refuses_when_three_are_already_waiting(client, world, monkeypatch):
    go, started = threading.Event(), []

    def fake(chat_id, message, events):                 # like the real one: one at a time
        with webapp.one_at_a_time:
            started.append(message)
            go.wait(10)
            events.put({"type": "answer", "text": message})
    monkeypatch.setattr(webapp, "run_question", fake)
    try:
        for n in range(1 + webapp.MOST_WAITING):        # one being answered, three waiting
            assert webapp.ask(webapp.Ask(chat_id=f"chat{n}00", message=f"q{n}")).status_code == 200
        wait_until(lambda: len(started) == 1)
        busy = client.post("/api/ask", json={"chat_id": "chat900", "message": QUESTION})
        assert busy.status_code == 429 and busy.json()["detail"] == "The assistant is busy; please try again in a minute."
        assert busy.headers["retry-after"] == "60" and "zebra" not in busy.text
        assert webapp._line["count"] == 4
    finally:
        go.set()
    wait_until(lambda: webapp._line["count"] == 0)
    assert sorted(started) == ["q0", "q1", "q2", "q3"]                  # every accepted one was answered
    reply = client.post("/api/ask", json={"chat_id": "chat900", "message": "again"})
    assert reply.status_code == 200 and json.loads(reply.text.splitlines()[0])["text"] == "again"


def test_a_failed_question_gives_its_place_back(client, world, monkeypatch):
    def broken(chat_id, message, events):
        raise RuntimeError("boom at " + SECRET_PATH)
    monkeypatch.setattr(webapp, "run_question", broken)
    for _ in range(6):                                  # more than the line holds: each place came back
        reply = client.post("/api/ask", json={"chat_id": "abc123", "message": "x"})
        assert reply.status_code == 200
        assert json.loads(reply.text.splitlines()[0])["type"] == "error" and "secret" not in reply.text
    wait_until(lambda: webapp._line["count"] == 0)


def test_the_real_run_question_hides_a_graph_error(client, world, monkeypatch):
    class Broken:
        def get_state(self, config):
            raise OSError("cannot open " + SECRET_PATH)
    monkeypatch.setattr(webapp, "graph", Broken())
    reply = client.post("/api/ask", json={"chat_id": "abc123", "message": QUESTION})
    lines = [json.loads(line) for line in reply.text.splitlines()]
    assert lines == [{"type": "error", "text": "Something went wrong. Check that Ollama is running, then try again."}]
    wait_until(lambda: webapp._line["count"] == 0)


def test_ask_still_checks_its_input(client, world):
    assert client.post("/api/ask", json={"chat_id": "ABC", "message": "x"}).status_code == 422
    assert client.post("/api/ask", json={"chat_id": "abc123", "message": "x" * 2001}).status_code == 422
    assert webapp._line["count"] == 0


# ------------------------------------------------------------------ 4. the login throttle

def wrong(client):
    return client.post("/api/access/login", json={"password": "wrong password!"})


def test_wait_grows_after_each_wrong_try(client, with_password, clock):
    for _ in range(access.FREE_FAILURES):
        assert wrong(client).status_code == 401
    waits = []
    for _ in range(7):
        assert wrong(client).status_code == 401
        early = wrong(client)                               # straight away: refused, and not counted
        assert early.status_code == 429
        waits.append(int(early.headers["retry-after"]))
        clock["now"] += waits[-1]
    assert waits == [2, 4, 8, 16, 32, 60, 60]
    log_in(client)                                          # the right password, once the wait is over


def test_full_lock_only_after_fifteen_and_then_the_right_password_works(client, with_password, world, clock):
    started = clock["now"]
    for n in range(access.LOCK_AFTER):
        assert wrong(client).status_code == 401, n
        seconds = access.login_tries.wait()
        if n < access.LOCK_AFTER - 1:
            clock["now"] += seconds                         # wait as asked, then try again
    assert clock["now"] - started >= 5 * 60 - 10            # about 5 minutes of trying to get here
    locked = client.post("/api/access/login", json={"password": PASSWORD})
    assert locked.status_code == 429 and "5 minutes" in locked.json()["detail"]
    clock["now"] += 4 * 60
    assert client.post("/api/access/login", json={"password": PASSWORD}).status_code == 429
    clock["now"] += 61
    log_in(client)
    reasons = [json.loads(l).get("reason") for l in (world / "audit" / "lawyer_actions.jsonl").read_text().splitlines()]
    assert "too_many_tries" in reasons


def test_right_password_between_waits_clears_the_count(client, with_password, clock):
    for _ in range(access.FREE_FAILURES + 3):
        wrong(client)
        clock["now"] += access.login_tries.wait()
    log_in(client)                                          # an attacker's tries do not keep the lawyer out
    for _ in range(access.FREE_FAILURES):
        assert wrong(client).status_code == 401             # counting starts again from zero


def test_wrong_tries_older_than_fifteen_minutes_are_forgotten(client, with_password, clock):
    for _ in range(access.FREE_FAILURES):
        assert wrong(client).status_code == 401
    clock["now"] += access.FAILURE_WINDOW
    assert wrong(client).status_code == 401
    assert access.login_tries.wait() == 0
    log_in(client)


# ------------------------------------------------------------------ 5. errors never show internals

def test_unexpected_error_gives_a_plain_message(world, monkeypatch, caplog):
    def broken(ticket_id):
        raise OSError("cannot read " + SECRET_PATH)
    monkeypatch.setattr(review_queue, "load", broken)
    quiet = TestClient(webapp.app, base_url="http://127.0.0.1:8765", raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR):
        reply = quiet.get("/api/ticket/abcdefgh")
    assert reply.status_code == 500
    assert reply.json() == {"detail": "Something went wrong on the server. Please try again."}
    assert "secret" not in reply.text and "Traceback" not in reply.text


def test_settings_model_list_hides_system_errors(client, world, monkeypatch):
    monkeypatch.setattr(llm, "models", lambda: (_ for _ in ()).throw(ValueError("[Errno 2] " + SECRET_PATH)))
    reply = client.post("/api/settings/models", json={})
    assert reply.status_code == 200 and "secret" not in reply.text
    assert reply.json()["error"] == "could not get the list of models from Ollama"
    monkeypatch.setattr(llm, "models", lambda: (_ for _ in ()).throw(ValueError("could not reach Ollama (is it running?)")))
    assert client.post("/api/settings/models", json={}).json()["error"] == "could not reach Ollama (is it running?)"


@pytest.mark.parametrize("message,shown", [
    ("[WinError 10061] " + SECRET_PATH, "the model did not answer properly"),
    ("'message'", "the model did not answer properly"),                       # a KeyError's text
    ("error 500: Internal Server Error at " + SECRET_PATH, "Ollama answered with error 500"),
    ("could not reach Ollama (is it running?)", "could not reach Ollama (is it running?)"),
    ("error 404: that model is not downloaded (run: ollama pull <model>)",
     "error 404: that model is not downloaded (run: ollama pull <model>)"),
])
def test_settings_model_test_hides_system_errors(client, with_password, monkeypatch, message, shown):
    csrf = log_in(client)
    monkeypatch.setattr(llm, "test", lambda model: {"ok": False, "message": message})
    reply = client.post("/api/settings/test", json={"model": "some-model:1b"}, headers=csrf)
    assert reply.json() == {"ok": False, "message": shown}
    monkeypatch.setattr(llm, "test", lambda model: {"ok": True, "message": "it answered \"New Delhi\" in 1.0 seconds"})
    assert client.post("/api/settings/test", json={"model": "some-model:1b"}, headers=csrf).json()["ok"] is True
    assert client.post("/api/settings/test", json={"model": " "}, headers=csrf).json() == {
        "ok": False, "message": "choose a model first"}


def test_settings_save_hides_system_errors(client, with_password, monkeypatch):
    csrf = log_in(client)

    def locked(agent, model):
        raise PermissionError("cannot write " + SECRET_PATH)
    monkeypatch.setattr(llm, "choose", locked)
    reply = client.post("/api/settings/agent", json={"agent": "JALLAD", "model": "some-model:1b"}, headers=csrf)
    assert reply.status_code == 500 and "secret" not in reply.text and ".env" in reply.json()["detail"]


def test_settings_save_keeps_its_plain_reasons(client, with_password):
    csrf = log_in(client)
    reply = client.post("/api/settings/agent", json={"agent": "JALLAD", "model": "bad name!"}, headers=csrf)
    assert reply.status_code == 400 and reply.json()["detail"] == "that model name has characters that are not allowed"
    reply = client.post("/api/settings/agent", json={"agent": "JALLAD", "model": "gpt-oss:120b-cloud"}, headers=csrf)
    assert reply.status_code == 400 and "cloud" in reply.json()["detail"]

"""Access control for the lawyer's desk and the Settings page. No models, no network, no real .env.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_access.py -q -p no:cacheprovider

Every test gets its own empty .env, its own ticket folder and its own audit log in a temporary folder,
and a clock it can move by hand.
"""
import json
import logging
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import access              # noqa: E402
import llm                 # noqa: E402
import review_queue        # noqa: E402
import saved_answers       # noqa: E402
import webapp              # noqa: E402   (imports the agents' code; loads no model)

PASSWORD = "correct horse battery"
ADMIN_PASSWORD = "another long secret"
QUESTION = "My landlord locked me out in Pune zebra-question-marker"
DRAFT = "The draft says quokka-draft-marker"
NOTE = "Please also see a lawyer narwhal-note-marker"
LAWYER_CALLS = [("get", "/api/lawyer/tickets"), ("get", "/api/lawyer/tickets/{id}"), ("post", "/api/lawyer/tickets/{id}"),
                ("get", "/api/lawyer/saved"), ("post", "/api/lawyer/saved/abc123/remove")]


@pytest.fixture(scope="session")
def hashes():
    """Hashing is slow on purpose, so the two test passwords are hashed once."""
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
    return tmp_path


@pytest.fixture
def client(world):
    return TestClient(webapp.app, base_url="http://127.0.0.1:8765", headers={"x-nyaya": "1"})


@pytest.fixture
def ticket(world):
    return review_queue.new(QUESTION, "understood: " + QUESTION,
                            {"answer": DRAFT, "warnings": [], "reasons": ["high risk"], "helplines": []})


@pytest.fixture
def with_password(world, hashes):
    llm.write_env({"LAWYER_PASSWORD_HASH": hashes["lawyer"]})


def audit_text(world):
    path = world / "audit" / "lawyer_actions.jsonl"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def audit_lines(world):
    return [json.loads(line) for line in audit_text(world).splitlines()]


def actions(world):
    return [line["action"] for line in audit_lines(world)]


def log_in(client, password=PASSWORD):
    reply = client.post("/api/access/login", json={"password": password})
    assert reply.status_code == 200, reply.text
    return {"x-csrf-token": reply.json()["csrf"]}


def lawyer_call(client, method, url, ticket, headers=None):
    url = url.format(id=ticket["id"])
    if method == "get":
        return client.get(url, headers=headers)
    return client.post(url, json={"approved": True, "note": NOTE} if "tickets" in url else {}, headers=headers)


# ------------------------------------------------------------------ passwords

def test_password_round_trip(hashes):
    stored = hashes["lawyer"]
    kind, rounds, salt, digest = stored.split("$")
    assert kind == "pbkdf2_sha256" and int(rounds) >= 200_000
    assert len(bytes.fromhex(salt)) == 16 and len(bytes.fromhex(digest)) == 32
    assert access.verify(PASSWORD, stored)
    assert not access.verify(PASSWORD + "x", stored)
    assert not access.verify("", stored)
    assert PASSWORD not in stored


def test_same_password_gives_a_different_hash_each_time(hashes):
    assert access.hash_password(PASSWORD) != hashes["lawyer"]


def test_short_password_is_refused():
    with pytest.raises(ValueError):
        access.hash_password("123456789")           # 9 characters
    with pytest.raises(ValueError):
        access.hash_password("x" * 201)


@pytest.mark.parametrize("stored", ["", None, "plain text", "pbkdf2_sha256$600000$zz$zz", "md5$1$00$00",
                                    "pbkdf2_sha256$1000$00ff$00ff", "pbkdf2_sha256$600000$$"])
def test_malformed_or_weak_stored_hash_never_verifies(stored):
    assert access.verify(PASSWORD, stored) is False


# ------------------------------------------------------------------ nothing works before a password is set

@pytest.mark.parametrize("method,url", LAWYER_CALLS)
def test_no_password_set_refuses_every_lawyer_call(client, ticket, world, method, url):
    reply = lawyer_call(client, method, url, ticket)
    assert reply.status_code in (401, 403)
    assert "password" in reply.json()["detail"].lower() and "set" in reply.json()["detail"].lower()
    assert QUESTION not in reply.text and DRAFT not in reply.text
    assert review_queue.load(ticket["id"])["status"] == "waiting"
    assert actions(world) == ["denied"]


def test_no_password_set_refuses_login_and_settings(client, world):
    assert client.post("/api/access/login", json={"password": PASSWORD}).status_code == 403
    assert client.post("/api/settings/agent", json={"agent": "JALLAD", "model": "qwen2.5:7b"}).status_code == 403
    assert client.get("/api/access/status").json() == {
        "configured": False, "logged_in": False, "roles": [], "csrf": None, "separate_admin": False}
    assert not (world / ".env").exists()


# ------------------------------------------------------------------ first-time setup

def test_setup_without_a_code_printed_is_refused(client):
    assert client.post("/api/access/setup", json={"code": "AAAA-AAAA-AAAA-AAAA", "password": PASSWORD}).status_code == 403
    assert not access.configured()


def test_setup_wrong_code_is_refused_then_throttled(client, world, clock):
    # changed with the new throttle: 5 wrong codes are free; the 6th brings a 2-second wait
    code = access.new_setup_code()
    for _ in range(6):
        reply = client.post("/api/access/setup", json={"code": "AAAA-AAAA-AAAA-AAAA", "password": PASSWORD})
        assert reply.status_code == 403
    assert not access.configured()
    locked = client.post("/api/access/setup", json={"code": code, "password": PASSWORD})      # even the right code
    assert locked.status_code == 429 and not access.configured() and locked.headers["retry-after"] == "2"
    assert code not in audit_text(world) and code not in locked.text
    clock["now"] += 2
    assert client.post("/api/access/setup", json={"code": code, "password": PASSWORD}).status_code == 200


def test_setup_right_code_works_once_only(client, world, clock):
    code = access.new_setup_code()
    reply = client.post("/api/access/setup", json={"code": code.lower(), "password": PASSWORD})
    assert reply.status_code == 200 and reply.json() == {"ok": True}
    assert access.configured()
    env = (world / ".env").read_text(encoding="utf-8")
    assert "LAWYER_PASSWORD_HASH=pbkdf2_sha256$" in env and PASSWORD not in env
    assert "setup" in actions(world)
    assert client.post("/api/access/setup", json={"code": code, "password": "a different one"}).status_code == 409
    log_in(client)                                                                  # the first password still stands
    (world / ".env").unlink()                                                       # even with no password again,
    again = client.post("/api/access/setup", json={"code": code, "password": PASSWORD})
    assert again.status_code == 403 and not access.configured()                     # the used code is dead


def test_setup_refuses_a_short_password_and_keeps_the_code(client):
    code = access.new_setup_code()
    assert client.post("/api/access/setup", json={"code": code, "password": "short"}).status_code == 400
    assert not access.configured()
    assert client.post("/api/access/setup", json={"code": code, "password": PASSWORD}).status_code == 200


def test_setup_codes_are_random():
    assert access.new_setup_code() != access.new_setup_code()


# ------------------------------------------------------------------ logging in and out

def test_wrong_password_is_401_and_audited(client, with_password, world):
    reply = client.post("/api/access/login", json={"password": "not the password"})
    assert reply.status_code == 401
    assert "set-cookie" not in reply.headers and "csrf" not in reply.json()
    assert actions(world) == ["login_failed"]
    assert client.get("/api/lawyer/tickets").status_code == 401


def test_login_sets_a_safe_cookie_and_returns_csrf(client, with_password, world):
    reply = client.post("/api/access/login", json={"password": PASSWORD})
    assert reply.status_code == 200
    body = reply.json()
    assert body["roles"] == ["lawyer", "admin"] and len(body["csrf"]) >= 32
    cookie = reply.headers["set-cookie"]
    parts = [part.strip().lower() for part in cookie.split(";")]
    assert parts[0].startswith("lexcrew_session=")
    assert "httponly" in parts and "samesite=strict" in parts and "path=/" in parts and "secure" not in parts
    token = cookie.split(";")[0].split("=", 1)[1]
    assert len(token) >= 43                                    # 32 random bytes
    assert body["csrf"] not in cookie and token not in reply.text
    line = audit_lines(world)[-1]
    assert line["action"] == "login_ok" and line["session"] and line["session"] not in (token, body["csrf"])
    assert token not in audit_text(world) and body["csrf"] not in audit_text(world)
    status = client.get("/api/access/status").json()
    assert status["logged_in"] and status["csrf"] == body["csrf"] and token not in json.dumps(status)


def test_tickets_need_the_session_cookie(client, with_password, ticket, world):
    assert client.get("/api/lawyer/tickets").status_code == 401
    assert client.get(f"/api/lawyer/tickets/{ticket['id']}").status_code == 401
    assert client.get("/api/lawyer/saved").status_code == 401
    log_in(client)
    listed = client.get("/api/lawyer/tickets")
    assert listed.status_code == 200 and [t["id"] for t in listed.json()] == [ticket["id"]]
    read = client.get(f"/api/lawyer/tickets/{ticket['id']}")
    assert read.status_code == 200 and read.json()["answer"] == DRAFT
    assert client.get("/api/lawyer/saved").json() == []
    assert {"ticket_list", "ticket_read"} <= set(actions(world))
    assert [l["id"] for l in audit_lines(world) if l["action"] == "ticket_read"] == [ticket["id"]]
    stranger = TestClient(webapp.app, base_url="http://127.0.0.1:8765", headers={"x-nyaya": "1"})
    assert stranger.get("/api/lawyer/tickets").status_code == 401                   # no cookie, no data
    stranger.cookies.set("lexcrew_session", "made-up-token")
    assert stranger.get(f"/api/lawyer/tickets/{ticket['id']}").status_code == 401


@pytest.mark.parametrize("approved", [True, False])
def test_decision_needs_the_csrf_header(client, with_password, ticket, world, approved):
    csrf = log_in(client)
    url, body = f"/api/lawyer/tickets/{ticket['id']}", {"approved": approved, "note": NOTE}
    assert client.post(url, json=body).status_code == 403
    assert client.post(url, json=body, headers={"x-csrf-token": "wrong"}).status_code == 403
    assert review_queue.load(ticket["id"])["status"] == "waiting"
    reply = client.post(url, json=body, headers=csrf)
    assert reply.status_code == 200 and reply.json()["ok"] is True
    saved = review_queue.load(ticket["id"])
    assert saved["status"] == ("approved" if approved else "rejected") and saved["note"] == NOTE
    line = audit_lines(world)[-1]
    assert line["action"] == ("ticket_approved" if approved else "ticket_rejected") and line["id"] == ticket["id"]
    assert set(line) == {"time", "action", "session", "id"}
    assert actions(world).count("denied") == 2
    for private in (QUESTION, DRAFT, NOTE, "zebra", "quokka", "narwhal", PASSWORD):
        assert private not in audit_text(world)
    assert client.post(url, json=body, headers=csrf).status_code == 409             # decided once only


def test_note_length_limit_and_ticket_id_check_are_kept(client, with_password, ticket):
    csrf = log_in(client)
    url = f"/api/lawyer/tickets/{ticket['id']}"
    assert client.post(url, json={"approved": True, "note": "x" * 2001}, headers=csrf).status_code == 422
    assert review_queue.load(ticket["id"])["status"] == "waiting"
    assert client.get("/api/lawyer/tickets/..%5C..%5Cllm").status_code == 404
    assert client.get("/api/lawyer/tickets/not-a-ticket").status_code == 404
    assert client.post("/api/access/login", json={"password": "x" * 201}).status_code == 422


def test_saved_answer_removal_needs_login_and_csrf(client, with_password, world):
    folder = world / "saved_answers"
    folder.mkdir()
    entry = {"id": "abc123", "match": {"place": "pune", "period": "new codes", "keys": ["k"]},
             "question": QUESTION, "approved": "2026-12-01T10:00:00", "note": NOTE}
    (folder / "abc123.json").write_text(json.dumps(entry), encoding="utf-8")
    assert client.post("/api/lawyer/saved/abc123/remove", json={}).status_code == 401
    csrf = log_in(client)
    assert client.post("/api/lawyer/saved/abc123/remove", json={}).status_code == 403
    assert (folder / "abc123.json").is_file()
    assert [e["id"] for e in client.get("/api/lawyer/saved").json()] == ["abc123"]
    assert client.post("/api/lawyer/saved/abc123/remove", json={}, headers=csrf).status_code == 200
    assert not (folder / "abc123.json").exists()
    line = audit_lines(world)[-1]
    assert line["action"] == "saved_removed" and line["id"] == "abc123"
    assert QUESTION not in audit_text(world) and NOTE not in audit_text(world)


def test_logout_ends_the_session(client, with_password, ticket, world):
    csrf = log_in(client)
    token = client.cookies.get("lexcrew_session")
    assert client.post("/api/access/logout", json={}).status_code == 403            # needs the csrf header too
    assert client.get("/api/lawyer/tickets").status_code == 200
    assert client.post("/api/access/logout", json={}, headers=csrf).status_code == 200
    assert actions(world)[-1] == "logout"
    assert client.get("/api/lawyer/tickets").status_code == 401
    client.cookies.set("lexcrew_session", token)                                    # the old cookie, put back by hand
    assert client.get("/api/lawyer/tickets").status_code == 401
    assert client.post(f"/api/lawyer/tickets/{ticket['id']}", json={"approved": True}, headers=csrf).status_code == 401
    assert review_queue.load(ticket["id"])["status"] == "waiting"
    assert client.get("/api/access/status").json()["logged_in"] is False


def test_idle_timeout(client, with_password, clock):
    log_in(client)
    clock["now"] += 29 * 60
    assert client.get("/api/lawyer/tickets").status_code == 200                     # used: the 30 minutes start again
    clock["now"] += 29 * 60
    assert client.get("/api/lawyer/tickets").status_code == 200
    clock["now"] += 30 * 60 + 1
    assert client.get("/api/lawyer/tickets").status_code == 401
    assert client.get("/api/access/status").json()["logged_in"] is False


def test_unattended_page_does_not_keep_the_login_alive(client, with_password, clock):
    log_in(client)
    for _ in range(3):                                                              # the page's own 3-second check
        clock["now"] += 10 * 60
        assert client.get("/api/lawyer/tickets", headers={"x-idle": "1"}).status_code == 200
    clock["now"] += 61
    assert client.get("/api/lawyer/tickets", headers={"x-idle": "1"}).status_code == 401


def test_absolute_timeout_of_eight_hours(client, with_password, clock):
    log_in(client)
    for _ in range(24):                                                             # in use the whole time
        clock["now"] += 20 * 60
        assert client.get("/api/lawyer/tickets").status_code == 200
    clock["now"] += 1
    assert client.get("/api/lawyer/tickets").status_code == 401


def test_changing_the_password_ends_old_logins(client, with_password, hashes):
    log_in(client)
    llm.write_env({"LAWYER_PASSWORD_HASH": hashes["admin"]})                        # as "access.py set-password" does
    assert client.get("/api/lawyer/tickets").status_code == 401
    assert client.post("/api/access/login", json={"password": PASSWORD}).status_code == 401
    log_in(client, ADMIN_PASSWORD)


def test_login_throttling(client, with_password, world, clock):
    # changed with the new throttle: after 6 wrong tries there is a short wait, not a 5-minute lock
    for _ in range(6):
        assert client.post("/api/access/login", json={"password": "wrong password!"}).status_code == 401
    locked = client.post("/api/access/login", json={"password": PASSWORD})          # right password, still refused
    assert locked.status_code == 429 and "set-cookie" not in locked.headers and locked.headers["retry-after"] == "2"
    assert "2 seconds" in locked.json()["detail"]
    assert actions(world) == ["login_failed"] * 6 + ["denied"]
    clock["now"] += 1
    assert client.post("/api/access/login", json={"password": PASSWORD}).status_code == 429
    clock["now"] += 1
    log_in(client)


def test_four_failures_then_success_does_not_lock(client, with_password, clock):
    for _ in range(4):
        assert client.post("/api/access/login", json={"password": "wrong password!"}).status_code == 401
    log_in(client)
    for _ in range(4):
        assert client.post("/api/access/login", json={"password": "wrong password!"}).status_code == 401
    log_in(client)


def test_old_failures_are_forgotten_after_ten_minutes(client, with_password, clock):
    for _ in range(4):
        assert client.post("/api/access/login", json={"password": "wrong password!"}).status_code == 401
    clock["now"] += 10 * 60 + 1
    assert client.post("/api/access/login", json={"password": "wrong password!"}).status_code == 401
    log_in(client)


# ------------------------------------------------------------------ settings (admin)

CHOICE = {"agent": "JALLAD", "model": "some-model:1b"}


def test_settings_change_refused_without_login(client, with_password, world):
    before = (world / ".env").read_text(encoding="utf-8")
    assert client.post("/api/settings/agent", json=CHOICE).status_code == 401
    assert client.post("/api/settings/test", json={"model": "some-model:1b"}).status_code == 401   # never reaches Ollama
    assert (world / ".env").read_text(encoding="utf-8") == before
    assert client.get("/api/settings").status_code == 200                           # looking stays open


def test_lawyer_only_password_may_change_settings_with_csrf(client, with_password, world):
    csrf = log_in(client)
    assert client.post("/api/settings/agent", json=CHOICE).status_code == 403       # no csrf header
    assert "JALLAD_MODEL" not in (world / ".env").read_text(encoding="utf-8")
    reply = client.post("/api/settings/agent", json=CHOICE, headers=csrf)
    assert reply.status_code == 200
    assert "JALLAD_MODEL=some-model:1b" in (world / ".env").read_text(encoding="utf-8")
    line = audit_lines(world)[-1]
    assert line["action"] == "settings_changed" and line["id"] == "JALLAD"
    assert client.get("/api/lawyer/tickets").status_code == 200                     # saving a setting keeps the login


def test_separate_admin_password(client, world, hashes, ticket):
    llm.write_env({"LAWYER_PASSWORD_HASH": hashes["lawyer"], "ADMIN_PASSWORD_HASH": hashes["admin"]})
    reply = client.post("/api/access/login", json={"password": PASSWORD})
    assert reply.json()["roles"] == ["lawyer"]
    csrf = {"x-csrf-token": reply.json()["csrf"]}
    assert client.post("/api/settings/agent", json=CHOICE, headers=csrf).status_code == 403
    assert client.post("/api/settings/test", json={"model": "some-model:1b"}, headers=csrf).status_code == 403
    assert "JALLAD_MODEL" not in (world / ".env").read_text(encoding="utf-8")
    assert audit_lines(world)[-1]["action"] == "denied"

    reply = client.post("/api/access/login", json={"password": ADMIN_PASSWORD})
    assert reply.json()["roles"] == ["admin"]
    csrf = {"x-csrf-token": reply.json()["csrf"]}
    assert client.get("/api/lawyer/tickets").status_code == 403                     # admin alone cannot read tickets
    assert client.get(f"/api/lawyer/tickets/{ticket['id']}").status_code == 403
    assert client.post("/api/settings/agent", json=CHOICE, headers=csrf).status_code == 200
    assert "JALLAD_MODEL=some-model:1b" in (world / ".env").read_text(encoding="utf-8")


def test_no_endpoint_returns_the_hash(client, with_password, hashes):
    log_in(client)
    for url in ("/api/access/status", "/api/settings", "/api/info"):
        text = client.get(url).text
        assert hashes["lawyer"] not in text and "pbkdf2" not in text and "PASSWORD_HASH" not in text


# ------------------------------------------------------------------ the person's own view stays open

def test_person_ticket_open_but_never_shows_a_waiting_draft(client, with_password, ticket):
    reply = client.get(f"/api/ticket/{ticket['id']}")
    assert reply.status_code == 200
    assert reply.json() == {"id": ticket["id"], "status": "waiting", "helplines": []}
    assert DRAFT not in reply.text and QUESTION not in reply.text
    csrf = log_in(client)
    client.post(f"/api/lawyer/tickets/{ticket['id']}", json={"approved": True, "note": NOTE}, headers=csrf)
    stranger = TestClient(webapp.app, base_url="http://127.0.0.1:8765", headers={"x-nyaya": "1"})
    after = stranger.get(f"/api/ticket/{ticket['id']}").json()
    assert after["status"] == "approved" and after["text"] == DRAFT and after["note"] == NOTE


def test_open_pages_load_without_login(client, world):
    for url in ("/", "/lawyer", "/settings", "/common.js", "/settings.js", "/style.css", "/api/info", "/api/settings"):
        assert client.get(url).status_code == 200, url
    page = client.get("/lawyer").text
    assert "Log out" in page and "No login" not in page
    assert "localStorage" not in page and "sessionStorage" not in page
    assert actions(world) == []


def test_existing_middleware_still_applies(client, with_password):
    assert client.post("/api/access/login", json={"password": PASSWORD}, headers={"x-nyaya": "0"}).status_code == 403
    assert client.get("/api/access/status", headers={"host": "evil.example:8765"}).status_code == 403


# ------------------------------------------------------------------ the audit log

def test_audit_never_holds_private_text(client, with_password, ticket, world):
    client.post("/api/access/login", json={"password": "wrong " + PASSWORD})
    csrf = log_in(client)
    client.get("/api/lawyer/tickets")
    client.get(f"/api/lawyer/tickets/{ticket['id']}")
    client.post(f"/api/lawyer/tickets/{ticket['id']}", json={"approved": False, "note": NOTE})
    client.post(f"/api/lawyer/tickets/{ticket['id']}", json={"approved": False, "note": NOTE}, headers=csrf)
    client.post("/api/access/logout", json={}, headers=csrf)
    text = audit_text(world)
    assert actions(world) == ["login_failed", "login_ok", "ticket_list", "ticket_read", "denied", "ticket_rejected", "logout"]
    for private in (PASSWORD, QUESTION, DRAFT, NOTE, "zebra", "quokka", "narwhal", "understood",
                    csrf["x-csrf-token"], "pbkdf2"):
        assert private not in text
    for line in audit_lines(world):
        assert set(line) <= {"time", "action", "session", "id", "reason"}
        assert "T" in line["time"] and len(line["session"] or "") in (0, 12)


def test_ticket_list_is_logged_at_most_once_a_minute(client, with_password, world, clock):
    log_in(client)
    for _ in range(5):
        client.get("/api/lawyer/tickets")
    assert actions(world).count("ticket_list") == 1
    clock["now"] += 61
    client.get("/api/lawyer/tickets")
    assert actions(world).count("ticket_list") == 2


def test_audit_refuses_anything_that_is_not_a_short_id(world):
    access.audit("ticket_read", None, QUESTION)
    assert audit_lines(world)[-1]["id"] is None and "zebra" not in audit_text(world)


def test_audit_failure_does_not_break_the_request(client, with_password, ticket, world, monkeypatch, caplog):
    blocker = world / "not-a-folder"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(access, "audit_path", lambda: blocker / "audit" / "lawyer_actions.jsonl")
    with caplog.at_level(logging.WARNING):
        csrf = log_in(client)
        reply = client.post(f"/api/lawyer/tickets/{ticket['id']}", json={"approved": True}, headers=csrf)
    assert reply.status_code == 200 and review_queue.load(ticket["id"])["status"] == "approved"
    assert any("audit" in record.getMessage() for record in caplog.records)
    assert PASSWORD not in caplog.text and QUESTION not in caplog.text


# ------------------------------------------------------------------ the command line

def test_command_line_sets_the_password(world, monkeypatch, capsys):
    import getpass
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": PASSWORD)
    assert access.main(["set-password"]) == 0
    assert access.verify(PASSWORD, llm.read_env()["LAWYER_PASSWORD_HASH"])
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": ADMIN_PASSWORD)
    assert access.main(["set-password", "admin"]) == 0
    assert access.verify(ADMIN_PASSWORD, llm.read_env()["ADMIN_PASSWORD_HASH"])
    printed = capsys.readouterr()
    assert PASSWORD not in printed.out + printed.err and ADMIN_PASSWORD not in printed.out + printed.err


def test_command_line_refuses_mismatch_short_and_admin_first(world, monkeypatch):
    import getpass
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": PASSWORD)
    assert access.main(["set-password", "admin"]) == 1          # the lawyer password comes first
    answers = iter([PASSWORD, PASSWORD + "x", "short", "short"])
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": next(answers))
    assert access.main(["set-password"]) == 1
    assert access.main(["set-password"]) == 1
    assert access.main(["something-else"]) == 2
    assert not access.configured()

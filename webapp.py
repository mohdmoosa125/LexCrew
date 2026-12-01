"""Browser screen for the demo: the person's chat and the lawyer's desk.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" webapp.py

Then open http://127.0.0.1:8765 (person) and http://127.0.0.1:8765/lawyer (lawyer).
It listens on this computer only.

The lawyer's desk and the Settings page need a login (see access.py): a password whose hash is kept
in .env, a login cookie, and a second token on every change. The first time, a one-time setup code is
printed in this window; type it on the Lawyer page to set the password. The person's chat needs no login.
Everything the lawyer does is noted in audit/lawyer_actions.jsonl (never the questions or answers).
The connection is plain http, which is safe only because nothing outside this computer can reach it.
"""
import importlib.util
import json
import logging
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

RIGHT_PYTHON = r"C:\RAG System\.venv\Scripts\python.exe"      # has the models' libraries
if __name__ == "__main__" and importlib.util.find_spec("legal_rag") is None:
    if not os.path.exists(RIGHT_PYTHON):
        raise SystemExit(f"Cannot start: {RIGHT_PYTHON} was not found.")
    print("Switching to the project's Python...", flush=True)
    sys.exit(subprocess.call([RIGHT_PYTHON, os.path.abspath(__file__), *sys.argv[1:]],
                             env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}))

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

import jallad                                   # sets up the paths and imports every agent
import access
import activity
import analysis
import compliance
import llm
import review_queue
import saved_answers
import settings_pages
from langgraph.types import Command

HOST, PORT = "127.0.0.1", int(os.environ.get("NYAYA_PORT", 8765))
WEB = Path(__file__).parent / "web"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(settings_pages.router)       # /settings: which model each agent uses
one_at_a_time = threading.Lock()                # one graphics card, one set of models
graph = None


@app.middleware("http")
async def only_this_computer(request: Request, call_next):
    """Stop other web pages open in the browser from reading tickets or approving them."""
    if request.headers.get("host") not in (f"{HOST}:{PORT}", f"localhost:{PORT}"):
        return JSONResponse({"detail": "wrong host"}, status_code=403)
    if request.method == "POST" and request.headers.get("x-nyaya") != "1":
        return JSONResponse({"detail": "missing header"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                   "script-src 'self' 'unsafe-inline'; img-src 'self' data:")
    return response


class Ask(BaseModel):
    chat_id: str = Field(pattern=r"^[a-z0-9]{6,32}$")
    message: str = Field(min_length=1, max_length=2000)


class Decision(BaseModel):
    approved: bool
    note: str = Field(default="", max_length=2000)
    reuse: bool = True


class Login(BaseModel):
    password: str = Field(min_length=1, max_length=access.MAX_LENGTH)


class Setup(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=access.MAX_LENGTH)


lawyer_only = Depends(access.require("lawyer"))


# ------------------------------------------------------------------ one question, step by step

def count(number, word):
    return f"{number} {word}{'' if number == 1 else 's'}"

def describe(node, update):
    """A short, content-free line about what an agent just did (safe to show while an answer is held)."""
    update = update or {}
    if node == "jallad":
        if update.get("saved"):
            return "Nexus", "found an answer a lawyer already approved for this question"
        case = update.get("case_file") or {}
        if "understood" in case:
            where = ", ".join(x for x in (case.get("place", "").title(), case.get("date_words", "")) if x)
            return "Nexus", f"understood the question{f' ({where})' if where else ''}"
        return None
    if node == "legal_researcher":
        return "LexScan", "found " + count(len(update.get("legal_result", {}).get("hits", [])), "law section")
    if node == "case_researcher":
        return "CaseTrace", "found " + count(len(update.get("case_result", {}).get("hits", [])), "judgment paragraph")
    if node == "legal_analysis":
        return "Insight", "drafted " + count(len(update.get("draft", {}).get("claims", [])), "point")
    if node == "opposing_counsel":
        return "Counterpoint", "objected to " + count(len((update.get("opposing") or {}).get("objections", {})), "point")
    if node == "citation_checker":
        checked = update.get("verification") or {}
        return "CiteProof", (f"passed {len(checked.get('passed', []))}, kept the law's words for "
                                    f"{len(checked.get('words_only', []))}, rejected {len(checked.get('rejected', []))}")
    if node == "compliance":
        return "RiskShield", "needs a lawyer" if update.get("risk") == "high" else "no lawyer needed"
    if node == "explainer":
        return "Outline", "laid out the checked points"
    if node == "answer_writer":
        written = update.get("written") or {}
        if not written.get("points") and not written.get("short"):
            return None
        kept = written.get("unsimplified", 0)
        extra = f", {kept} could not be simplified" if kept else ""
        return "Scribe", "wrote the answer in plain language" + extra
    return None


def announce(task, worked, config):
    """A task event with "input" means Jallad is handing work to that agent."""
    name = task.get("name")
    if "input" not in task or name not in activity.TASKS:
        return
    receiver = "lawyer" if name == "human_review" else name
    text = activity.TASKS[name]
    if name in worked:
        text = "Please do that again, the check found a problem."
    worked.add(name)
    activity.record("jallad", receiver, "task", text)


def report(node, text, told):
    if node != "jallad" and node in activity.AGENTS:
        activity.record(node, "jallad", "result", text[:1].upper() + text[1:] + ".")
    elif node == "jallad" and text.startswith("understood") and not told:        # say it once
        told.add(text)
        activity.record("jallad", "user", "say", "I have " + text + ".")


def run_question(chat_id, message, events):
    config = {"configurable": {"thread_id": chat_id}, "recursion_limit": 80}
    try:
        with one_at_a_time:
            pending = graph.get_state(config)
            asked = pending.next and pending.tasks[0].interrupts and pending.tasks[0].interrupts[0].value
            answering = bool(asked) and "question" in asked
            payload = Command(resume=message) if answering else {"query": message}
            trail, worked, told = [], set(), set()
            activity.record("user", "jallad", "question", message)
            for mode, update in graph.stream(payload, config, stream_mode=["tasks", "updates"]):
                if mode == "tasks":
                    announce(update, worked, config)
                    continue
                for node, data in update.items():
                    line = None if node == "__interrupt__" else describe(node, data)
                    if line and line not in [(t["agent"], t["text"]) for t in trail] and not (
                            line[0] == "Nexus" and line[1].startswith("understood")
                            and any(t["agent"] == "Nexus" for t in trail)):
                        trail.append({"agent": line[0], "text": line[1]})
                        events.put({"type": "step", **trail[-1]})
                    if line:
                        report(node, line[1], told)
            result = outcome(config, message, trail)
            closing = {"ask": result.get("text", ""), "held": "A lawyer is checking your answer.",
                       "saved": "A lawyer already approved an answer to this. Here it is.",
                       "answer": "Here is your answer."}[result["type"]]
            activity.record("jallad", "user", "answer" if result["type"] in ("saved", "answer") else "say", closing)
            events.put(result)
    except Exception:
        logging.exception("question failed")
        activity.record("jallad", "user", "say", "Something went wrong.")
        events.put({"type": "error", "text": "Something went wrong. Check that Ollama is running, then try again."})
    finally:
        events.put(None)


def outcome(config, message, trail):
    snapshot = graph.get_state(config)
    state = snapshot.values
    if snapshot.next:
        held = snapshot.tasks[0].interrupts[0].value
        if "question" in held:
            return {"type": "ask", "text": held["question"]}
        original = " | ".join(state["case_file"]["facts"])
        has_draft = state.get("draft") and state.get("verification")
        extra = {"view": analysis.view(state) if has_draft else None, "trail": trail}
        ticket = review_queue.new(original, state["case_file"].get("understood", original), {**held, **extra})
        return {"type": "held", **for_person(ticket)}
    if state.get("saved"):
        saved = state["saved"]
        return {"type": "saved", "note": saved.get("note", ""), "helplines": state.get("helplines") or [],
                **clean(saved.get("written"), saved.get("answer"))}
    return {"type": "answer", "helplines": state.get("helplines") or [],
            **clean(state.get("written"), state.get("final", ""))}


def clean(written, text):
    """What a person may receive: the written answer, or plain text with any page references removed."""
    if (written or {}).get("version") == 2:
        return {"written": written}
    if "DRAFT ANSWER" in (text or ""):                  # an old ticket: its text names sources and pages
        return {"text": "This answer was prepared by an earlier version. Please ask your question again."}
    return {"text": re.sub(r"\s*\((PDF )?page \d+\)", "", text or "")}


def for_person(ticket):
    """The draft leaves the server only after a lawyer has approved it."""
    out = {key: ticket.get(key) for key in ("id", "status", "helplines")}
    if ticket["status"] != "waiting":
        out["note"] = ticket.get("note", "")
    if ticket["status"] == "approved":
        out.update(clean(ticket.get("written"), ticket.get("answer", "")))
    return out


# ------------------------------------------------------------------ pages and calls

@app.get("/")
def chat_page():
    return FileResponse(WEB / "index.html")


@app.get("/lawyer")
def lawyer_page():
    return FileResponse(WEB / "lawyer.html")


@app.get("/style.css")
def style():
    return FileResponse(WEB / "style.css")


@app.get("/common.js")
def common():
    return FileResponse(WEB / "common.js")


@app.get("/hero.jpg")
def hero_picture():                             # replace web/hero.jpg to use another photo you may use
    return FileResponse(WEB / "hero.jpg", media_type="image/jpeg")


@app.get("/agents")
def agents_page():
    return FileResponse(WEB / "agents.html")


@app.get("/agents.js")
def agents_script():
    return FileResponse(WEB / "agents.js", media_type="text/javascript")


@app.get("/three.module.min.js")
def three_library():
    return FileResponse(WEB / "three.module.min.js", media_type="text/javascript")


@app.get("/api/agents")
def agents_list():
    return activity.roster()


@app.get("/api/activity")
def activity_since(after: int = 0):
    return activity.since(after)


@app.get("/api/info")
def info():
    used = {llm.settings(agent)["model"] for agent in llm.AGENTS}
    return {"review_everything": compliance.REVIEW_EVERYTHING, "model": used.pop() if len(used) == 1 else "mixed models",
            "local": all(llm.is_local(agent) for agent in llm.AGENTS)}


@app.post("/api/ask")
def ask(body: Ask):
    events = queue.Queue()
    threading.Thread(target=run_question, args=(body.chat_id, body.message.strip(), events), daemon=True).start()

    def lines():
        while (event := events.get()) is not None:
            yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


def find(ticket_id):
    ticket = review_queue.load(ticket_id) if ticket_id.isalnum() else None
    if ticket is None:
        raise HTTPException(404, "no such ticket")
    return ticket


@app.get("/api/ticket/{ticket_id}")
def person_ticket(ticket_id: str):
    return for_person(find(ticket_id))


@app.get("/api/access/status")
def access_status(request: Request):
    return access.status(request)


@app.post("/api/access/login")
def access_login(body: Login, request: Request, response: Response):
    return access.login(request, response, body.password)


@app.post("/api/access/logout")
def access_logout(request: Request, response: Response):
    return access.logout(request, response)


@app.post("/api/access/setup")
def access_setup(body: Setup, request: Request):
    return access.setup(request, body.code, body.password)


@app.get("/api/lawyer/tickets")
def waiting(who=lawyer_only):
    access.audit_list(who)
    return [{key: t.get(key) for key in ("id", "created", "question", "reasons")} for t in review_queue.waiting()]


@app.get("/api/lawyer/tickets/{ticket_id}")
def lawyer_ticket(ticket_id: str, who=lawyer_only):
    ticket = find(ticket_id)
    access.audit("ticket_read", who, ticket_id)
    return ticket


@app.post("/api/lawyer/tickets/{ticket_id}")
def decide(ticket_id: str, body: Decision, who=lawyer_only):
    find(ticket_id)
    try:
        ticket = review_queue.decide(ticket_id, body.approved, body.note.strip(), body.reuse)
    except ValueError:
        raise HTTPException(409, "no waiting ticket with that number")
    access.audit("ticket_approved" if body.approved else "ticket_rejected", who, ticket_id)
    activity.record("lawyer", "jallad", "result", "Approved." if body.approved else "I do not approve this.")
    activity.record("jallad", "user", "answer" if body.approved else "say",
                    "The lawyer approved it. Here is your answer." if body.approved
                    else "The lawyer did not approve that answer.")
    return {"ok": True, "saved_for_reuse": ticket["saved_for_reuse"]}


@app.get("/api/lawyer/saved")
def saved_list(who=lawyer_only):
    return [{key: e.get(key) for key in ("id", "question", "approved", "note")} | {"place": e["match"]["place"]}
            for e in saved_answers.entries()]


@app.post("/api/lawyer/saved/{entry_id}/remove")
def saved_remove(entry_id: str, who=lawyer_only):
    if not saved_answers.remove(entry_id):
        raise HTTPException(404, "no such saved answer")
    access.audit("saved_removed", who, entry_id)
    return {"ok": True}


def already_running():
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex((HOST, PORT)) == 0


def main():
    global graph
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    address = f"http://{HOST}:{PORT}"
    if already_running():
        print(f"The demo is already running. Open {address}")
        if "--no-browser" not in sys.argv:
            webbrowser.open(address)
        return
    print("Starting. Loading the libraries and models takes 15 to 60 seconds.\n"
          "The browser opens by itself when it is ready. Please keep this window open.", flush=True)
    graph = jallad.build()
    print("\nModels in use (change them on the Settings page or in .env):\n" + llm.describe())
    print(f"\nReady.\n  Person : {address}\n  Lawyer : {address}/lawyer\n  Models : {address}/settings\nPress Ctrl+C to stop.", flush=True)
    if not access.configured():                 # first time: no password yet, so nobody can use the lawyer's desk
        print("\nNo lawyer password is set yet. To set one, open the Lawyer page and type this setup code:\n\n"
              f"      {access.new_setup_code()}\n\n"
              "It works once, and only until this window is closed. (Or run: python access.py set-password)", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, webbrowser.open, [address]).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()

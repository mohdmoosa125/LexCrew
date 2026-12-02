"""Answers waiting for a human lawyer. One small file per ticket in review_queue/.

The files hold what people typed, which can be private. In the browser they can be read and decided
only after logging in as the lawyer (access.py; webapp.py notes each read and decision in the audit
log). The files themselves are plain text and are not encrypted: anyone who can open this folder on
this computer can still read them, so keep the computer itself locked.
"""
import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

import saved_answers

QUEUE = (Path(os.environ["NYAYA_STATE_DIR"]) / "review_queue" if os.environ.get("NYAYA_STATE_DIR")
         else Path(__file__).resolve().parents[2] / "library" / "lawyer_tickets")
# A ticket number is 8 to 64 plain letters and digits. New ones are 32 random hex characters (128 bits),
# far too many to guess; tickets made earlier have 8 and still open.
TICKET_ID = re.compile(r"[A-Za-z0-9]{8,64}")


def valid_id(ticket_id):
    return isinstance(ticket_id, str) and TICKET_ID.fullmatch(ticket_id) is not None


def _path(ticket_id):
    if not valid_id(ticket_id):
        raise ValueError("not a ticket number")
    return QUEUE / f"{ticket_id}.json"


def save(ticket):
    QUEUE.mkdir(exist_ok=True)
    _path(ticket["id"]).write_text(json.dumps(ticket, ensure_ascii=False, indent=2), encoding="utf-8")


def new(question, understood, held):
    """`held` is what the graph paused with: the draft, warnings, reasons."""
    ticket = {"id": uuid.uuid4().hex, "created": datetime.now().isoformat(timespec="seconds"),
              "status": "waiting", "question": question, "understood": understood, "note": "", **held}
    save(ticket)
    return ticket


def load(ticket_id):
    """The ticket, or None if there is none with that number (or it is not a ticket number at all)."""
    if not valid_id(ticket_id):
        return None
    path = _path(ticket_id)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def waiting():
    tickets = [json.loads(p.read_text(encoding="utf-8")) for p in QUEUE.glob("*.json")] if QUEUE.is_dir() else []
    return sorted((t for t in tickets if t["status"] == "waiting"), key=lambda t: t["created"])


def decide(ticket_id, approved, note, reuse=True):
    ticket = load(ticket_id)
    if ticket is None or ticket["status"] != "waiting":
        raise ValueError("no waiting ticket with that number")
    ticket.update(status="approved" if approved else "rejected", note=note,
                  decided=datetime.now().isoformat(timespec="seconds"))
    ticket["saved_for_reuse"] = bool(approved and reuse and saved_answers.save(ticket))
    save(ticket)
    return ticket


def for_the_person(ticket):
    """What the person who asked may see. The draft appears only once a lawyer has approved it."""
    helplines = "\n".join(ticket.get("helplines", []))
    if ticket["status"] == "waiting":
        text = f"Ticket {ticket['id']} is still waiting for a lawyer."
    elif ticket["status"] == "rejected":
        text = "The reviewing lawyer did not approve the draft answer."
    else:
        written = (ticket.get("written") or {}).get("text")
        body = [written] if written else [*ticket["warnings"], ticket["answer"]]
        text = "\n".join(["APPROVED BY THE REVIEWING LAWYER", *body])
    note = f"\nNote from the lawyer: {ticket['note']}" if ticket["note"] else ""
    return "\n".join(x for x in (text + note, helplines) if x)

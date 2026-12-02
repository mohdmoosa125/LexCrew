"""A short log of who told whom what, so the 3D page can show real runs.

Kept in memory only. It holds the question people typed and short progress lines, never the
draft or final answer, and never API keys.

/api/activity is open to anyone on this computer, so by default it gives out public(): the same
events with the person's words replaced (see public). Only a lawyer's login sees the full text.
"""
import threading
from collections import deque

import llm

EVENTS = deque(maxlen=500)
_lock = threading.Lock()
_seq = 0

# who is in the room: id -> (name, what they do, which .env settings they use)
AGENTS = {
    "user": ("Person", "asks the question", None),
    "jallad": ("Nexus", "supervisor: understands, assigns, checks", "JALLAD"),
    "legal_researcher": ("LexScan", "searches the Acts", None),
    "case_researcher": ("CaseTrace", "searches the judgments", None),
    "legal_analysis": ("Insight", "writes the points", "ANALYSIS"),
    "opposing_counsel": ("Counterpoint", "attacks the points", "OPPOSING"),
    "citation_checker": ("CiteProof", "checks every quote", "CITATION"),
    "compliance": ("RiskShield", "decides the risk", "COMPLIANCE"),
    "explainer": ("Outline", "lays out the checked points", None),
    "answer_writer": ("Scribe", "writes it in plain words", "WRITER"),
    "lawyer": ("Lawyer Review", "approves or rejects", None),
}

# what Jallad says when handing over work
TASKS = {
    "legal_researcher": "Search the Acts for this question.",
    "case_researcher": "Find court judgments on this question.",
    "legal_analysis": "Write the points, each with an exact quote.",
    "opposing_counsel": "Attack these points. What does not fit?",
    "citation_checker": "Check every quote against its source.",
    "compliance": "How risky is this answer?",
    "explainer": "Lay out the points that survived.",
    "answer_writer": "Write the answer in plain words.",
    "human_review": "Please review this before the person sees it.",
}


def record(sender, receiver, kind, text):
    """kind: question | task | result | say | answer"""
    global _seq
    with _lock:
        _seq += 1
        EVENTS.append({"seq": _seq, "from": sender, "to": receiver, "kind": kind, "text": text[:300]})


QUESTION_PLACEHOLDER = "(a question)"
ANSWER_PLACEHOLDER = "(an answer)"
MESSAGE_PLACEHOLDER = "(a message to the person)"
TASK_PLACEHOLDER = "(a task)"
# what Nexus may say to the person that never holds the person's words
FIXED_SAYINGS = {"A lawyer is checking your answer.", "Something went wrong.",
                 "The lawyer did not approve that answer.", "I have understood the question."}
FIXED_TASKS = set(TASKS.values()) | {"Please do that again, the check found a problem."}
UNDERSTOOD = "I have understood the question"


def public(event):
    """The event without anything the person typed: who, to whom, what kind and when stay, so the 3D
    page still moves. The question becomes "(a question)", any answer text "(an answer)". Nexus's
    follow-up question and "understood the question (place, date)" can repeat the person's facts,
    so they are cut back to a fixed line. Agents' results are counts written by the code, and are kept."""
    kind, text = event["kind"], event["text"]
    if event["from"] == "user" or kind == "question":
        text = QUESTION_PLACEHOLDER
    elif kind == "answer":
        text = ANSWER_PLACEHOLDER
    elif kind == "say":
        text = UNDERSTOOD + "." if text.startswith(UNDERSTOOD) else text if text in FIXED_SAYINGS else MESSAGE_PLACEHOLDER
    elif kind == "task":
        text = text if text in FIXED_TASKS else TASK_PLACEHOLDER
    elif kind != "result":
        text = MESSAGE_PLACEHOLDER
    return {**event, "text": text}


def since(after, full=False):
    """Events after number `after`. full=True (a lawyer's login only) keeps the person's words."""
    with _lock:
        events = [e for e in EVENTS if e["seq"] > after]
        return {"last": _seq, "events": events if full else [public(e) for e in events]}


def roster():
    out = []
    for agent, (name, role, setting) in AGENTS.items():
        if setting:
            s = llm.settings(setting)
            engine = f"{s['model']}" + ("" if llm.is_local(setting) else " (outside this computer)")
        elif agent.endswith("researcher"):
            outside = agent == "case_researcher" and not llm.is_local("CASE")
            engine = "local search, outside translation" if outside else "local search models"
        else:
            engine = "human" if agent in ("user", "lawyer") else "plain code"
        out.append({"id": agent, "name": name, "role": role, "engine": engine})
    return out
